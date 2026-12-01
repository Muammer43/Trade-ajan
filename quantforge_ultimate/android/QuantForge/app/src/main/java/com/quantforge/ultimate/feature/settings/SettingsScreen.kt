package com.quantforge.ultimate.feature.settings

import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.PasswordVisualTransformation
import com.quantforge.ultimate.BuildConfig
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.ChipSelector
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.NotificationCategory
import com.quantforge.ultimate.navigation.LocalContainer
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.coroutines.launch

@Composable
fun SettingsScreen() {
    val container = LocalContainer.current
    val app by container.settingsStore.settings.collectAsState(initial = null)
    val vm = rememberScreenVm("settings") { r ->
        val s = r.settings(); val b = runCatching { r.backups().data }.getOrNull(); val p = runCatching { r.providers().data }.getOrNull()
        com.quantforge.ultimate.data.Fetched(kotlinx.serialization.json.JsonObject(s.data + buildMap {
            b?.let { put("backups", it) }; p?.let { put("provider_status", it) }
        }), s.updatedAt, s.fromCache, s.error)
    }
    val state by vm.state.collectAsState()
    val scope = rememberCoroutineScope()
    var url by remember(app?.baseUrl) { mutableStateOf(app?.baseUrl ?: BuildConfig.DEFAULT_BASE_URL) }
    var key by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        item {
            QfCard(title = "Backend bağlantısı", subtitle = "Varsayılan: aynı cihazdaki Termux (yalnızca localhost)") {
                OutlinedTextField(url, { url = it }, label = { Text("Adres") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                ActionRow {
                    SmallButton("Kaydet", { scope.launch { container.settingsStore.setBaseUrl(url) }; vm.say("Adres kaydedildi") })
                    SmallButton("Test et", { vm.act(null, { r -> r.health() }, { res ->
                        vm.say("Backend yanıt verdi: ${(res as? kotlinx.serialization.json.JsonObject).str("status")}") }) })
                }
                KeyValue("Eşleştirme", if (app?.token != null) "Eşleştirildi" else "Eşleştirilmedi", if (app?.token != null) Qf.colors.positive else Qf.colors.negative)
                OutlinedTextField(code, { code = it.uppercase() }, label = { Text("Yeni eşleştirme kodu (./scripts/pair.sh)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                ActionRow {
                    SmallButton("Yeniden eşleştir", { vm.act("Eşleştirildi", { r -> r.pair(code, android.os.Build.MODEL ?: "Android") }, { res ->
                        val t = (res as? kotlinx.serialization.json.JsonObject).str("token")
                        scope.launch { container.settingsStore.setToken(t) }
                    }) }, enabled = code.length >= 6)
                    SmallButton("Eşleştirmeyi kaldır", { scope.launch { container.settingsStore.setToken(null) } })
                }
            }
        }
        item {
            QfCard(title = "Veri sağlayıcıları") {
                KeyValue("Twelve Data anahtarı", if (d.bool("twelve_data_key_configured") == true) "Tanımlı (${d.str("twelve_data_key_source")}, şifreli)" else "Yok",
                    if (d.bool("twelve_data_key_configured") == true) Qf.colors.positive else Qf.colors.warning)
                OutlinedTextField(key, { key = it }, label = { Text("Twelve Data API anahtarı") }, singleLine = true,
                    visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
                ActionRow {
                    SmallButton("Doğrula ve kaydet", { vm.act("Anahtar doğrulandı ve şifreli kaydedildi", { r -> r.setProviderKey(key) }, { key = "" }) }, enabled = key.length >= 8)
                    SmallButton("Anahtarı sil", { vm.act("Silindi", { r -> r.deleteProviderKey() }) })
                }
                d.arr("providers").objects().forEach { p ->
                    KeyValue(p.str("name") ?: "", if (p.bool("configured") == true) "hazır" else "yapılandırılmadı",
                        if (p.bool("configured") == true) Qf.colors.positive else Qf.colors.muted)
                    Text(p.str("terms") ?: "", style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
                }
                d.obj("provider_status").arr("status").objects().take(10).forEach { s ->
                    KeyValue("${s.str("provider")} ${s.str("symbol")} ${s.str("timeframe")}", "güvenilirlik ${Fmt.num(s.dbl("reliability"), 0)} · ${Fmt.num(s.dbl("latency_ms"), 0)} ms")
                    s.str("last_error")?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = Qf.colors.negative) }
                }
            }
        }
        item {
            QfCard(title = "Demo modu", subtitle = "Sentetik veri; her yerde DEMO olarak etiketlenir, canlı veri gibi gösterilmez") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Demo modu", Modifier.weight(1f))
                    Switch(d.bool("demo_mode") == true, { v -> vm.act(if (v) "Demo modu açık" else "Demo modu kapalı", { r -> r.setDemoMode(v) }) },
                        modifier = Modifier.testTag("demo_switch"))
                }
                if (d.bool("demo_mode") == true) SmallButton("Demo verisi üret", { vm.act("Demo verisi üretildi", { r -> r.generateDemoData() }) })
            }
        }
        item {
            QfCard(title = "Bildirimler") {
                NotificationCategory.entries.forEach { c ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(c.title, Modifier.weight(1f))
                        Switch(app?.notify?.get(c.key) != false, { v -> scope.launch { container.settingsStore.setNotify(c.key, v) } },
                            modifier = Modifier.testTag("notify_${c.key}"))
                    }
                }
            }
        }
        item {
            QfCard(title = "Tema") {
                ChipSelector(listOf("dark" to "Koyu", "light" to "Açık", "system" to "Sistem"), app?.theme ?: "dark",
                    { t -> scope.launch { container.settingsStore.setTheme(t) } })
            }
        }
        item {
            QfCard(title = "Yedekleme", subtitle = d.obj("backups").str("restore")) {
                SmallButton("Şimdi yedekle", { vm.act("Yedek oluşturuldu", { r -> r.backup() }) })
                d.obj("backups").arr("backups").objects().take(5).forEach { b ->
                    KeyValue(b.str("file") ?: "", "${((b.dbl("size_bytes") ?: 0.0) / 1024).toInt()} KB")
                }
            }
        }
        item {
            val sys = d.obj("system")
            QfCard(title = "Sistem bilgisi") {
                KeyValue("Uygulama sürümü", BuildConfig.VERSION_NAME)
                KeyValue("API sürümü", sys.str("api_version") ?: "—")
                KeyValue("Min. istemci", sys.str("min_client_version") ?: "—")
                KeyValue("İşlem modu", sys.str("trading_mode") ?: "—")
                KeyValue("Python", sys.str("python") ?: "—")
                KeyValue("Platform", sys.str("platform") ?: "—")
                KeyValue("Dinleme", "${sys.str("host")}:${sys.str("port")}")
                KeyValue("LLM yardımcı", d.obj("llm").str("provider") ?: "none")
                Row { StatusPill("CANLI İŞLEM V1'DE KAPALI", statusColor("demo")) }
            }
        }
        item {
            SmallButton("Kurulum sihirbazını yeniden aç", { scope.launch { container.settingsStore.setOnboardingDone(false) } })
        }
    }
}
