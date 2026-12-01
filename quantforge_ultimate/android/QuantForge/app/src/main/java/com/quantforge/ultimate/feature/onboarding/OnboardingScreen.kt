package com.quantforge.ultimate.feature.onboarding

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.quantforge.ultimate.BuildConfig
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.NumberField
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.jsonOf
import com.quantforge.ultimate.feature.research.SYMBOLS
import com.quantforge.ultimate.navigation.LocalContainer
import com.quantforge.ultimate.navigation.LocalSnackbar
import com.quantforge.ultimate.data.remote.ApiClient
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

private val STEPS = listOf("Backend bağlantısı", "Eşleştirme", "Veri sağlayıcısı", "Piyasalar", "Paper sermaye",
    "Risk ayarları", "İlk veri senkronizasyonu", "Sağlık kontrolü", "Hazır")

/** First-run wizard. Each step calls the real backend; nothing is simulated. */
@Composable
fun OnboardingScreen() {
    val c = LocalContainer.current
    val snack = LocalSnackbar.current
    val scope = rememberCoroutineScope()
    val settings by c.settingsStore.settings.collectAsState(initial = null)
    var step by rememberSaveable { mutableIntStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    var info by remember { mutableStateOf<String?>(null) }
    var url by rememberSaveable { mutableStateOf(BuildConfig.DEFAULT_BASE_URL) }
    var code by rememberSaveable { mutableStateOf("") }
    var key by rememberSaveable { mutableStateOf("") }
    var demo by rememberSaveable { mutableStateOf(false) }
    val markets = remember { mutableStateListOf("XAUUSD", "EURUSD", "BTCUSDT") }
    var capital by rememberSaveable { mutableStateOf("10000") }
    var riskCfg by remember { mutableStateOf<JsonObject?>(null) }
    var health by remember { mutableStateOf<JsonObject?>(null) }

    fun run(next: Boolean = true, block: suspend () -> Unit) {
        scope.launch {
            busy = true; info = null
            try { block(); if (next) step++ } catch (t: Throwable) { info = ApiClient.describe(t).message } finally { busy = false }
        }
    }

    Scaffold(snackbarHost = { SnackbarHost(snack) }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).padding(20.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text("QUANTFORGE ULTIMATE AI", style = MaterialTheme.typography.headlineSmall, color = Qf.colors.gold)
            Text("Kurulum ${step + 1}/${STEPS.size}: ${STEPS[step]}", style = MaterialTheme.typography.titleMedium, modifier = Modifier.testTag("onboarding_step"))
            LinearProgressIndicator(progress = { (step + 1f) / STEPS.size }, modifier = Modifier.fillMaxWidth())
            QfCard {
                when (step) {
                    0 -> {
                        Text("Termux'ta backend'i başlatın: ./scripts/start.sh. Uygulama aynı cihazdaki backend'e localhost üzerinden bağlanır.")
                        OutlinedTextField(url, { url = it }, label = { Text("Backend adresi") }, singleLine = true, modifier = Modifier.fillMaxWidth().testTag("url_field"))
                        Button(enabled = !busy, modifier = Modifier.testTag("check_backend"), onClick = { run {
                            c.settingsStore.setBaseUrl(url); c.config.baseUrl = url.trimEnd('/')
                            val v = c.repository.version()
                            if (v.bool("live_trading") != false) error("Beklenmeyen backend modu")
                        } }) { Text("Bağlantıyı kontrol et") }
                    }
                    1 -> {
                        Text("Termux'ta ./scripts/pair.sh komutunu çalıştırın ve görünen 8 haneli kodu girin (10 dk geçerli, tek kullanımlık).")
                        OutlinedTextField(code, { code = it.uppercase().trim() }, label = { Text("Eşleştirme kodu") }, singleLine = true, modifier = Modifier.fillMaxWidth().testTag("pair_code"))
                        Button(enabled = !busy && code.length >= 6, onClick = { run {
                            val t = c.repository.pair(code, android.os.Build.MODEL ?: "Android").str("token") ?: error("Token alınamadı")
                            c.settingsStore.setToken(t); c.config.token = t
                            c.repository.checkAuth()
                            c.realtime.restart()
                        } }) { Text("Eşleştir") }
                    }
                    2 -> {
                        Text("XAU/USD ve Forex için Twelve Data anahtarı gerekir (ücretsiz plan: 8 istek/dk). Kripto verisi anahtarsız Binance public API'den gelir.")
                        OutlinedTextField(key, { key = it }, label = { Text("Twelve Data API anahtarı (opsiyonel)") }, singleLine = true,
                            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Anahtar yoksa demo modu (sentetik, DEMO etiketli)", Modifier.weight(1f)); Switch(demo, { demo = it })
                        }
                        Button(enabled = !busy, onClick = { run {
                            if (key.isNotBlank()) c.repository.setProviderKey(key)
                            c.repository.setDemoMode(demo)
                            if (demo) c.repository.generateDemoData()
                        } }) { Text(if (key.isBlank() && !demo) "Anahtarsız devam et" else "Kaydet ve devam et") }
                    }
                    3 -> {
                        Text("Takip edilecek piyasaları seçin.")
                        SYMBOLS.chunked(3).forEach { row -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            row.forEach { s -> FilterChip(s in markets, { if (s in markets) markets.remove(s) else markets.add(s) }, label = { Text(s) }) }
                        } }
                        Button(enabled = !busy && markets.isNotEmpty(), onClick = { run {
                            c.repository.setPreferences(jsonOf("default_markets" to markets.toList()))
                        } }) { Text("Devam") }
                    }
                    4 -> {
                        Text("Sanal başlangıç bakiyesi. Gerçek para kullanılmaz; emirler yalnızca simülasyonda gerçekleşir.")
                        NumberField("Başlangıç sermayesi", capital, { capital = it }, Modifier.fillMaxWidth(), "$")
                        Button(enabled = !busy, onClick = { run {
                            c.repository.createAccount("Ana paper hesap", capital.toDoubleOrNull() ?: 10000.0, emptyList(), false)
                            riskCfg = c.repository.risk().data.obj("config")
                        } }) { Text("Paper hesabı oluştur") }
                        TextButton(onClick = { run { riskCfg = c.repository.risk().data.obj("config") } }) { Text("Hesabı sonra oluştur") }
                    }
                    5 -> {
                        Text("Bağımsız risk motorunun varsayılan limitleri (AI değiştiremez):")
                        val r = riskCfg
                        KeyValue("İşlem başına risk", Fmt.pctFraction(r.dbl("risk_per_trade")))
                        KeyValue("Günlük maks. kayıp", Fmt.pctFraction(r.dbl("max_daily_loss")))
                        KeyValue("Haftalık maks. kayıp", Fmt.pctFraction(r.dbl("max_weekly_loss")))
                        KeyValue("Maks. drawdown", Fmt.pctFraction(r.dbl("max_drawdown")))
                        KeyValue("Maks. açık pozisyon", "${r.int("max_open_positions") ?: "—"}")
                        Button(onClick = { step++ }) { Text("Anladım") }
                    }
                    6 -> {
                        Text("Seçilen piyasalar için 1 saatlik tarihsel veri indirilecek (Twelve Data limitleri nedeniyle arka planda sırayla).")
                        Button(enabled = !busy, onClick = { run { c.repository.sync(markets.toList(), "1h", 2000) } }) { Text("Senkronizasyonu başlat") }
                        TextButton(onClick = { step++ }) { Text("Atla") }
                    }
                    7 -> {
                        Button(enabled = !busy, onClick = { run(next = false) { health = c.repository.dashboard().data } }) { Text("Sağlık kontrolü yap") }
                        health?.let { h ->
                            val sys = h.obj("system")
                            KeyValue("Sistem", sys.str("status") ?: "—", Qf.colors.positive)
                            KeyValue("İşlem modu", sys.str("trading_mode") ?: "—")
                            KeyValue("Veri olan piyasa", "${h.obj("data").int("markets_with_data")}/${h.obj("data").int("markets_total")}")
                            KeyValue("Kuyruktaki görev", "${h.obj("jobs").int("queued") ?: 0}")
                            Button(onClick = { step++ }) { Text("Devam") }
                        }
                    }
                    else -> {
                        Text("Kurulum tamamlandı. Önerilen sonraki adım: AI & Strateji → AI Araştırma Lab'dan ilk keşfi başlatmak.")
                        Button(modifier = Modifier.testTag("finish_onboarding"), onClick = { scope.launch {
                            c.settingsStore.setOnboardingDone(true)
                            runCatching { c.repository.setPreferences(jsonOf("onboarding_complete" to true)) }
                        } }) { Text("Dashboard'u aç") }
                    }
                }
                if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
                info?.let { Text(it, color = Qf.colors.negative, modifier = Modifier.testTag("onboarding_error")) }
            }
            if (step in 1..7) TextButton(onClick = { step-- }) { Text("Geri") }
            if (settings?.token != null && step == 0) Text("Bu cihaz daha önce eşleştirilmiş.", color = Qf.colors.muted)
        }
    }
}
