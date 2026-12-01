package com.quantforge.ultimate.feature.backtest

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.BarChart
import com.quantforge.ultimate.core.ui.Dropdown
import com.quantforge.ultimate.core.ui.Histogram
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.LineChart
import com.quantforge.ultimate.core.ui.NumberField
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SectionTitle
import com.quantforge.ultimate.core.ui.Series
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.pnlColor
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.doubles
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.numberMap
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.points
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.Fetched
import com.quantforge.ultimate.data.jsonOf
import com.quantforge.ultimate.feature.calendar.CalendarTab
import com.quantforge.ultimate.feature.strategies.MetricsBlock
import com.quantforge.ultimate.navigation.LocalNav
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

@Composable
fun BacktestHub() {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    Column(Modifier.fillMaxSize()) {
        TabRow(selectedTabIndex = tab) {
            listOf("Backtest Laboratuvarı", "Backtest Takvimi").forEachIndexed { i, t ->
                Tab(selected = tab == i, onClick = { tab = i }, text = { Text(t) }, modifier = Modifier.testTag("backtest_tab_$i"))
            }
        }
        if (tab == 0) BacktestLabTab() else CalendarTab()
    }
}

@Composable
private fun ComparisonCard(title: String, result: JsonObject) {
    QfCard(title = title) {
        val curves = result.obj("equity_curves")
        LineChart(curves?.entries?.map { (k, v) -> Series(k, (v as? JsonArray)?.points() ?: emptyList()) } ?: emptyList(), fill = false,
            yFormat = { Fmt.money(it) })
        val rows = (result.arr("table").objects() + result.arr("ranking").objects())
        rows.forEach { r ->
            SectionTitle((r.int("rank")?.let { "#$it " } ?: "") + (r.str("label") ?: r.str("strategy") ?: ""))
            KeyValue("Net getiri", Fmt.pctFraction(r.dbl("net_return")), pnlColor(r.dbl("net_return")))
            KeyValue("Maks DD", Fmt.pctFraction(r.dbl("max_drawdown")))
            KeyValue("Expectancy", Fmt.r(r.dbl("expectancy_r")))
            KeyValue("PF / işlem", "${Fmt.num(r.dbl("profit_factor"))} / ${r.int("total_trades") ?: r.int("trades") ?: 0}")
            if (r.bool("reliable") == false) Text("Örneklem yetersiz", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall)
        }
        result.arr("errors").objects().forEach { Text("${it.str("label")}: ${it.str("error")}", color = Qf.colors.negative, style = MaterialTheme.typography.bodySmall) }
        result.obj("rules")?.let { Text("Kurallar: aynı sermaye (${Fmt.money(it.dbl("capital"))}), aynı risk (${Fmt.pctFraction(it.dbl("risk_per_trade"))}), aynı maliyetler.",
            style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted) }
    }
}

