package com.quantforge.ultimate.feature.dashboard

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.DemoBadge
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.MetricRow
import com.quantforge.ultimate.core.ui.MetricTile
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.UsageBar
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
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm

/** Answers on one screen: running? data fresh? what is the AI doing? strategies? today? risk? jobs? positions? */
@Composable
fun DashboardScreen() {
    val vm = rememberScreenVm("dashboard") { it.dashboard() }
    RefreshOn(vm)
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val sys = d.obj("system"); val data = d.obj("data"); val ai = d.obj("ai"); val paper = d.obj("paper")
        val risk = d.obj("risk"); val jobs = d.obj("jobs")
        item {
            QfCard(title = "1 · Sistem", subtitle = "Backend ${sys.str("api_version")} · ${sys.str("trading_mode")}",
                modifier = Modifier.testTag("card_system"),
                action = { StatusPill(if (sys.str("status") == "running") "ÇALIŞIYOR" else "SORUN", statusColor(if (sys.str("status") == "running") "ok" else "failed")) }) {
                val res = sys.obj("resources")
                MetricRow {
                    MetricTile("Çalışma", Fmt.minutes((sys.dbl("uptime_s") ?: 0.0) / 60), Modifier.weight(1f))
                    MetricTile("CPU/çekirdek", Fmt.num(res.dbl("load_per_core")), Modifier.weight(1f))
                    MetricTile("Boş bellek", "${res.dbl("mem_available_mb")?.toInt() ?: "—"} MB", Modifier.weight(1f))
                }
                if (sys.bool("demo_mode") == true) Row { DemoBadge(); Text("  Demo modu açık: sentetik veriler gösteriliyor.", style = MaterialTheme.typography.bodySmall) }
            }
        }
        item {
            val items = data.arr("items").objects()
            QfCard(title = "2 · Veri güncelliği", subtitle = "${data.int("markets_with_data")}/${data.int("markets_total")} piyasada veri var",
                onClick = { nav.navigate("markets") }) {
                if (items.isEmpty()) Text("Hiç piyasa verisi yok. Piyasalar ekranından senkronizasyon başlatın.", color = Qf.colors.warning)
                items.take(6).forEach { m ->
                    KeyValue("${m.str("symbol")} · ${Fmt.price(m.dbl("price"))}",
                        "${Fmt.status(m.str("data_status"))} · ${Fmt.minutes(m.dbl("age_minutes"))} önce",
                        statusColor(if (m.bool("is_demo") == true) "demo" else m.str("data_status")))
                }
            }
        }
        item {
            val dec = ai.obj("last_decision")
            QfCard(title = "3 · AI ne yapıyor?", onClick = { nav.navigate("research") }) {
                if (dec == null) Text("Henüz adaptif karar yok.", color = Qf.colors.muted)
                else {
                    KeyValue("Piyasa rejimi (${dec.str("symbol")})", Fmt.regime(dec.str("regime")))
                    KeyValue("Rejim güveni", Fmt.pctFraction(dec.dbl("regime_confidence"), 0))
                    KeyValue("AI güven skoru", Fmt.pctFraction(dec.dbl("confidence"), 0))
                    Text(dec.obj("explanation").str("summary") ?: "", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                }
                ai.arr("research").objects().take(3).forEach { r ->
                    val c = r.obj("counts")
                    KeyValue("Araştırma ${r.str("symbol")} ${r.str("timeframe")}",
                        "${Fmt.status(r.str("status"))}" + (c?.let { " · ✔${it.int("validated")} ✖${it.int("rejected")} ?${it.int("inconclusive")}" } ?: ""),
                        statusColor(r.str("status")))
                }
            }
        }
        item {
            val strategies = d.arr("strategies").objects()
            QfCard(title = "4 · Aktif / doğrulanmış stratejiler", subtitle = "${strategies.size} strateji") {
                if (strategies.isEmpty()) Text("Doğrulanmış strateji yok. Sistem başarısız stratejileri başarılı göstermez.", color = Qf.colors.muted)
                strategies.take(5).forEach { s ->
                    KeyValue(s.str("name") ?: "", "${Fmt.status(s.str("status"))} · skor ${Fmt.num(s.dbl("score"), 0)}", statusColor(s.str("status")))
                }
            }
        }
        item {
            QfCard(title = "5 · Paper performans", subtitle = "${paper.int("accounts")} sanal hesap", onClick = { nav.navigate("paper") }) {
                MetricRow {
                    MetricTile("Equity", Fmt.money(paper.dbl("equity")), Modifier.weight(1f))
                    MetricTile("Bakiye", Fmt.money(paper.dbl("balance")), Modifier.weight(1f))
                }
                MetricRow {
                    listOf("Gün" to "day", "Hafta" to "week", "Ay" to "month").forEach { (l, k) ->
                        val p = paper.obj(k)
                        MetricTile(l, Fmt.signedPct(p.dbl("pct")), Modifier.weight(1f), pnlColor(p.dbl("pnl")), Fmt.signedMoney(p.dbl("pnl")))
                    }
                }
                KeyValue("Maks. drawdown", Fmt.pctFraction(paper.dbl("max_drawdown_pct")))
            }
        }
        item {
            QfCard(title = "6 · Risk seviyesi", onClick = { nav.navigate("risk") },
                action = { StatusPill((risk.str("level") ?: "").uppercase(), statusColor(risk.str("level"))) }) {
                if (risk.bool("emergency_stop") == true) Text("ACİL DURDURMA AKTİF – yeni emir kabul edilmiyor.", color = Qf.colors.negative)
                risk.arr("accounts").objects().forEach { a ->
                    UsageBar("${a.str("account")} · günlük kayıp", a.dbl("daily_loss_use") ?: 0.0, Fmt.pctFraction(a.dbl("daily_loss_use"), 0))
                    UsageBar("${a.str("account")} · drawdown", a.dbl("drawdown_use") ?: 0.0, Fmt.pctFraction(a.dbl("drawdown_use"), 0))
                }
                if (risk.arr("accounts").isEmpty()) Text("Paper hesap yok.", color = Qf.colors.muted)
            }
        }
        item {
            QfCard(title = "7 · Backtest görevleri", onClick = { nav.navigate("backtest") }) {
                val running = jobs.arr("running").objects()
                MetricRow {
                    MetricTile("Çalışan", "${running.size}", Modifier.weight(1f))
                    MetricTile("Sırada", "${jobs.int("queued") ?: 0}", Modifier.weight(1f))
                    MetricTile("Başarısız (24s)", "${jobs.int("failed_24h") ?: 0}", Modifier.weight(1f),
                        if ((jobs.int("failed_24h") ?: 0) > 0) Qf.colors.negative else null)
                }
                running.forEach { j -> KeyValue(j.str("job_type") ?: "", "${Fmt.pctFraction(j.dbl("progress"), 0)} · ${j.str("message") ?: ""}") }
                jobs.obj("next_task")?.let { KeyValue("Sonraki görev: ${it.str("title")}", Fmt.dateTime(it.dbl("at"))) }
                sys.obj("worker").str("waiting_reason")?.let { Text("Bekliyor: $it", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall) }
            }
        }
        item {
            val pos = d.arr("positions").objects()
            QfCard(title = "8 · Açık paper pozisyonlar", subtitle = "${pos.size} pozisyon", onClick = { nav.navigate("paper") }) {
                if (pos.isEmpty()) Text("Açık pozisyon yok.", color = Qf.colors.muted)
                pos.take(8).forEach { p ->
                    KeyValue("${p.str("symbol")} ${p.str("side")} ${p.dbl("quantity")}", Fmt.signedMoney(p.dbl("unrealized_pnl")), pnlColor(p.dbl("unrealized_pnl")))
                }
            }
        }
        item {
            val trades = d.arr("recent_trades").objects()
            QfCard(title = "Son işlemler") {
                if (trades.isEmpty()) Text("Kapanmış işlem yok.", color = Qf.colors.muted)
                trades.forEach { t ->
                    KeyValue("${Fmt.dateTime(t.dbl("closed_at"))} ${t.str("symbol")} ${t.str("exit_reason")}",
                        Fmt.signedMoney(t.dbl("realized_pnl")), pnlColor(t.dbl("realized_pnl")))
                }
                Column { SmallButton("Analitiği aç", { nav.navigate("analytics") }) }
            }
        }
    }
}
