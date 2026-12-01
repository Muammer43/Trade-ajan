package com.quantforge.ultimate.core.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** Semantic colours that Material does not cover (gains, losses, warnings, chart series). */
@Immutable
data class QfColors(
    val positive: Color,
    val negative: Color,
    val warning: Color,
    val info: Color,
    val gold: Color,
    val gridLine: Color,
    val muted: Color,
    val series: List<Color>,
)

private val DarkQf = QfColors(
    positive = Color(0xFF2ECC8F), negative = Color(0xFFF0566B), warning = Color(0xFFF2A93B),
    info = Color(0xFF5AA9FF), gold = Color(0xFFE2B857), gridLine = Color(0x22FFFFFF), muted = Color(0xFF8A94A8),
    series = listOf(Color(0xFF3DD6C6), Color(0xFFE2B857), Color(0xFF8C7CF0), Color(0xFF5AA9FF), Color(0xFFF07FA8),
        Color(0xFF9BD45A)),
)
private val LightQf = QfColors(
    positive = Color(0xFF138A5C), negative = Color(0xFFC62E45), warning = Color(0xFFB86E00),
    info = Color(0xFF1F6FD1), gold = Color(0xFF9C7418), gridLine = Color(0x22000000), muted = Color(0xFF5E6778),
    series = listOf(Color(0xFF0E8F84), Color(0xFF9C7418), Color(0xFF5B49C9), Color(0xFF1F6FD1), Color(0xFFC2456F),
        Color(0xFF5C8F1E)),
)

val LocalQfColors = staticCompositionLocalOf { DarkQf }

private val DarkScheme = darkColorScheme(
    primary = Color(0xFF3DD6C6), onPrimary = Color(0xFF00201D), primaryContainer = Color(0xFF0E3B38),
    onPrimaryContainer = Color(0xFFB8F5EE), secondary = Color(0xFFE2B857), onSecondary = Color(0xFF2B2000),
    secondaryContainer = Color(0xFF3A2F10), onSecondaryContainer = Color(0xFFF6E2B0),
    background = Color(0xFF0A0E16), onBackground = Color(0xFFE6EAF2), surface = Color(0xFF111827),
    onSurface = Color(0xFFE6EAF2), surfaceVariant = Color(0xFF1A2333), onSurfaceVariant = Color(0xFFA9B3C6),
    surfaceContainer = Color(0xFF121A28), surfaceContainerHigh = Color(0xFF182233),
    surfaceContainerHighest = Color(0xFF1E293C), surfaceContainerLow = Color(0xFF0F1622),
    outline = Color(0xFF2C3850), outlineVariant = Color(0xFF223047), error = Color(0xFFF0566B),
    onError = Color(0xFF3A0010),
)
private val LightScheme = lightColorScheme(
    primary = Color(0xFF0E8F84), onPrimary = Color.White, secondary = Color(0xFF9C7418),
    background = Color(0xFFF5F7FB), onBackground = Color(0xFF111827), surface = Color.White,
    onSurface = Color(0xFF111827), surfaceVariant = Color(0xFFE9EDF4), onSurfaceVariant = Color(0xFF4A5468),
    outline = Color(0xFFC7CEDB), error = Color(0xFFC62E45),
)

private val Mono = FontFamily.Monospace
val QfTypography = Typography(
    headlineSmall = TextStyle(fontWeight = FontWeight.SemiBold, fontSize = 22.sp, letterSpacing = 0.sp),
    titleLarge = TextStyle(fontWeight = FontWeight.SemiBold, fontSize = 20.sp),
    titleMedium = TextStyle(fontWeight = FontWeight.SemiBold, fontSize = 16.sp),
    titleSmall = TextStyle(fontWeight = FontWeight.Medium, fontSize = 14.sp),
    bodyLarge = TextStyle(fontSize = 15.sp, lineHeight = 21.sp),
    bodyMedium = TextStyle(fontSize = 14.sp, lineHeight = 19.sp),
    bodySmall = TextStyle(fontSize = 12.sp, lineHeight = 16.sp),
    labelLarge = TextStyle(fontWeight = FontWeight.Medium, fontSize = 14.sp),
    labelMedium = TextStyle(fontWeight = FontWeight.Medium, fontSize = 12.sp, letterSpacing = 0.3.sp),
    labelSmall = TextStyle(fontWeight = FontWeight.Medium, fontSize = 11.sp, letterSpacing = 0.4.sp),
)
/** Tabular numbers for prices and metrics. */
val NumberStyle = TextStyle(fontFamily = Mono, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)

@Composable
fun QuantForgeTheme(themePref: String = "dark", content: @Composable () -> Unit) {
    val dark = when (themePref) {
        "light" -> false
        "system" -> isSystemInDarkTheme()
        else -> true
    }
    androidx.compose.runtime.CompositionLocalProvider(LocalQfColors provides if (dark) DarkQf else LightQf) {
        MaterialTheme(colorScheme = if (dark) DarkScheme else LightScheme, typography = QfTypography, content = content)
    }
}

object Qf {
    val colors: QfColors
        @Composable get() = LocalQfColors.current
}
