package com.quantforge.ultimate.feature.markets

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import com.quantforge.ultimate.core.theme.NumberStyle
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.CandleChart
import com.quantforge.ultimate.core.ui.CandleUi
import com.quantforge.ultimate.core.ui.ChipSelector
import com.quantforge.ultimate.core.ui.DemoBadge
import com.quantforge.ultimate.core.ui.KeyValue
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
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.Fetched
import com.quantforge.ultimate.navigation.LocalNav
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.doubleOrNull

private val CLASS_TR = mapOf("metal" to "Altın", "forex" to "Forex", "crypto" to "Kripto")

@Composable
fun MarketsScreen() {
    val vm = rememberScreenVm("markets") { it.markets() }
    RefreshOn(vm, "job")
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    var filter by remember { mutableStateOf("all") }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        item {
            ChipSelector(listOf("all" to "Tümü", "metal" to "XAUUSD", "forex" to "Forex", "crypto" to "Kripto"), filter, { filter = it })
        }
        item {
            ActionRow {
                Button(onClick = {
                    vm.act("Senkronizasyon kuyruğa alındı", { r -> r.sync(listOf("XAUUSD", "EURUSD", "USDJPY", "GBPUSD"), "1h") })
                    vm.act(null, { r -> r.sync(listOf("BTCUSDT", "ETHUSDT", "SOLUSDT"), "1h") })
                }, modifier = Modifier.testTag("sync_all")) { Text("Tümünü senkronize et (1h)") }
            }
        }
        val markets = d.arr("markets").objects().filter { filter == "all" || it.str("asset_class") == filter }
        markets.forEach { m ->
            item(key = m.str("symbol")) {
                QfCard(onClick = { nav.navigate("market/${m.str("symbol")}") }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(m.str("symbol") ?: "", style = MaterialTheme.typography.titleMedium)
                                Spacer(Modifier.width(8.dp))
                                Text(CLASS_TR[m.str("asset_class")] ?: "", style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
                                if (m.bool("is_demo") == true) { Spacer(Modifier.width(8.dp)); DemoBadge() }
                            }
                            Text("Oturum: ${m.str("session")} · spread varsayımı ${m.dbl("spread_assumption")}",
                                style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(Fmt.price(m.dbl("price")), style = NumberStyle)
                            Text(Fmt.signedPct(m.dbl("change_24h_pct")), color = pnlColor(m.dbl("change_24h_pct")),
                                style = MaterialTheme.typography.labelMedium)
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusPill(Fmt.status(m.str("data_status")), statusColor(if (m.bool("is_demo") == true) "demo" else m.str("data_status")))
                        Spacer(Modifier.width(8.dp))
                        Text("Vol (yıllık) ${Fmt.pct(m.dbl("volatility_ann_pct"), 1)} · kalite ${Fmt.num(m.dbl("quality_score"), 0)} · ${m.str("provider") ?: "sağlayıcı yok"}",
                            style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
                    }
                }
            }
        }
    }
}

@Composable
fun MarketDetailScreen(symbol: String) {
    var tf by remember { mutableStateOf("1h") }
    val vm = rememberScreenVm("market_${symbol}_$tf") { r ->
        val c = r.candles(symbol, tf, 150)
        val reg = runCatching { r.regime(symbol, tf) }.getOrNull()
        val q = runCatching { r.quality(symbol, tf) }.getOrNull()
        Fetched(buildJsonObject {
            put("candles", c.data["candles"] ?: JsonArray(emptyList()))
            put("is_demo", c.data["is_demo"] ?: JsonPrimitive(false))
            put("provider", c.data["provider"] ?: JsonPrimitive(""))
            reg?.let { put("regime", it) }
            q?.let { put("quality", it) }
        }, c.updatedAt, c.fromCache, c.error)
    }
    val state by vm.state.collectAsState()
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        item {
            ChipSelector(listOf("5m", "15m", "30m", "1h", "4h", "1d").map { it to it }, tf, { tf = it })
        }
        item {
            val candles = d.arr("candles").mapNotNull { e ->
                val a = e as? JsonArray ?: return@mapNotNull null
                val v = a.map { (it as? JsonPrimitive)?.doubleOrNull }
                if (v.size >= 5 && v.take(5).all { it != null }) CandleUi(v[0]!!, v[1]!!, v[2]!!, v[3]!!, v[4]!!) else null
            }
            QfCard(title = "$symbol · $tf", subtitle = "Kaynak: ${d.str("provider")} · ${candles.size} kapanmış mum",
                action = { if (d.bool("is_demo") == true) DemoBadge() }) {
                CandleChart(candles.takeLast(120))
                ActionRow {
                    SmallButton("Bu zaman dilimini senkronize et", { vm.act("Kuyruğa alındı", { r -> r.sync(listOf(symbol), tf, 2000) }) })
                }
            }
        }
        item {
            val reg = d["regime"] as? kotlinx.serialization.json.JsonObject
            QfCard(title = "Piyasa rejimi") {
                if (reg == null) Text("Rejim hesaplanamadı (yetersiz veri).", color = Qf.colors.muted)
                else {
                    KeyValue("Rejim", Fmt.regime(reg.str("regime")))
                    KeyValue("Güven", Fmt.pctFraction(reg.dbl("confidence"), 0),
                        if (reg.bool("low_confidence") == true) Qf.colors.warning else null)
                    KeyValue("Model", "${reg.str("model_version")} · doğruluk ${Fmt.pctFraction(reg.dbl("model_accuracy"), 1)}")
                    if (reg.bool("low_confidence") == true) Text("Düşük güven: sınıflandırma belirsiz.", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
        item {
            val q = d["quality"] as? kotlinx.serialization.json.JsonObject
            QfCard(title = "Veri bütünlüğü") {
                if (q == null) Text("Kalite raporu yok.", color = Qf.colors.muted)
                else {
                    KeyValue("Skor", Fmt.num(q.dbl("score"), 1), if (q.bool("blocking") == true) Qf.colors.negative else Qf.colors.positive)
                    KeyValue("Eksik mum (açık seansta)", "${q.dbl("missing_bars")?.toInt() ?: 0}")
                    KeyValue("OHLC ihlali", "${q.dbl("ohlc_violations")?.toInt() ?: 0}")
                    KeyValue("Anormal sıçrama", "${q.dbl("abnormal_moves")?.toInt() ?: 0}")
                    KeyValue("Gecikme", Fmt.minutes((q.dbl("lag_seconds") ?: 0.0) / 60))
                    if (q.bool("blocking") == true) Text("Veri kalitesi düşük: yeni işlem/backtest engellenir.", color = Qf.colors.negative)
                    SectionTitle("Bulgular")
                    q.arr("issues").forEach { Text("• ${(it as? JsonPrimitive)?.content}", style = MaterialTheme.typography.bodySmall) }
                }
            }
        }
    }
}
