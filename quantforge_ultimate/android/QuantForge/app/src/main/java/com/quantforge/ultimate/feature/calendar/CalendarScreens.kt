package com.quantforge.ultimate.feature.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.ChipSelector
import com.quantforge.ultimate.core.ui.Dropdown
import com.quantforge.ultimate.core.ui.KeyValue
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
import com.quantforge.ultimate.data.Fetched
import com.quantforge.ultimate.data.jsonOf
import com.quantforge.ultimate.feature.research.SYMBOLS
import com.quantforge.ultimate.feature.research.TIMEFRAMES
import com.quantforge.ultimate.navigation.LocalNav
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.time.DayOfWeek
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.time.temporal.TemporalAdjusters
import java.util.Locale

private val TR = Locale.forLanguageTag("tr")
private fun LocalDate.epoch(zone: ZoneId) = atStartOfDay(zone).toEpochSecond().toDouble()
private fun dayOf(ts: Double, zone: ZoneId): LocalDate = Instant.ofEpochMilli((ts * 1000).toLong()).atZone(zone).toLocalDate()

@Composable
fun CalendarTab() {
    val zone = ZoneId.systemDefault()
    var mode by rememberSaveable { mutableStateOf("month") }
    var anchor by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
    var selectedDay by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
    val a = LocalDate.parse(anchor)
    val (start, end) = when (mode) {
        "month" -> a.withDayOfMonth(1).with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)) to
            a.withDayOfMonth(a.lengthOfMonth()).with(TemporalAdjusters.nextOrSame(DayOfWeek.SUNDAY)).plusDays(1)
        "week" -> a.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)) to a.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY)).plusDays(7)
        else -> a to a.plusDays(1)
    }
    val vm = rememberScreenVm("calendar_${mode}_$start") { r ->
        val occ = r.occurrences(start.epoch(zone), end.epoch(zone))
        val q = r.queue()
        Fetched(JsonObject(occ.data + mapOf("queue" to (q.data["queue"] ?: JsonArray(emptyList())),
            "resources" to (q.data["resources"] ?: JsonObject(emptyMap())), "worker" to (q.data["worker"] ?: JsonObject(emptyMap())))),
            occ.updatedAt, occ.fromCache, occ.error)
    }
    RefreshOn(vm, "job", "job_progress")
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    var jobDialog by remember { mutableStateOf<JsonObject?>(null) }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val items = d.arr("items").objects()
        val byDay = items.groupBy { dayOf(it.dbl("ts") ?: 0.0, zone) }
        val now = d.dbl("now") ?: (System.currentTimeMillis() / 1000.0)
        item {
            ChipSelector(listOf("month" to "Ay", "week" to "Hafta", "day" to "Gün"), mode, { mode = it })
        }
        item {
            ActionRow {
                SmallButton("‹", { anchor = when (mode) { "month" -> a.minusMonths(1); "week" -> a.minusWeeks(1); else -> a.minusDays(1) }.toString() })
                Text(when (mode) {
                    "month" -> "${a.month.getDisplayName(TextStyle.FULL, TR)} ${a.year}"
                    "week" -> "${start.format(DateTimeFormatter.ofPattern("dd.MM"))} – ${end.minusDays(1).format(DateTimeFormatter.ofPattern("dd.MM.yyyy"))}"
                    else -> a.format(DateTimeFormatter.ofPattern("dd MMMM yyyy, EEEE", TR))
                }, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f), textAlign = TextAlign.Center)
                SmallButton("›", { anchor = when (mode) { "month" -> a.plusMonths(1); "week" -> a.plusWeeks(1); else -> a.plusDays(1) }.toString() })
            }
        }
        item {
            ActionRow {
                Button(onClick = { nav.navigate("task_edit/new") }, modifier = Modifier.testTag("new_task")) { Text("Yeni görev") }
                SmallButton("Bugün", { anchor = LocalDate.now().toString(); selectedDay = anchor })
            }
        }
        if (mode == "month") item {
            MonthGrid(start, end, a.monthValue, byDay, LocalDate.parse(selectedDay)) { selectedDay = it.toString() }
        }
        val listDays = when (mode) {
            "month" -> listOf(LocalDate.parse(selectedDay))
            "week" -> (0 until 7).map { start.plusDays(it.toLong()) }
            else -> listOf(a)
        }
        listDays.forEach { day ->
            item { SectionTitle(day.format(DateTimeFormatter.ofPattern("dd MMMM EEEE", TR))) }
            val dayItems = byDay[day].orEmpty()
            if (dayItems.isEmpty()) item { Text("Görev yok", color = Qf.colors.muted, style = MaterialTheme.typography.bodySmall) }
            val (past, future) = dayItems.partition { (it.dbl("ts") ?: 0.0) <= now || it.str("kind") == "run" }
            if (past.isNotEmpty()) item { Text("Geçmiş / yürütülen", style = MaterialTheme.typography.labelMedium, color = Qf.colors.muted) }
            past.forEach { o -> item { OccurrenceRow(o) { if (o.str("job_id") != null) jobDialog = o else o.str("task_id")?.let { nav.navigate("task_edit/$it") } } } }
            if (future.isNotEmpty()) item { Text("Gelecek", style = MaterialTheme.typography.labelMedium, color = Qf.colors.muted) }
            future.forEach { o -> item { OccurrenceRow(o) { o.str("task_id")?.let { nav.navigate("task_edit/$it") } } } }
        }
        item {
            val res = d.obj("resources"); val worker = d.obj("worker")
            QfCard(title = "Kuyruk ve cihaz kaynakları", subtitle = "Ağır görevler sırayla, tek tek çalışır") {
                KeyValue("CPU yükü / çekirdek", Fmt.num(res.dbl("load_per_core")))
                KeyValue("Kullanılabilir bellek", "${res.dbl("mem_available_mb")?.toInt() ?: "—"} MB")
                worker.str("waiting_reason")?.let { KeyValue("Bekleme nedeni", it, Qf.colors.warning) }
                val q = d.arr("queue").objects()
                if (q.isEmpty()) Text("Kuyruk boş", color = Qf.colors.muted)
                q.forEach { j ->
                    KeyValue("${j.str("job_type")} · öncelik ${j.int("priority")}", Fmt.status(j.str("status")), statusColor(j.str("status")))
                    if (j.str("status") == "running") LinearProgressIndicator(progress = { (j.dbl("progress") ?: 0.0).toFloat() }, modifier = Modifier.fillMaxWidth())
                    j.str("message")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted) }
                    SmallButton("İptal", { vm.act("İptal istendi", { r -> r.cancelJob(j.str("id") ?: "") }) })
                }
            }
        }
    }
    jobDialog?.let { o ->
        AlertDialog(onDismissRequest = { jobDialog = null }, title = { Text(o.str("title") ?: "Görev") },
            text = {
                Column {
                    KeyValue("Durum", Fmt.status(o.str("status")), statusColor(o.str("status")))
                    KeyValue("Planlanan", Fmt.dateTime(o.dbl("ts")))
                    KeyValue("Başlangıç / bitiş", "${Fmt.time(o.dbl("started_at"))} / ${Fmt.time(o.dbl("finished_at"))}")
                    o.str("message")?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                }
            },
            confirmButton = { TextButton(onClick = { jobDialog = null }) { Text("Kapat") } },
            dismissButton = if (o.str("status") in setOf("queued", "running")) {
                { TextButton(onClick = { vm.act("İptal istendi", { r -> r.cancelJob(o.str("job_id") ?: "") }); jobDialog = null }) { Text("İptal et") } }
            } else null)
    }
}