@Composable
fun BacktestLabTab() {
    val vm = rememberScreenVm("backtest_lab") { r ->
        val bt = r.backtests(); val st = r.strategies(null)
        Fetched(JsonObject(mapOf("backtests" to (bt.data["backtests"] ?: JsonArray(emptyList())),
            "strategies" to (st.data["strategies"] ?: JsonArray(emptyList())))), bt.updatedAt, bt.fromCache, bt.error)
    }
    RefreshOn(vm, "job")
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    var strategyId by rememberSaveable { mutableStateOf<String?>(null) }
    var days by rememberSaveable { mutableStateOf("180") }
    var capital by rememberSaveable { mutableStateOf("10000") }
    var risk by rememberSaveable { mutableStateOf("0.5") }
    var spreadMul by rememberSaveable { mutableStateOf("1.0") }
    var slipTicks by rememberSaveable { mutableStateOf("1") }
    var commission by rememberSaveable { mutableStateOf("") }
    val selectedBt = remember { mutableStateListOf<String>() }
    val arenaIds = remember { mutableStateListOf<String>() }
    var comparison by remember { mutableStateOf<Pair<String, JsonObject>?>(null) }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val strategies = d.arr("strategies").objects()
        item {
            QfCard(title = "Backtest oluştur", subtitle = "Olay güdümlü motor: spread, komisyon, slippage, gecikme, aynı-mum belirsizliği") {
                if (strategies.isEmpty()) Text("Önce strateji gerekiyor (AI Araştırma Lab).", color = Qf.colors.warning)
                Dropdown("Strateji", strategies.map { (it.str("id") ?: "") to "${it.str("name")} (${Fmt.status(it.str("status"))})" }, strategyId, { strategyId = it })
                ActionRow {
                    NumberField("Geçmiş", days, { days = it }, Modifier.weight(1f), "gün")
                    NumberField("Sermaye", capital, { capital = it }, Modifier.weight(1f), "$")
                }
                ActionRow {
                    NumberField("İşlem riski", risk, { risk = it }, Modifier.weight(1f), "%")
                    NumberField("Spread çarpanı", spreadMul, { spreadMul = it }, Modifier.weight(1f), "×")
                }
                ActionRow {
                    NumberField("Slippage", slipTicks, { slipTicks = it }, Modifier.weight(1f), "tick")
                    NumberField("Komisyon/lot", commission, { commission = it }, Modifier.weight(1f), "$")
                }
                Button(enabled = strategyId != null, modifier = Modifier.fillMaxWidth().testTag("run_backtest"), onClick = {
                    val start = System.currentTimeMillis() / 1000 - (days.toLongOrNull() ?: 180) * 86400
                    val cost = buildMap<String, Any> {
                        spreadMul.toDoubleOrNull()?.let { put("spread_multiplier", it) }
                        slipTicks.toDoubleOrNull()?.let { put("slippage_ticks", it) }
                        commission.toDoubleOrNull()?.let { put("commission_per_lot", it) }
                    }
                    vm.act("Backtest kuyruğa alındı", { r ->
                        r.createBacktest(jsonOf("strategy_id" to strategyId, "start_ts" to start, "capital" to (capital.toDoubleOrNull() ?: 10000.0),
                            "risk_per_trade" to (risk.toDoubleOrNull() ?: 0.5) / 100, "cost" to cost))
                    })
                }) { Text("Testi başlat") }
                ActionRow {
                    SmallButton("What-If", enabled = strategyId != null, onClick = {
                        vm.act(null, { r -> r.whatIf(jsonOf("strategy_id" to strategyId, "capital" to (capital.toDoubleOrNull() ?: 10000.0),
                            "base_risk" to (risk.toDoubleOrNull() ?: 0.5) / 100, "scenarios" to listOf(
                                mapOf("label" to "risk %0,25", "risk_per_trade" to 0.0025),
                                mapOf("label" to "stop ×1,5", "stop_atr" to 3.0),
                                mapOf("label" to "spread ×2", "spread_multiplier" to 2.0),
                                mapOf("label" to "4h zaman dilimi", "timeframe" to "4h")))) },
                            { res -> comparison = "What-If simülasyonu" to (res as JsonObject) })
                    })
                    SmallButton("Arena (${arenaIds.size})", enabled = arenaIds.size >= 2, onClick = {
                        val start = System.currentTimeMillis() / 1000 - (days.toLongOrNull() ?: 180) * 86400
                        vm.act(null, { r -> r.arena(jsonOf("strategy_ids" to arenaIds.toList(), "start_ts" to start,
                            "capital" to (capital.toDoubleOrNull() ?: 10000.0), "risk_per_trade" to (risk.toDoubleOrNull() ?: 0.5) / 100)) },
                            { res -> comparison = "Strategy Competition Arena" to (res as JsonObject) })
                    })
                }
                if (strategies.isNotEmpty()) {
                    SectionTitle("Arena katılımcıları")
                    strategies.take(12).forEach { s ->
                        val id = s.str("id") ?: return@forEach
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(id in arenaIds, { if (it) arenaIds.add(id) else arenaIds.remove(id) })
                            Text(s.str("name") ?: id, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
            }
        }
        comparison?.let { (t, res) -> item { ComparisonCard(t, res) } }
        item {
            ActionRow {
                SectionTitle("Sonuçlar", Modifier.weight(1f))
                SmallButton("Seçilenleri karşılaştır (${selectedBt.size})", enabled = selectedBt.size >= 2, onClick = {
                    vm.act(null, { r -> r.compareBacktests(selectedBt.toList()) }, { res -> comparison = "Backtest karşılaştırma" to (res as JsonObject) })
                })
            }
        }
        val runs = d.arr("backtests").objects()
        if (runs.isEmpty()) item { Text("Henüz backtest yok.", color = Qf.colors.muted) }
        runs.forEach { b ->
            val id = b.str("id") ?: return@forEach
            item(key = id) {
                val m = b.obj("metrics")
                QfCard(onClick = { nav.navigate("backtest_detail/$id") }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(id in selectedBt, { if (it) selectedBt.add(id) else selectedBt.remove(id) })
                        Column(Modifier.weight(1f)) {
                            Text(b.str("label") ?: id, style = MaterialTheme.typography.titleSmall)
                            Text("${b.str("symbol")} ${b.str("timeframe")} · ${Fmt.date(b.dbl("start_ts"))}–${Fmt.date(b.dbl("end_ts"))}",
                                style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
                        }
                        Text(Fmt.pctFraction(m.dbl("net_return")), color = pnlColor(m.dbl("net_return")))
                    }
                    if (m.bool("reliable") == false) StatusPill("ÖRNEKLEM YETERSİZ", Qf.colors.warning)
                }
            }
        }
    }
}

@Composable
fun BacktestDetailScreen(id: String) {
    val vm = rememberScreenVm("bt_$id") { it.backtest(id) }
    val state by vm.state.collectAsState()
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val res = d.obj("result"); val m = d.obj("metrics"); val data = res.obj("data")
        item {
            QfCard(title = d.str("label"), subtitle = "${d.str("symbol")} ${d.str("timeframe")} · ${data.str("provider")}" +
                if (data.bool("is_demo") == true) " · DEMO" else "") {
                MetricsBlock(m, "Performans")
                KeyValue("Brüt kâr / zarar", "${Fmt.money(m.dbl("gross_profit"))} / ${Fmt.money(m.dbl("gross_loss"))}")
                KeyValue("Win rate", Fmt.pctFraction(m.dbl("win_rate")))
                KeyValue("Ortalama R", Fmt.r(m.dbl("average_r")))
                KeyValue("Sortino / Calmar", "${Fmt.num(m.dbl("sortino"))} / ${Fmt.num(m.dbl("calmar"))}")
                KeyValue("Recovery factor", Fmt.num(m.dbl("recovery_factor")))
                KeyValue("Ort. tutma süresi", "${Fmt.num(m.dbl("avg_holding_hours"), 1)} sa")
                KeyValue("Ardışık kazanç / kayıp", "${m.int("max_consecutive_wins")} / ${m.int("max_consecutive_losses")}")
                KeyValue("Long", "${m.obj("long").int("trades")} işlem · ${Fmt.money(m.obj("long").dbl("net"))}")
                KeyValue("Short", "${m.obj("short").int("trades")} işlem · ${Fmt.money(m.obj("short").dbl("net"))}")
                KeyValue("Komisyon + spread", "${Fmt.money(m.dbl("total_commission"))} + ${Fmt.money(m.dbl("total_spread_cost"))}")
                KeyValue("Aynı-mum belirsiz işlem", "${m.int("ambiguous_trades") ?: 0} (${Fmt.pctFraction(m.dbl("ambiguous_share"), 0)})")
            }
        }
        item { QfCard(title = "Equity eğrisi") { LineChart(listOf(Series("equity", res.arr("equity_curve").points())), yFormat = { Fmt.money(it) }) } }
        item { QfCard(title = "Drawdown") { LineChart(listOf(Series("dd", res.arr("drawdown_curve").points(), Qf.colors.negative)), yFormat = { Fmt.pct(it) }) } }
        item {
            QfCard(title = "Aylık getiriler") {
                BarChart(res.numberMap("monthly_returns").map { it.first.takeLast(5) to it.second * 100 }, format = { Fmt.pct(it) })
            }
        }
        item {
            QfCard(title = "İşlem dağılımı (R)") {
                val td = res.obj("trade_distribution")
                Histogram(td.arr("bins").doubles(), td.arr("counts").doubles())
            }
        }
        item {
            QfCard(title = "Rejim performansı") {
                res.obj("regime_performance")?.entries?.forEach { (k, v) ->
                    val o = v as? JsonObject
                    KeyValue("${Fmt.regime(k)} (${o.int("trades")})", Fmt.r(o.dbl("expectancy_r")), pnlColor(o.dbl("expectancy_r")))
                } ?: Text("Rejim modeli yok", color = Qf.colors.muted)
            }
        }
        item {
            QfCard(title = "Varsayımlar") {
                res.obj("assumptions")?.entries?.forEach { (k, v) -> KeyValue(k, v.toString().trim('"')) }
                res.obj("diagnostics")?.let { dg ->
                    KeyValue("Sinyal / atlanan (boyut)", "${dg.int("signals")} / ${dg.int("skipped_size")}")
                    KeyValue("Pozisyondayken yok sayılan", "${dg.int("ignored_while_in_position")}")
                    KeyValue("Kısmi dolum", "${dg.int("partial_fills")}")
                }
            }
        }
        item {
            QfCard(title = "İşlemler (son ${res.arr("trades").size})") {
                res.arr("trades").objects().takeLast(40).reversed().forEach { t ->
                    KeyValue("${Fmt.dateTime(t.dbl("entry_ts"))} ${t.str("side")} ${t.str("exit_reason")}" + if (t.bool("ambiguous") == true) " ⚠" else "",
                        "${Fmt.r(t.dbl("r_multiple"))} · ${Fmt.signedMoney(t.dbl("pnl"))}", pnlColor(t.dbl("pnl")))
                }
            }
        }
        item { StatusPill(Fmt.status(d.str("status")), statusColor(d.str("status"))) }
    }
}
