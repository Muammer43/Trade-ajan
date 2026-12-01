package com.quantforge.ultimate.feature.strategies

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.width
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.ChipSelector
import com.quantforge.ultimate.core.ui.ConfirmDialog
import com.quantforge.ultimate.core.ui.DemoBadge
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.MetricRow
import com.quantforge.ultimate.core.ui.MetricTile
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SectionTitle
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.pnlColor
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.navigation.LocalNav
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

@Composable
fun MetricsBlock(m: JsonObject?, title: String) {
    if (m == null) return
    SectionTitle(title)
    MetricRow {
        MetricTile("İşlem", "${m.int("total_trades") ?: 0}", Modifier.weight(1f))
        MetricTile("Expectancy", Fmt.r(m.dbl("expectancy_r")), Modifier.weight(1f), pnlColor(m.dbl("expectancy_r")))
        MetricTile("PF", Fmt.num(m.dbl("profit_factor")), Modifier.weight(1f))
    }
    MetricRow {
        MetricTile("Net getiri", Fmt.pctFraction(m.dbl("net_return")), Modifier.weight(1f), pnlColor(m.dbl("net_return")))
        MetricTile("Maks DD", Fmt.pctFraction(m.dbl("max_drawdown")), Modifier.weight(1f))
        MetricTile("Sharpe", Fmt.num(m.dbl("sharpe")), Modifier.weight(1f))
    }
    if (m.bool("reliable") == false) Text("Örneklem küçük: istatistikler güvenilir değil.", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall)
}

@Composable
fun StrategyListTab() {
    var status by remember { mutableStateOf("all") }
    val vm = rememberScreenVm("strategies_$status") { it.strategies(if (status == "all") null else status) }
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    val selected = remember { mutableStateListOf<String>() }
    StateScreen(state, onRefresh = { vm.refresh() }, isEmpty = { it.arr("strategies").isEmpty() },
        emptyMessage = "Bu filtrede strateji yok. AI Araştırma Lab'dan keşif başlatın.") { d ->
        item {
            ChipSelector(listOf("all" to "Tümü", "validated" to "Doğrulanmış", "paper" to "Paper'da", "inconclusive" to "Yetersiz kanıt",
                "rejected" to "Reddedilen", "review" to "İncelemede", "demo" to "Demo"), status, { status = it })
        }
        if (selected.size >= 2) item {
            Button(onClick = { nav.navigate("compare/${selected.joinToString(",")}") }) { Text("Seçilen ${selected.size} stratejiyi karşılaştır") }
        }
        d.arr("strategies").objects().forEach { s ->
            val id = s.str("id") ?: return@forEach
            item(key = id) {
                QfCard(onClick = { nav.navigate("strategy/$id") }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = id in selected, onCheckedChange = { if (it) selected.add(id) else selected.remove(id) })
                        Column(Modifier.weight(1f)) {
                            Text(s.str("name") ?: id, style = MaterialTheme.typography.titleSmall)
                            Text("$id · v${s.int("current_version")} · ${s.str("family")}", style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
                        }
                        if (s.bool("is_demo") == true) DemoBadge()
                        Spacer(Modifier.width(6.dp))
                        StatusPill(Fmt.status(s.str("status")), statusColor(s.str("status")))
                    }
                    val oos = s.obj("oos")
                    MetricRow {
                        MetricTile("Skor", Fmt.num(s.dbl("score"), 0), Modifier.weight(1f))
                        MetricTile("Risk puanı", Fmt.num(s.dbl("risk_score"), 0), Modifier.weight(1f))
                        MetricTile("OOS exp.", Fmt.r(oos.dbl("expectancy_r")), Modifier.weight(1f), pnlColor(oos.dbl("expectancy_r")))
                        MetricTile("OOS işlem", "${oos.int("total_trades") ?: 0}", Modifier.weight(1f))
                    }
                    val fit = s.arr("market_fit")
                    if (fit.isNotEmpty()) Text("Uyumlu rejimler: " + fit.joinToString { e -> Fmt.regime(((e as? JsonArray)?.getOrNull(0) as? JsonPrimitive)?.content) },
                        style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                }
            }
        }
    }
}

