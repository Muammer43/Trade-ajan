package com.quantforge.ultimate.feature.risk

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ConfirmDialog
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.NumberField
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SectionTitle
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.UsageBar
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.toJson
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

private val LABELS = linkedMapOf(
    "risk_per_trade" to "İşlem başına risk", "max_daily_loss" to "Günlük maks. kayıp", "max_weekly_loss" to "Haftalık maks. kayıp",
    "max_drawdown" to "Maks. toplam drawdown", "max_open_positions" to "Maks. açık pozisyon", "max_correlated_risk" to "Maks. korelasyonlu risk",
    "max_leverage" to "Maks. kaldıraç", "max_consecutive_losses" to "Ardışık kayıp koruması", "cooldown_minutes" to "Bekleme (dk)",
    "max_spread_multiple" to "Spread koruması (×)", "abnormal_range_atr" to "Anormal volatilite (×ATR)",
    "min_data_quality" to "Min. veri kalitesi", "max_price_age_minutes" to "Maks. fiyat yaşı (dk)",
)
private val FRACTIONS = setOf("risk_per_trade", "max_daily_loss", "max_weekly_loss", "max_drawdown", "max_correlated_risk")

@Composable
fun RiskScreen() {
    val vm = rememberScreenVm("risk") { it.risk() }
    RefreshOn(vm, "risk", "paper")
    val state by vm.state.collectAsState()
    var edit by remember { mutableStateOf(false) }
    var confirmStop by remember { mutableStateOf<Boolean?>(null) }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val cfg = d.obj("config")
        val stopped = cfg.bool("emergency_stop") == true
        item {
            QfCard(title = "Acil durdurma", subtitle = "Risk motoru AI'dan bağımsızdır; AI limitleri değiştiremez") {
                Text(if (stopped) "AKTİF – yeni paper emir kabul edilmiyor" else "Kapalı", color = if (stopped) Qf.colors.negative else Qf.colors.positive)
                Button(onClick = { confirmStop = !stopped }, modifier = Modifier.fillMaxWidth().testTag("emergency_stop"),
                    colors = ButtonDefaults.buttonColors(containerColor = if (stopped) Qf.colors.positive else Qf.colors.negative)) {
                    Text(if (stopped) "Acil durdurmayı kaldır" else "ACİL DURDUR")
                }
            }
        }
        item {
            QfCard(title = "Limitler", action = { SmallButton("Düzenle", { edit = true }) }) {
                LABELS.forEach { (k, l) ->
                    val v = cfg.dbl(k)
                    KeyValue(l, if (k in FRACTIONS) Fmt.pctFraction(v) else Fmt.num(v, if (v != null && v % 1.0 == 0.0) 0 else 2))
                }
            }
        }
        d.arr("accounts").objects().forEach { a ->
            item {
                val u = a.obj("utilisation")
                QfCard(title = a.str("name"), subtitle = "Equity ${Fmt.money(a.dbl("equity"))} · ${a.int("open_positions")} açık · ${a.int("consecutive_losses")} ardışık kayıp") {
                    UsageBar("Günlük kayıp", u.dbl("daily_loss") ?: 0.0, Fmt.pctFraction(a.dbl("daily_pnl_pct")))
                    UsageBar("Haftalık kayıp", u.dbl("weekly_loss") ?: 0.0, Fmt.pctFraction(a.dbl("weekly_pnl_pct")))
                    UsageBar("Drawdown", u.dbl("drawdown") ?: 0.0, Fmt.pctFraction(a.dbl("drawdown_pct")))
                }
            }
        }
        item { SectionTitle("Risk olayları ve uyarılar") }
        val events = d.arr("events").objects()
        if (events.isEmpty()) item { Text("Risk olayı yok", color = Qf.colors.muted) }
        events.forEach { e ->
            item {
                QfCard {
                    KeyValue("${Fmt.dateTime(e.dbl("ts"))} · ${e.str("kind")}", e.str("severity") ?: "", statusColor(if (e.str("severity") == "critical") "failed" else e.str("severity")))
                    Text(e.str("message") ?: "", style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
    confirmStop?.let { on ->
        ConfirmDialog(if (on) "Acil durdurma" else "Durdurmayı kaldır", if (on) "Tüm yeni paper emirler engellenecek." else "Yeni emirlere yeniden izin verilecek.",
            onConfirm = { vm.act(if (on) "Acil durdurma AKTİF" else "Acil durdurma kaldırıldı", { r -> r.emergencyStop(on) }) },
            onDismiss = { confirmStop = null })
    }
    if (edit) {
        val cfg = (state as? com.quantforge.ultimate.domain.UiState.Ready)?.data?.obj("config")
        val bounds = (state as? com.quantforge.ultimate.domain.UiState.Ready)?.data?.obj("bounds")
        val values = remember { mutableStateMapOf<String, String>() }
        AlertDialog(onDismissRequest = { edit = false }, title = { Text("Risk limitleri") }, text = {
            Column(Modifier.fillMaxWidth()) {
                Text("Güvenli aralığın üstü yönetici anahtarı gerektirir (X-Admin-Key).", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                androidx.compose.foundation.lazy.LazyColumn {
                    LABELS.keys.forEach { k ->
                        item {
                            val b = bounds.obj(k)
                            val cur = values[k] ?: (cfg.dbl(k)?.let { if (k in FRACTIONS) Fmt.num(it * 100, 3) else Fmt.num(it, 2) } ?: "")
                            NumberField("${LABELS[k]} [${b.dbl("min")?.let { if (k in FRACTIONS) Fmt.pctFraction(it) else Fmt.num(it) }}–${b.dbl("safe_max")?.let { if (k in FRACTIONS) Fmt.pctFraction(it) else Fmt.num(it) }}]",
                                cur, { values[k] = it }, Modifier.fillMaxWidth(), if (k in FRACTIONS) "%" else null)
                        }
                    }
                }
            }
        }, confirmButton = {
            TextButton(onClick = {
                val changes = values.mapNotNull { (k, v) -> v.toDoubleOrNull()?.let { k to (if (k in FRACTIONS) it / 100 else it) } }.toMap()
                if (changes.isNotEmpty()) vm.act("Limitler güncellendi", { r -> r.updateRisk(toJson(changes) as JsonObject) })
                edit = false
            }) { Text("Kaydet") }
        }, dismissButton = { TextButton(onClick = { edit = false }) { Text("Vazgeç") } })
    }
}