@Composable
private fun OccurrenceRow(o: JsonObject, onClick: () -> Unit) {
    QfCard(onClick = onClick) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("${Fmt.time(o.dbl("ts"))} · ${o.str("title")}", style = MaterialTheme.typography.titleSmall)
                Text(o.str("task_type") ?: "", style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
            }
            StatusPill(Fmt.status(o.str("status")), statusColor(o.str("status")))
        }
        if (o.str("status") == "running") LinearProgressIndicator(progress = { (o.dbl("progress") ?: 0.0).toFloat() }, modifier = Modifier.fillMaxWidth())
        if (o.str("status") in setOf("failed", "missed")) o.str("message")?.let { Text(it, color = Qf.colors.negative, style = MaterialTheme.typography.bodySmall) }
    }
}

@Composable
private fun MonthGrid(start: LocalDate, end: LocalDate, month: Int, byDay: Map<LocalDate, List<JsonObject>>, selected: LocalDate, onSelect: (LocalDate) -> Unit) {
    val days = generateSequence(start) { it.plusDays(1) }.takeWhile { it < end }.toList()
    Column(Modifier.testTag("month_grid"), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row { listOf("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz").forEach {
            Text(it, Modifier.weight(1f), textAlign = TextAlign.Center, style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted) } }
        days.chunked(7).forEach { week ->
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                week.forEach { day ->
                    val items = byDay[day].orEmpty()
                    val failed = items.any { it.str("status") in setOf("failed", "missed") }
                    val isSel = day == selected
                    Box(Modifier.weight(1f).aspectRatio(1f).clip(RoundedCornerShape(8.dp))
                        .background(if (isSel) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainer)
                        .border(1.dp, if (day == LocalDate.now()) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant, RoundedCornerShape(8.dp))
                        .clickable { onSelect(day) }.padding(4.dp)) {
                        Text("${day.dayOfMonth}", style = MaterialTheme.typography.labelMedium,
                            color = if (day.monthValue == month) MaterialTheme.colorScheme.onSurface else Qf.colors.muted)
                        if (items.isNotEmpty()) Text("${items.size}", Modifier.align(Alignment.BottomEnd), style = MaterialTheme.typography.labelSmall,
                            color = if (failed) Qf.colors.negative else Qf.colors.positive)
                    }
                }
            }
        }
    }
}

