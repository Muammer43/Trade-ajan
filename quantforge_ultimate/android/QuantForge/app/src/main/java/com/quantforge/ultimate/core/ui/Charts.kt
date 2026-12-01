package com.quantforge.ultimate.core.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.background
import com.quantforge.ultimate.core.theme.Qf
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

data class Series(val name: String, val points: List<Pair<Double, Double>>, val color: Color? = null)
data class CandleUi(val ts: Double, val o: Double, val h: Double, val l: Double, val c: Double)

@Composable
private fun AxisLabels(top: String, bottom: String) {
    Row(Modifier.fillMaxWidth()) {
        Text(bottom, style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted, modifier = Modifier.weight(1f))
        Text(top, style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
    }
}

/** Multi-series line chart drawn on Canvas. Only real backend points are plotted. */
@Composable
fun LineChart(series: List<Series>, height: Dp = 180.dp, fill: Boolean = true, zeroLine: Boolean = false,
              yFormat: (Double) -> String = { String.format(java.util.Locale.US, "%.2f", it) }) {
    val valid = series.filter { it.points.size >= 2 }
    if (valid.isEmpty()) {
        Text("Grafik için yeterli veri yok", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
        return
    }
    val palette = Qf.colors.series
    val grid = Qf.colors.gridLine
    val xs = valid.flatMap { s -> s.points.map { it.first } }
    val ys = valid.flatMap { s -> s.points.map { it.second } } + if (zeroLine) listOf(0.0) else emptyList()
    val minX = xs.min(); val maxX = xs.max(); val minY = ys.min(); val maxY = ys.max()
    val spanX = (maxX - minX).takeIf { it > 0 } ?: 1.0
    val spanY = (maxY - minY).takeIf { it > 0 } ?: max(abs(maxY), 1.0)
    Column {
        Canvas(Modifier.fillMaxWidth().height(height).testTag("line_chart")) {
            val w = size.width; val h = size.height
            fun px(x: Double) = ((x - minX) / spanX * w).toFloat()
            fun py(y: Double) = (h - (y - minY) / spanY * h).toFloat()
            for (i in 0..4) {
                val y = h * i / 4f
                drawLine(grid, Offset(0f, y), Offset(w, y), strokeWidth = 1f)
            }
            if (zeroLine && minY < 0 && maxY > 0) {
                drawLine(grid.copy(alpha = 0.6f), Offset(0f, py(0.0)), Offset(w, py(0.0)), 2f,
                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(8f, 8f)))
            }
            valid.forEachIndexed { idx, s ->
                val color = s.color ?: palette[idx % palette.size]
                val path = Path()
                s.points.forEachIndexed { i, (x, y) -> if (i == 0) path.moveTo(px(x), py(y)) else path.lineTo(px(x), py(y)) }
                if (fill && valid.size == 1) {
                    val area = Path().apply {
                        addPath(path); lineTo(px(s.points.last().first), h); lineTo(px(s.points.first().first), h); close()
                    }
                    drawPath(area, Brush.verticalGradient(listOf(color.copy(alpha = 0.28f), Color.Transparent)))
                }
                drawPath(path, color, style = Stroke(width = 4f, cap = StrokeCap.Round))
            }
        }
        AxisLabels(top = "maks ${yFormat(maxY)}", bottom = "min ${yFormat(minY)}")
        if (valid.size > 1) Legend(valid.mapIndexed { i, s -> s.name to (s.color ?: palette[i % palette.size]) })
    }
}

@Composable
fun Legend(items: List<Pair<String, Color>>) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        items.take(6).forEach { (name, c) ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(8.dp).clip(CircleShape).background(c))
                Spacer(Modifier.width(4.dp))
                Text(name, style = MaterialTheme.typography.labelSmall, maxLines = 1)
            }
        }
    }
}