@Composable
fun StrategyDetailScreen(id: String) {
    val vm = rememberScreenVm("strategy_$id") { it.strategy(id) }
    val state by vm.state.collectAsState()
    var explanation by remember { mutableStateOf<String?>(null) }
    var confirm by remember { mutableStateOf<Pair<String, String>?>(null) }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val s = d.obj("strategy")
        val versions = d.arr("versions").objects()
        val active = versions.firstOrNull { it.bool("active") == true } ?: versions.firstOrNull()
        val metrics = active.obj("metrics")
        item {
            QfCard(title = s.str("name"), subtitle = "${s.str("id")} · ${s.str("symbol")} ${s.str("timeframe")} · DNA ${s.str("dna_hash")}",
                action = { StatusPill(Fmt.status(s.str("status")), statusColor(s.str("status"))) }) {
                Text(s.str("description") ?: "", style = MaterialTheme.typography.bodySmall)
                if (s.bool("is_demo") == true) Row { DemoBadge(); Text("  Demo strateji – gerçek veriyle doğrulanmadı.", style = MaterialTheme.typography.bodySmall) }
                if (metrics.bool("exploratory") == true) Text("Keşif amaçlı: anlamlı bir hipotezle desteklenmedi.", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall)
                ActionRow {
                    when (s.str("status")) {
                        "validated" -> SmallButton("Paper'da aktifleştir", { vm.act("Aktifleştirildi", { r -> r.strategyAction(id, "activate") }) })
                        "paper" -> SmallButton("Pasifleştir", { vm.act("Pasifleştirildi", { r -> r.strategyAction(id, "deactivate") }) })
                        "review" -> SmallButton("İncelendi → doğrulanmış", { vm.act("Geri alındı", { r -> r.strategyAction(id, "reinstate") }) })
                    }
                    if (s.str("status") != "retired") SmallButton("Emekli et", { confirm = "retire" to "Strateji emekliye ayrılacak (silinmez)." })
                    SmallButton("Açıkla", { vm.act(null, { r -> r.explainStrategy(id) }, { res -> explanation = (res as? JsonObject).str("text") }) })
                }
            }
        }
        item {
            QfCard(title = "Doğrulama sonuçları") {
                MetricsBlock(metrics.obj("is"), "Eğitim (in-sample)")
                MetricsBlock(metrics.obj("oos"), "Örneklem dışı (validation + test)")
                MetricsBlock(metrics.obj("cost_stress"), "Maliyet stresi (2× spread/slippage)")
                val wf = metrics.obj("walk_forward"); val mc = metrics.obj("monte_carlo"); val dsr = metrics.obj("deflated_sharpe")
                SectionTitle("Sağlamlık")
                KeyValue("Walk-forward kârlı kat oranı", Fmt.pctFraction(wf.dbl("positive_folds_share"), 0))
                KeyValue("Walk-forward OOS expectancy", Fmt.r(wf.dbl("oos_expectancy_r")))
                KeyValue("Monte Carlo zarar olasılığı", Fmt.pctFraction(mc.dbl("prob_loss"), 0))
                KeyValue("Monte Carlo DD (p95)", Fmt.pctFraction(mc.dbl("max_dd_p95")))
                KeyValue("Deflated Sharpe", Fmt.num(dsr.dbl("dsr")))
                KeyValue("Parametre kararlılığı", Fmt.pctFraction(metrics.obj("sensitivity").dbl("stable_share"), 0))
                KeyValue("Rejim genişliği", Fmt.pctFraction(metrics.dbl("regime_breadth"), 0))
            }
        }
        val reasons = active.arr("failure_reasons")
        if (reasons.isNotEmpty()) item {
            QfCard(title = "Neden kabul edilmedi?") {
                reasons.forEach { Text("• ${(it as? JsonPrimitive)?.content}", style = MaterialTheme.typography.bodySmall) }
            }
        }
        active.obj("autopsy")?.let { a ->
            item {
                QfCard(title = "Strategy Autopsy", subtitle = "Birincil neden: ${a.str("primary_cause")}") {
                    KeyValue("En kötü rejim", Fmt.regime(a.str("worst_regime")))
                    KeyValue("Stop ile kapanma oranı", Fmt.pctFraction(a.dbl("stop_exit_share"), 0))
                    KeyValue("Gap'li stop oranı", Fmt.pctFraction(a.dbl("gap_stop_share"), 0))
                    KeyValue("Maliyetler", Fmt.money(a.dbl("costs_total")))
                    KeyValue("Maliyet öncesi brüt", Fmt.money(a.dbl("gross_pnl_before_costs")))
                    KeyValue("Maliyet kenarı yok etti mi?", if (a.bool("cost_killed_edge") == true) "Evet" else "Hayır")
                    a.obj("stop_losses_by_hour_utc")?.let { h ->
                        KeyValue("Stop yoğun saatler (UTC)", h.entries.joinToString { "${it.key}:00×${(it.value as? JsonPrimitive)?.content}" })
                    }
                    a.arr("fragile_parameters").objects().forEach { f ->
                        KeyValue("Kırılgan parametre ${f.str("param")}", Fmt.r(f.dbl("expectancy_change_r")), Qf.colors.warning)
                    }
                    a.arr("statistical_causes").forEach { Text("İstatistiksel: ${(it as? JsonPrimitive)?.content}", style = MaterialTheme.typography.bodySmall) }
                    a.arr("data_causes").forEach { Text("Veri: ${(it as? JsonPrimitive)?.content}", style = MaterialTheme.typography.bodySmall) }
                }
            }
        }
        item {
            QfCard(title = "Rejim performansı (OOS)") {
                val rp = active.obj("regime_performance")
                if (rp == null || rp.isEmpty()) Text("Veri yok", color = Qf.colors.muted)
                rp?.entries?.forEach { (k, v) ->
                    val o = v as? JsonObject
                    KeyValue("${Fmt.regime(k)} (${o.int("trades")} işlem)", Fmt.r(o.dbl("expectancy_r")), pnlColor(o.dbl("expectancy_r")))
                }
            }
        }
        item {
            QfCard(title = "Versiyon geçmişi") {
                versions.forEach { v ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("v${v.int("version")} · ${Fmt.dateTime(v.dbl("created_at"))}", modifier = Modifier.weight(1f))
                        if (v.bool("active") == true) StatusPill("AKTİF", Qf.colors.positive)
                        else SmallButton("Bu versiyona geç", { vm.act("Versiyon değişti; yeniden doğrulama gerekli", { r -> r.promoteVersion(id, v.int("version") ?: 1) }) })
                    }
                    Text(v.obj("params")?.entries?.joinToString { "${it.key}=${(it.value as? JsonPrimitive)?.content}" } ?: "",
                        style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
                }
            }
        }
    }
    explanation?.let { text ->
        AlertDialog(onDismissRequest = { explanation = null }, title = { Text("Açıklama") }, text = { Text(text) },
            confirmButton = { TextButton(onClick = { explanation = null }) { Text("Kapat") } })
    }
    confirm?.let { (action, text) ->
        ConfirmDialog("Emin misiniz?", text, onConfirm = { vm.act("Tamam", { r -> r.strategyAction(id, action) }) }, onDismiss = { confirm = null })
    }
}

@Composable
fun StrategyCompareScreen(ids: List<String>) {
    val vm = rememberScreenVm("compare_${ids.joinToString()}") { r ->
        val res = r.compareStrategies(ids)
        com.quantforge.ultimate.data.Fetched(res, System.currentTimeMillis(), false)
    }
    val state by vm.state.collectAsState()
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        d.arr("strategies").objects().forEach { s ->
            item {
                QfCard(title = s.str("name"), subtitle = "${s.str("id")} · ${Fmt.status(s.str("status"))}") {
                    MetricsBlock(s.obj("oos"), "Örneklem dışı")
                    KeyValue("Skor", Fmt.num(s.dbl("score"), 1))
                    KeyValue("Walk-forward", Fmt.pctFraction(s.dbl("walk_forward"), 0))
                    KeyValue("MC zarar olasılığı", Fmt.pctFraction(s.obj("monte_carlo").dbl("prob_loss"), 0))
                    s.obj("score_breakdown")?.entries?.forEach { (k, v) ->
                        KeyValue(k, Fmt.num((v as? JsonPrimitive)?.content?.toDoubleOrNull()))
                    }
                }
            }
        }
    }
}
