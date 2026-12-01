package com.quantforge.ultimate.feature.history

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ChipSelector
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm

@Composable
fun HistoryScreen() {
    var filter by rememberSaveable { mutableStateOf("all") }
    val (cat, sev) = when (filter) {
        "trades" -> "paper" to null
        "backtests" -> "job" to null
        "research" -> "research,strategy,adaptive" to null
        "errors" -> null to "warning,critical"
        "system" -> "system,security,risk" to null
        else -> null to null
    }
    val vm = rememberScreenVm("history_$filter") { it.events(cat, sev) }
    RefreshOn(vm)
    val state by vm.state.collectAsState()
    StateScreen(state, onRefresh = { vm.refresh() }, isEmpty = { it.arr("events").isEmpty() }, emptyMessage = "Bu filtrede olay yok.") { d ->
        item {
            ChipSelector(listOf("all" to "Tümü", "trades" to "İşlemler", "backtests" to "Backtest/görev", "research" to "Araştırma",
                "system" to "Sistem", "errors" to "Hatalar/uyarılar"), filter, { filter = it })
        }
        d.arr("events").objects().forEach { e ->
            item {
                QfCard {
                    KeyValue("${Fmt.dateTime(e.dbl("ts"))} · ${e.str("category")}", "")
                    androidx.compose.foundation.layout.Row {
                        Text(e.str("title") ?: "", style = MaterialTheme.typography.titleSmall, modifier = androidx.compose.ui.Modifier.weight(1f))
                        StatusPill(e.str("severity") ?: "", statusColor(if (e.str("severity") == "critical") "failed" else e.str("severity")))
                    }
                    e.str("message")?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted) }
                }
            }
        }
    }
}
