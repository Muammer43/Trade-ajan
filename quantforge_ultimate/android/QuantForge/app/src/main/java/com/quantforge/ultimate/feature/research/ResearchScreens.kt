package com.quantforge.ultimate.feature.research

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.Dropdown
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.MetricRow
import com.quantforge.ultimate.core.ui.MetricTile
import com.quantforge.ultimate.core.ui.NumberField
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SectionTitle
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.feature.adaptive.AdaptiveScreen
import com.quantforge.ultimate.feature.strategies.StrategyListTab
import com.quantforge.ultimate.navigation.LocalNav
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

val SYMBOLS = listOf("XAUUSD", "EURUSD", "GBPUSD", "AUDUSD", "USDJPY", "USDCHF", "USDCAD", "BTCUSDT", "ETHUSDT", "SOLUSDT")
val TIMEFRAMES = listOf("1m", "5m", "15m", "30m", "1h", "4h", "1d")

@Composable
fun ResearchHub() {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    Column(Modifier.fillMaxSize()) {
        TabRow(selectedTabIndex = tab) {
            listOf("Strateji Merkezi", "AI Araştırma Lab", "Adaptif AI").forEachIndexed { i, t ->
                Tab(selected = tab == i, onClick = { tab = i }, text = { Text(t, maxLines = 1) }, modifier = Modifier.testTag("research_tab_$i"))
            }
        }
        when (tab) {
            0 -> StrategyListTab()
            1 -> ResearchLabTab()
            else -> AdaptiveScreen()
        }
    }
}

@Composable
fun ResearchLabTab() {
    val vm = rememberScreenVm("research_lab") { r ->
        val stats = r.researchStats()
        val runs = r.researchRuns()
        com.quantforge.ultimate.data.Fetched(JsonObject(stats.data + mapOf("runs" to (runs.data["runs"] ?: kotlinx.serialization.json.JsonArray(emptyList())))),
            stats.updatedAt, stats.fromCache || runs.fromCache, stats.error ?: runs.error)
    }
    RefreshOn(vm, "job", "job_progress", "research")
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    var symbol by rememberSaveable { mutableStateOf("XAUUSD") }
    var tf by rememberSaveable { mutableStateOf("1h") }
    var evals by rememberSaveable { mutableStateOf("240") }
    var seconds by rememberSaveable { mutableStateOf("300") }
    var goal by rememberSaveable { mutableStateOf("") }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        item {
            QfCard(title = "Yeni strateji keşfi", subtitle = "Hipotez → genetik arama → OOS / walk-forward / Monte Carlo → puanlama") {
                Dropdown("Sembol", SYMBOLS.map { it to it }, symbol, { symbol = it })
                Dropdown("Zaman dilimi", TIMEFRAMES.map { it to it }, tf, { tf = it })
                ActionRow {
                    NumberField("Maks. değerlendirme", evals, { evals = it }, Modifier.weight(1f))
                    NumberField("Süre limiti", seconds, { seconds = it }, Modifier.weight(1f), "sn")
                }
                Button(onClick = {
                    vm.act("Araştırma kuyruğa alındı", { r ->
                        r.discover(symbol, tf, mapOf("max_evaluations" to (evals.toIntOrNull() ?: 240), "max_seconds" to (seconds.toIntOrNull() ?: 300)))
                    })
                }, modifier = Modifier.fillMaxWidth().testTag("start_discovery")) { Text("Keşfi başlat") }
            }
        }
        item {
            QfCard(title = "Research Autopilot", subtitle = "Hedefi doğal dilde yazın; kural tabanlı ayrıştırıcı (LLM gerekmez)") {
                OutlinedTextField(goal, { goal = it }, label = { Text("Örn: XAUUSD 15 dakikalık grafikte yüksek volatilitede düşük drawdown") },
                    modifier = Modifier.fillMaxWidth(), minLines = 2)
                ActionRow {
                    SmallButton("Ayrıştır", { vm.act(null, { r -> r.parseGoal(goal) }, { res ->
                        val o = res as? JsonObject
                        vm.say("Anlaşılan: ${o.arr("understood").joinToString { (it as? JsonPrimitive)?.content ?: "" }}" +
                            (o.arr("not_understood").takeIf { it.isNotEmpty() }?.let { " · Anlaşılmayan: " + it.joinToString { e -> (e as? JsonPrimitive)?.content ?: "" } } ?: ""))
                    }) }, enabled = goal.length >= 5)
                    SmallButton("Çalıştır", { vm.act("Autopilot görevi kuyruğa alındı", { r ->
                        r.autopilot(goal, mapOf("max_evaluations" to (evals.toIntOrNull() ?: 240), "max_seconds" to (seconds.toIntOrNull() ?: 300)))
                    }) }, enabled = goal.length >= 5)
                }
            }
        }
        item {
            QfCard(title = "Başarı oranları") {
                MetricRow {
                    MetricTile("Doğrulama oranı", Fmt.pctFraction(d.dbl("validation_rate"), 1), Modifier.weight(1f))
                    MetricTile("Hipotez", "${d.int("hypotheses_significant") ?: 0}/${d.int("hypotheses_total") ?: 0}", Modifier.weight(1f), hint = "anlamlı/toplam")
                }
                MetricRow {
                    MetricTile("Değerlendirme", "${d.int("total_evaluations") ?: 0}", Modifier.weight(1f))
                    MetricTile("İşlem süresi", Fmt.minutes((d.dbl("total_compute_seconds") ?: 0.0) / 60), Modifier.weight(1f))
                }
                d.obj("strategies_by_status")?.entries?.forEach { (k, v) -> KeyValue(Fmt.status(k), (v as? JsonPrimitive)?.content ?: "0", statusColor(k)) }
            }
        }
        val queue = d.arr("queue").objects()
        if (queue.isNotEmpty()) item {
            QfCard(title = "Araştırma kuyruğu") {
                queue.forEach { j ->
                    KeyValue("${j.str("job_type")} · ${Fmt.status(j.str("status"))}", j.str("message") ?: "")
                    LinearProgressIndicator(progress = { (j.dbl("progress") ?: 0.0).toFloat() }, modifier = Modifier.fillMaxWidth())
                }
            }
        }
        item { SectionTitle("Araştırma geçmişi") }
        val runs = d.arr("runs").objects()
        if (runs.isEmpty()) item { Text("Henüz araştırma çalıştırılmadı.", color = Qf.colors.muted) }
        runs.forEach { r ->
            item(key = r.str("id")) {
                QfCard(title = "${r.str("symbol")} ${r.str("timeframe")} · ${r.str("kind")}", subtitle = "${r.str("id")} · ${Fmt.dateTime(r.dbl("created_at"))}",
                    action = { StatusPill(Fmt.status(r.str("status")), statusColor(r.str("status"))) },
                    onClick = { nav.navigate("research_run/${r.str("id")}") }) {
                    val c = r.obj("counts")
                    if (c != null) KeyValue("Doğrulanan / Reddedilen / Yetersiz", "${c.int("validated")} / ${c.int("rejected")} / ${c.int("inconclusive")}")
                    val src = r.obj("data_source")
                    if (src != null) KeyValue("Veri", "${src.str("provider")} · ${src.int("bars")} mum" + if (src.bool("is_demo") == true) " · DEMO" else "")
                    KeyValue("Değerlendirme / süre", "${r.int("evaluations") ?: 0} · ${Fmt.num(r.dbl("duration_s"), 1)} sn")
                    r.str("error")?.let { Text(it, color = Qf.colors.negative, style = MaterialTheme.typography.bodySmall) }
                }
            }
        }
    }
}