@Composable
fun TaskEditorScreen(taskId: String?) {
    val zone = ZoneId.systemDefault()
    val vm = rememberScreenVm("task_editor_$taskId") { r ->
        val t = r.tasks(); val types = r.taskTypes(); val st = r.strategies(null)
        Fetched(JsonObject(mapOf("tasks" to (t.data["tasks"] ?: JsonArray(emptyList())), "types" to (types.data["items"] ?: JsonArray(emptyList())),
            "strategies" to (st.data["strategies"] ?: JsonArray(emptyList())))), t.updatedAt, t.fromCache, t.error)
    }
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    var title by rememberSaveable { mutableStateOf("") }
    var type by rememberSaveable { mutableStateOf("daily_backtest") }
    var date by rememberSaveable { mutableStateOf(LocalDate.now().plusDays(1).toString()) }
    var time by rememberSaveable { mutableStateOf("09:13") }
    var endDate by rememberSaveable { mutableStateOf("") }
    var recurrence by rememberSaveable { mutableStateOf("daily") }
    var interval by rememberSaveable { mutableStateOf("1") }
    var priority by rememberSaveable { mutableStateOf("5") }
    var tf by rememberSaveable { mutableStateOf("1h") }
    var days by rememberSaveable { mutableStateOf("180") }
    var notify by rememberSaveable { mutableStateOf(true) }
    var enabled by rememberSaveable { mutableStateOf(true) }
    val symbols = remember { mutableStateListOf("XAUUSD") }
    val strategyIds = remember { mutableStateListOf<String>() }
    var loaded by remember { mutableStateOf(false) }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val existing = d.arr("tasks").objects().firstOrNull { it.str("id") == taskId }
        if (existing != null && !loaded) item {
            LaunchedEffect(existing) {
                title = existing.str("title") ?: ""; type = existing.str("task_type") ?: type
                val dt = LocalDateTime.ofInstant(Instant.ofEpochMilli(((existing.dbl("start_at") ?: 0.0) * 1000).toLong()), zone)
                date = dt.toLocalDate().toString(); time = dt.toLocalTime().format(DateTimeFormatter.ofPattern("HH:mm"))
                existing.dbl("end_at")?.let { endDate = dayOf(it, zone).toString() }
                recurrence = existing.str("recurrence") ?: "none"; interval = "${existing.int("interval") ?: 1}"
                priority = "${existing.int("priority") ?: 5}"; tf = existing.str("timeframe") ?: "1h"
                days = "${existing.int("data_range_days") ?: 180}"; notify = existing.bool("notify") ?: true
                enabled = existing.bool("enabled") ?: true
                symbols.clear(); existing.arr("symbols").forEach { (it as? JsonPrimitive)?.content?.let(symbols::add) }
                strategyIds.clear(); existing.arr("strategy_ids").forEach { (it as? JsonPrimitive)?.content?.let(strategyIds::add) }
                loaded = true
            }
        }
        item {
            QfCard(title = if (taskId == null) "Yeni takvim görevi" else "Görevi düzenle") {
                OutlinedTextField(title, { title = it }, label = { Text("Başlık") }, modifier = Modifier.fillMaxWidth().testTag("task_title"))
                Dropdown("Görev tipi", d.arr("types").objects().map { (it.str("type") ?: "") to (it.str("title") ?: "") }, type, { type = it })
                ActionRow {
                    OutlinedTextField(date, { date = it }, label = { Text("Tarih (YYYY-AA-GG)") }, modifier = Modifier.weight(1f), singleLine = true)
                    OutlinedTextField(time, { time = it }, label = { Text("Saat") }, modifier = Modifier.weight(0.6f), singleLine = true)
                }
                Dropdown("Tekrar", listOf("none" to "Tek sefer", "daily" to "Günlük", "weekly" to "Haftalık", "monthly" to "Aylık"), recurrence, { recurrence = it })
                ActionRow {
                    NumberField("Aralık", interval, { interval = it }, Modifier.weight(1f))
                    NumberField("Öncelik (1=yüksek)", priority, { priority = it }, Modifier.weight(1f))
                }
                OutlinedTextField(endDate, { endDate = it }, label = { Text("Bitiş tarihi (opsiyonel)") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                Dropdown("Zaman dilimi", TIMEFRAMES.map { it to it }, tf, { tf = it })
                NumberField("Veri aralığı", days, { days = it }, Modifier.fillMaxWidth(), "gün")
                SectionTitle("Semboller")
                SYMBOLS.chunked(5).forEach { row ->
                    ActionRow { row.forEach { s ->
                        androidx.compose.material3.FilterChip(selected = s in symbols, onClick = { if (s in symbols) symbols.remove(s) else symbols.add(s) },
                            label = { Text(s, style = MaterialTheme.typography.labelSmall) })
                    } }
                }
                SectionTitle("Stratejiler (boş = uygun tümü)")
                d.arr("strategies").objects().take(15).forEach { s ->
                    val id = s.str("id") ?: return@forEach
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        androidx.compose.material3.Checkbox(id in strategyIds, { if (it) strategyIds.add(id) else strategyIds.remove(id) })
                        Text(s.str("name") ?: id, style = MaterialTheme.typography.bodySmall)
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) { Text("Bildirim", Modifier.weight(1f)); Switch(notify, { notify = it }) }
                Row(verticalAlignment = Alignment.CenterVertically) { Text("Etkin", Modifier.weight(1f)); Switch(enabled, { enabled = it }) }
                Button(modifier = Modifier.fillMaxWidth().testTag("save_task"), onClick = {
                    val startTs = runCatching { LocalDateTime.parse("${date}T$time").atZone(zone).toEpochSecond() }.getOrNull()
                    if (startTs == null || title.isBlank()) { vm.say("Başlık ve geçerli tarih/saat gerekli"); return@Button }
                    val endTs = endDate.takeIf { it.isNotBlank() }?.let { runCatching { LocalDate.parse(it).plusDays(1).epoch(zone) }.getOrNull() }
                    val body = jsonOf("title" to title, "task_type" to type, "symbols" to symbols.toList(), "timeframe" to tf,
                        "strategy_ids" to strategyIds.toList(), "start_at" to startTs, "end_at" to endTs, "recurrence" to recurrence,
                        "interval" to (interval.toIntOrNull() ?: 1), "priority" to (priority.toIntOrNull() ?: 5), "notify" to notify,
                        "enabled" to enabled, "data_range_days" to (days.toIntOrNull() ?: 180))
                    vm.act("Görev kaydedildi", { r -> if (taskId == null) r.createTask(body) else r.updateTask(taskId, body) }, { nav.popBackStack() })
                }) { Text("Kaydet") }
                if (taskId != null) ActionRow {
                    SmallButton("Şimdi çalıştır", { vm.act("Kuyruğa alındı", { r -> r.runTaskNow(taskId) }) })
                    SmallButton("Sil", { vm.act("Görev silindi", { r -> r.deleteTask(taskId) }, { nav.popBackStack() }) })
                }
            }
        }
    }
}
