package com.quantforge.ultimate.core.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CloudOff
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.Inbox
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuAnchorType
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.quantforge.ultimate.core.theme.NumberStyle
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.domain.UiState
import kotlinx.serialization.json.JsonObject

@Composable
fun QfCard(
    modifier: Modifier = Modifier,
    title: String? = null,
    subtitle: String? = null,
    action: (@Composable () -> Unit)? = null,
    onClick: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    Card(
        modifier = modifier.fillMaxWidth().let { if (onClick != null) it.clickable(onClick = onClick) else it },
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (title != null || action != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        title?.let { Text(it, style = MaterialTheme.typography.titleMedium) }
                        subtitle?.let {
                            Text(it, style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                        }
                    }
                    action?.invoke()
                }
            }
            content()
        }
    }
}

@Composable
fun MetricTile(label: String, value: String, modifier: Modifier = Modifier, color: Color? = null, hint: String? = null) {
    Surface(modifier = modifier, shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceContainerHigh) {
        Column(Modifier.padding(12.dp)) {
            Text(label.uppercase(), style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted, maxLines = 1)
            Spacer(Modifier.height(4.dp))
            Text(value, style = NumberStyle, color = color ?: MaterialTheme.colorScheme.onSurface, maxLines = 1,
                overflow = TextOverflow.Ellipsis)
            hint?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted, maxLines = 1) }
        }
    }
}

@Composable
fun MetricRow(content: @Composable RowScope.() -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp), content = content)
}

@Composable
fun StatusPill(text: String, color: Color, modifier: Modifier = Modifier) {
    Box(modifier.clip(RoundedCornerShape(50)).background(color.copy(alpha = 0.16f)).padding(horizontal = 10.dp, vertical = 3.dp)) {
        Text(text, color = color, style = MaterialTheme.typography.labelMedium, maxLines = 1)
    }
}

@Composable
fun statusColor(status: String?): Color = when (status) {
    "validated", "completed", "filled", "ok", "paper", "normal", "connected" -> Qf.colors.positive
    "rejected", "failed", "halted", "critical", "stale", "high" -> Qf.colors.negative
    "inconclusive", "review", "queued", "pending", "warning", "elevated", "missed" -> Qf.colors.warning
    "running", "scheduled", "open" -> Qf.colors.info
    "demo" -> Qf.colors.gold
    else -> Qf.colors.muted
}

@Composable
fun pnlColor(v: Double?): Color = when {
    v == null -> Qf.colors.muted
    v > 0 -> Qf.colors.positive
    v < 0 -> Qf.colors.negative
    else -> MaterialTheme.colorScheme.onSurface
}

@Composable
fun DemoBadge() = StatusPill("DEMO", Qf.colors.gold)

@Composable
fun KeyValue(label: String, value: String, valueColor: Color? = null) {
    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = Qf.colors.muted, modifier = Modifier.weight(1f))
        Text(value, style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium),
            color = valueColor ?: MaterialTheme.colorScheme.onSurface)
    }
}

@Composable
fun UsageBar(label: String, fraction: Double, detail: String) {
    val color = when {
        fraction >= 1.0 -> Qf.colors.negative
        fraction >= 0.8 -> Qf.colors.warning
        else -> Qf.colors.positive
    }
    Column {
        Row { Text(label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f)); Text(detail, style = MaterialTheme.typography.bodySmall, color = color) }
        Spacer(Modifier.height(4.dp))
        LinearProgressIndicator(progress = { fraction.toFloat().coerceIn(0f, 1f) }, color = color,
            trackColor = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)))
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) {
    Text(text, style = MaterialTheme.typography.titleSmall, color = Qf.colors.muted, modifier = modifier.padding(top = 6.dp))
}

@Composable
fun CenteredMessage(icon: ImageVector, title: String, message: String, action: (@Composable () -> Unit)? = null, tag: String) {
    Column(Modifier.fillMaxWidth().padding(32.dp).testTag(tag), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Icon(icon, null, tint = Qf.colors.muted, modifier = Modifier.size(40.dp))
        Text(title, style = MaterialTheme.typography.titleMedium)
        Text(message, style = MaterialTheme.typography.bodyMedium, color = Qf.colors.muted)
        action?.invoke()
    }
}