@Composable
fun ResearchRunScreen(id: String) {
    val vm = rememberScreenVm("run_$id") { it.researchRun(id) }
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val run = d.obj("run"); val summary = run.obj("summary")
        item {
            QfCard(title = "${run.str("symbol")} ${run.str("timeframe")}", subtitle = run.str("goal") ?: run.str("kind")) {
                val src = run.obj("data_source")
                KeyValue("Veri kaynağı", "${src.str("provider")} · ${src.int("bars")} mum · kalite ${Fmt.num(src.dbl("quality_score"), 0)}")
                KeyValue("Aralık", "${Fmt.date(src.dbl("first_ts"))} – ${Fmt.date(src.dbl("last_ts"))}")
                KeyValue("Yöntem", "BH-düzeltmeli hipotez testleri, genetik arama, 60/20/20 kronolojik bölme")
                KeyValue("Değerlendirme", "${run.int("evaluations")} · ${Fmt.num(run.dbl("duration_s"), 1)} sn")
                KeyValue("Bilinen başarısızlığa benzediği için atlanan", "${summary.int("skipped_known_failures") ?: 0}")
                summary.str("honesty_note")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted) }
            }
        }
        item {
            QfCard(title = "Bulunan stratejiler") {
                val ss = d.arr("strategies").objects()
                if (ss.isEmpty()) Text("Bu çalışma strateji üretmedi.", color = Qf.colors.muted)
                ss.forEach { s ->
                    KeyValue(s.str("name") ?: "", "${Fmt.status(s.str("status"))} · ${Fmt.num(s.dbl("score"), 0)}", statusColor(s.str("status")))
                    SmallButton("Detay", { nav.navigate("strategy/${s.str("id")}") })
                }
            }
        }
        item {
            QfCard(title = "Hipotezler", subtitle = "Anlamlılık Benjamini-Hochberg ile düzeltildi") {
                d.arr("hypotheses").objects().sortedBy { it.dbl("p_value") ?: 1.0 }.forEach { h ->
                    KeyValue(h.str("kind") ?: "", "p=${Fmt.num(h.dbl("p_value"), 4)}", if (h.bool("significant") == true) Qf.colors.positive else Qf.colors.muted)
                    Text(h.str("statement") ?: "", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                }
            }
        }
        item {
            QfCard(title = "Özellik keşfi (eğitim verisi)") {
                summary.arr("feature_discovery").objects().forEach { f ->
                    KeyValue("${f.str("feature")} → ${f.str("target")}", "ρ=${Fmt.num(f.dbl("spearman"), 3)} p=${Fmt.num(f.dbl("p_value"), 4)}",
                        if (f.bool("significant") == true) Qf.colors.positive else Qf.colors.muted)
                }
            }
        }
        item {
            QfCard(title = "Genetik arama") {
                val ga = summary.obj("ga")
                KeyValue("Durma nedeni", ga.str("stop_reason") ?: "—")
                KeyValue("Benzersiz DNA", "${ga.int("unique_dna_evaluated") ?: 0}")
                ga.arr("history").objects().forEach { g ->
                    KeyValue("Nesil ${g.int("generation")}", "en iyi ${Fmt.num(g.dbl("best_raw_fitness"))} · ${g.int("unique_dna")} DNA")
                }
            }
        }
    }
}
