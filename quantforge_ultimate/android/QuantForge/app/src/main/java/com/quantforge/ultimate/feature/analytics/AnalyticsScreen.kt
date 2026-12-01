package com.quantforge.ultimate.feature.analytics

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.BarChart
import com.quantforge.ultimate.core.ui.Dropdown
import com.quantforge.ultimate.core.ui.Histogram
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.Legend
import com.quantforge.ultimate.core.ui.LineChart
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.RegimeTimeline
import com.quantforge.ultimate.core.ui.Series
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.pnlColor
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
import com.quantforge.ultimate.feature.research.SYMBOLS
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonObject

private val REGIME_COLORS = mapOf(
    "strong_trend" to Color(0xFF2ECC8F), "weak_trend" to Color(0xFF86D9B5), "sideways" to Color(0xFF8A94A8),
    "high_volatility" to Color(0xFFF0566B), "low_volatility" to Color(0xFF5AA9FF), "volatility_expansion" to Color(0xFFF2A93B),
    "volatility_contraction" to Color(0xFF8C7CF0), "unstable" to Color(0xFFB0306A), "transition" to Color(0xFF555E70),
)

@Composable
fun AnalyticsScreen() {
    var symbol by rememberSaveable { mutableStateOf("XAUUSD") }
    val vm = rememberScreenVm("analytics_$symbol") { r ->
        val a = r.analytics()
        val tl = runCatching { r.regimeTimeline(symbol, "1h").data }.getOrNull()
        Fetched(JsonObject(a.data + (tl?.let { mapOf("timeline" to it) } ?: emptyMap())), a.updatedAt, a.fromCache, a.error)
    }
    val state by vm.state.collectAsState()
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        item { QfCard(title = "Equity eğrisi (tüm paper hesaplar)") { LineChart(listOf(Series("equity", d.arr("equity_curve").points())), yFormat = { Fmt.money(it) }) } }
        item { QfCard(title = "Drawdown") { LineChart(listOf(Series("dd", d.arr("drawdown_curve").points(), Qf.colors.negative)), yFormat = { Fmt.pct(it) }) } }
        item { QfCard(title = "Aylık K/Z") { BarChart(d.numberMap("monthly_pnl"), format = { Fmt.money(it) }) } }
        item {
            QfCard(title = "Strateji performansı") {
                val m = d.obj("by_strategy")
                if (m.isNullOrEmpty()) Text("Kapanmış işlem yok", color = Qf.colors.muted)
                m?.entries?.forEach { (_, v) -> val o = v as JsonObject
                    KeyValue("${o.str("name")} (${o.int("trades")})", Fmt.signedMoney(o.dbl("pnl")), pnlColor(o.dbl("pnl"))) }
            }
        }
        item {
            QfCard(title = "Varlık performansı") {
                val m = d.obj("by_asset")
                if (m.isNullOrEmpty()) Text("Kapanmış işlem yok", color = Qf.colors.muted)
                m?.entries?.forEach { (k, v) -> val o = v as JsonObject
                    KeyValue("$k (${o.int("trades")} · ${o.int("wins")} kazanç)", Fmt.signedMoney(o.dbl("pnl")), pnlColor(o.dbl("pnl"))) }
            }
        }
        item {
            QfCard(title = "İşlem dağılımı & risk/getiri") {
                val h = d.obj("r_distribution")
                Histogram(h.arr("bins").doubles(), h.arr("counts").doubles())
                val rr = d.obj("risk_return")
                KeyValue("Ortalama R / std", "${Fmt.r(rr.dbl("mean_r"))} / ${Fmt.num(rr.dbl("std_r"))}")
                if (rr.bool("reliable") == false) Text("30'dan az işlem: istatistik güvenilir değil.", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall)
            }
        }
        item {
            QfCard(title = "Market Regime Timeline") {
                Dropdown("Sembol", SYMBOLS.map { it to it }, symbol, { symbol = it })
                val tl = d.obj("timeline")
                if (tl == null) Text("Bu sembol için veri yok.", color = Qf.colors.muted)
                else {
                    val segs = tl.arr("segments").objects().map { Triple(it.str("regime") ?: "unknown", it.dbl("start_ts") ?: 0.0, it.dbl("end_ts") ?: 0.0) }
                    RegimeTimeline(segs, { REGIME_COLORS[it] ?: Qf.colors.muted })
                    Legend(REGIME_COLORS.entries.filter { e -> segs.any { it.first == e.key } }.map { Fmt.regime(it.key) to it.value })
                    Text("Model ${tl.str("model_version")} · ${segs.size} dönem", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                }
            }
        }
    }
}