@Composable
fun EmptyState(message: String, action: (@Composable () -> Unit)? = null) =
    CenteredMessage(Icons.Outlined.Inbox, "Henüz veri yok", message, action, "empty_state")

/**
 * Standard screen body: loading / error (+retry) / empty / data, pull-to-refresh, cached-data banner and
 * "last updated" label. [isEmpty] decides when real data is absent (never replaced with placeholders).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun StateScreen(
    state: UiState,
    onRefresh: () -> Unit,
    isEmpty: (JsonObject) -> Boolean = { false },
    emptyMessage: String = "Backend bu ekran için henüz veri döndürmedi.",
    emptyAction: (@Composable () -> Unit)? = null,
    content: LazyListScope.(JsonObject) -> Unit,
) {
    when (state) {
        UiState.Loading -> Box(Modifier.fillMaxSize().testTag("loading_state"), contentAlignment = Alignment.Center) {
            CircularProgressIndicator()
        }
        is UiState.Failed -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            CenteredMessage(if (state.code == 0) Icons.Outlined.CloudOff else Icons.Outlined.ErrorOutline,
                if (state.code == 0) "Bağlantı yok" else "Hata", state.message,
                { Button(onClick = onRefresh) { Text("Tekrar dene") } }, "error_state")
        }
        is UiState.Ready -> PullToRefreshBox(isRefreshing = false, onRefresh = onRefresh, modifier = Modifier.fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                item {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (state.fromCache) {
                            StatusPill("ÖNBELLEK", Qf.colors.warning)
                            Spacer(Modifier.width(8.dp))
                        }
                        Text("Son güncelleme: ${Fmt.ago(state.updatedAt)}", style = MaterialTheme.typography.labelSmall,
                            color = Qf.colors.muted, modifier = Modifier.testTag("last_updated"))
                    }
                    if (state.fromCache && state.warning != null) {
                        Text(state.warning, style = MaterialTheme.typography.bodySmall, color = Qf.colors.warning)
                    }
                }
                if (isEmpty(state.data)) item { EmptyState(emptyMessage, emptyAction) } else content(state.data)
            }
        }
    }
}

@Composable
fun ChipSelector(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit, modifier: Modifier = Modifier) {
    androidx.compose.foundation.lazy.LazyRow(modifier, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        items(options.size) { i ->
            val (value, label) = options[i]
            FilterChip(selected = value == selected, onClick = { onSelect(value) }, label = { Text(label) })
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Dropdown(label: String, options: List<Pair<String, String>>, selected: String?, onSelect: (String) -> Unit,
             modifier: Modifier = Modifier) {
    var expanded by remember { mutableStateOf(false) }
    ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = it }, modifier = modifier) {
        OutlinedTextField(
            value = options.firstOrNull { it.first == selected }?.second ?: (selected ?: ""),
            onValueChange = {}, readOnly = true, label = { Text(label) },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) },
            modifier = Modifier.menuAnchor(MenuAnchorType.PrimaryNotEditable).fillMaxWidth(), singleLine = true,
        )
        ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            options.forEach { (v, l) -> DropdownMenuItem(text = { Text(l) }, onClick = { onSelect(v); expanded = false }) }
        }
    }
}

@Composable
fun NumberField(label: String, value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier, suffix: String? = null) {
    OutlinedTextField(value = value, onValueChange = { v -> onChange(v.filter { it.isDigit() || it == '.' || it == '-' }) },
        label = { Text(label) }, singleLine = true, modifier = modifier,
        suffix = suffix?.let { { Text(it) } }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
}

@Composable
fun ConfirmDialog(title: String, text: String, confirm: String = "Onayla", onConfirm: () -> Unit, onDismiss: () -> Unit) {
    androidx.compose.material3.AlertDialog(onDismissRequest = onDismiss, title = { Text(title) }, text = { Text(text) },
        confirmButton = { TextButton(onClick = { onConfirm(); onDismiss() }) { Text(confirm) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Vazgeç") } })
}

@Composable
fun ActionRow(content: @Composable RowScope.() -> Unit) =
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically, content = content)

@Composable
fun SmallButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) =
    OutlinedButton(onClick = onClick, enabled = enabled, modifier = modifier, contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)) {
        Text(text, style = MaterialTheme.typography.labelMedium)
    }