/** Positive/negative bars (monthly returns, P&L by asset ...). */
@Composable
fun BarChart(items: List<Pair<String, Double>>, height: Dp = 150.dp, format: (Double) -> String = { String.format(java.util.Locale.US, "%.2f", it) }) {
    if (items.isEmpty()) {
        Text("Grafik için veri yok", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted); return
    }
    val pos = Qf.colors.positive; val neg = Qf.colors.negative; val grid = Qf.colors.gridLine
    val maxAbs = items.maxOf { abs(it.second) }.takeIf { it > 0 } ?: 1.0
    Column {
        Canvas(Modifier.fillMaxWidth().height(height).testTag("bar_chart")) {
            val w = size.width; val h = size.height; val mid = h / 2f
            drawLine(grid, Offset(0f, mid), Offset(w, mid), 2f)
            val slot = w / items.size
            items.forEachIndexed { i, (_, v) ->
                val bh = (abs(v) / maxAbs * (h / 2f - 4f)).toFloat()
                val left = i * slot + slot * 0.15f
                val top = if (v >= 0) mid - bh else mid
                drawRect(if (v >= 0) pos else neg, Offset(left, top), Size(slot * 0.7f, max(bh, 1f)))
            }
        }
        Row(Modifier.fillMaxWidth()) {
            Text(items.first().first, style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted, modifier = Modifier.weight(1f))
            Text("±${format(maxAbs)}", style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted, modifier = Modifier.weight(1f))
            Text(items.last().first, style = MaterialTheme.typography.labelSmall, color = Qf.colors.muted)
        }
    }
}

@Composable
fun Histogram(edges: List<Double>, counts: List<Double>, height: Dp = 130.dp) {
    if (counts.isEmpty() || edges.size < 2) {
        Text("Dağılım için işlem yok", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted); return
    }
    val pos = Qf.colors.positive; val neg = Qf.colors.negative
    val maxC = counts.max().takeIf { it > 0 } ?: 1.0
    Column {
        Canvas(Modifier.fillMaxWidth().height(height).testTag("histogram")) {
            val slot = size.width / counts.size
            counts.forEachIndexed { i, c ->
                val bh = (c / maxC * size.height).toFloat()
                val center = (edges[i] + edges[i + 1]) / 2
                drawRect(if (center >= 0) pos else neg, Offset(i * slot + 1f, size.height - bh), Size(slot - 2f, bh))
            }
        }
        AxisLabels(top = "${String.format(java.util.Locale.US, "%.1f", edges.last())}R",
            bottom = "${String.format(java.util.Locale.US, "%.1f", edges.first())}R")
    }
}

@Composable
fun CandleChart(candles: List<CandleUi>, height: Dp = 220.dp) {
    if (candles.size < 2) {
        Text("Mum verisi yok", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted); return
    }
    val up = Qf.colors.positive; val down = Qf.colors.negative; val grid = Qf.colors.gridLine
    val lo = candles.minOf { it.l }; val hi = candles.maxOf { it.h }
    val span = (hi - lo).takeIf { it > 0 } ?: 1.0
    Column {
        Canvas(Modifier.fillMaxWidth().height(height).testTag("candle_chart")) {
            val slot = size.width / candles.size
            fun py(v: Double) = (size.height - (v - lo) / span * size.height).toFloat()
            for (i in 0..4) drawLine(grid, Offset(0f, size.height * i / 4f), Offset(size.width, size.height * i / 4f), 1f)
            candles.forEachIndexed { i, k ->
                val x = i * slot + slot / 2
                val c = if (k.c >= k.o) up else down
                drawLine(c, Offset(x, py(k.h)), Offset(x, py(k.l)), strokeWidth = max(1f, slot * 0.12f))
                val top = py(max(k.o, k.c)); val bot = py(min(k.o, k.c))
                drawRect(c, Offset(x - slot * 0.35f, top), Size(slot * 0.7f, max(1f, bot - top)))
            }
        }
        AxisLabels(top = com.quantforge.ultimate.core.util.Fmt.price(hi), bottom = com.quantforge.ultimate.core.util.Fmt.price(lo))
    }
}

/** Horizontal regime timeline: one coloured segment per regime period. */
@Composable
fun RegimeTimeline(segments: List<Triple<String, Double, Double>>, colorOf: @Composable (String) -> Color, height: Dp = 26.dp) {
    if (segments.isEmpty()) return
    val start = segments.first().second; val end = segments.last().third
    val span = (end - start).takeIf { it > 0 } ?: 1.0
    val colors = segments.map { colorOf(it.first) }
    Canvas(Modifier.fillMaxWidth().height(height).testTag("regime_timeline")) {
        segments.forEachIndexed { i, (_, a, b) ->
            val x0 = ((a - start) / span * size.width).toFloat()
            val x1 = ((b - start) / span * size.width).toFloat()
            drawRect(colors[i], Offset(x0, 0f), Size(max(1f, x1 - x0), size.height))
        }
    }
}
