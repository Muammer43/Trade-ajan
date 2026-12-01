package com.quantforge.ultimate.feature.adaptive

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.Dropdown
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.LineChart
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SectionTitle
import com.quantforge.ultimate.core.ui.Series
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.feature.research.SYMBOLS
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

@Composable
fun AdaptiveScreen() {
    val vm = rememberScreenVm("adaptive") { it.adaptiveStatus() }
    RefreshOn(vm, "adaptive")
    val state by vm.state.collectAsState()
    var symbol by rememberSaveable { mutableStateOf("XAUUSD") }
    var tf by rememberSaveable { mutableStateOf("1h") }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val learning = d.obj("learning")
        item {
            QfCard(title = "Adaptif seçim", subtitle = "Şüpheci önsel (${Fmt.num(learning.dbl("prior_strength"), 0)} sıfır-beklentili sahte işlem) + alt güven sınırı") {
                Dropdown("Sembol", SYMBOLS.map { it to it }, symbol, { symbol = it })
                Dropdown("Zaman dilimi", listOf("15m", "1h", "4h", "1d").map { it to it }, tf, { tf = it })
                ActionRow {
                    SmallButton("Rejim + strateji seç", { vm.act("Karar kaydedildi", { r -> r.adaptiveSelect(symbol, tf) }) })
                    SmallButton("Drift kontrol", { vm.act(null, { r -> r.adaptiveDrift(symbol, tf) }, { res ->
                        val o = res as? JsonObject
                        vm.say(if (o.str("reason") != null) o.str("reason")!! else "Drift: ${o?.get("drift")} · güven ${o.dbl("trust")}")
                    }) })
                }
                ActionRow {
                    SmallButton("Performans izleme", { vm.act("İzleme tamamlandı", { r -> r.adaptiveMonitor() }) })
                    SmallButton("Önceki modele dön", { vm.act("Rejim modeli geri alındı", { r -> r.adaptiveRollback(symbol, tf) }) })
                }
            }
        }
        item {
            QfCard(title = "Öğrenme durumu") {
                KeyValue("Toplam karar", "${learning.dbl("decisions")?.toInt() ?: 0}")
                KeyValue("Son karar", Fmt.dateTime(learning.dbl("last_decision_at")))
                learning.arr("models").objects().forEach { m ->
                    SectionTitle("${m.str("symbol")} ${m.str("timeframe")} · ${m.str("version")}")
                    KeyValue("Doğruluk", Fmt.pctFraction(m.dbl("accuracy"), 1))
                    KeyValue("Güven katsayısı", Fmt.num(m.dbl("trust")))
                    KeyValue("Oluşturma", Fmt.dateTime(m.dbl("created_at")))
                    val hist = m.arr("accuracy_history").objects().mapNotNull { h -> h.dbl("accuracy")?.let { a -> (h.dbl("ts") ?: 0.0) to a } }
                    if (hist.size >= 2) LineChart(listOf(Series("doğruluk", hist)), fill = false, yFormat = { Fmt.pctFraction(it, 0) })
                }
            }
        }
        val review = d.arr("in_review").objects()
        if (review.isNotEmpty()) item {
            QfCard(title = "İnceleme modundaki stratejiler") {
                review.forEach { KeyValue(it.str("name") ?: "", Fmt.dateTime(it.dbl("updated_at")), Qf.colors.warning) }
            }
        }
        item { SectionTitle("Karar geçmişi ve açıklamalar") }
        d.arr("decisions").objects().forEach { dec ->
            item {
                val ex = dec.obj("explanation")
                QfCard(title = "${dec.str("symbol")} ${dec.str("timeframe")} · ${Fmt.regime(dec.str("regime"))}", subtitle = Fmt.dateTime(dec.dbl("ts"))) {
                    Text(ex.str("summary") ?: "", style = MaterialTheme.typography.bodyMedium)
                    KeyValue("Rejim güveni", Fmt.pctFraction(dec.dbl("regime_confidence"), 0))
                    KeyValue("Karar güveni", Fmt.pctFraction(dec.dbl("confidence"), 0))
                    ex.obj("chosen")?.let { c ->
                        KeyValue("Seçilen beklenti (sonsal)", Fmt.r(c.dbl("posterior_expectancy_r")))
                        KeyValue("P(beklenti>0)", Fmt.pctFraction(c.dbl("prob_positive"), 0))
                    }
                    ex.str("method")?.let { Text("Yöntem: $it", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted) }
                    ex.arr("risks").forEach { Text("Risk: ${(it as? JsonPrimitive)?.content}", style = MaterialTheme.typography.bodySmall, color = Qf.colors.warning) }
                    ex.arr("alternatives_not_chosen").objects().take(4).forEach { a ->
                        Text("✖ ${a.str("name")}: ${a.arr("reasons").joinToString { (it as? JsonPrimitive)?.content ?: "" }}",
                            style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                    }
                    ex.arr("flags").forEach { Text("⚑ ${(it as? JsonPrimitive)?.content}", style = MaterialTheme.typography.bodySmall, color = Qf.colors.warning) }
                }
            }
        }
    }
}
