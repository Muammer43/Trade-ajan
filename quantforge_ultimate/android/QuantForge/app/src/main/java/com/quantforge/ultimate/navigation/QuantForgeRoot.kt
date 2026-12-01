package com.quantforge.ultimate.navigation

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.CandlestickChart
import androidx.compose.material.icons.outlined.Dashboard
import androidx.compose.material.icons.outlined.EventNote
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.quantforge.ultimate.AppContainer
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.data.AppSettings
import com.quantforge.ultimate.data.remote.LinkState
import com.quantforge.ultimate.feature.adaptive.AdaptiveScreen
import com.quantforge.ultimate.feature.analytics.AnalyticsScreen
import com.quantforge.ultimate.feature.backtest.BacktestDetailScreen
import com.quantforge.ultimate.feature.backtest.BacktestHub
import com.quantforge.ultimate.feature.calendar.TaskEditorScreen
import com.quantforge.ultimate.feature.dashboard.DashboardScreen
import com.quantforge.ultimate.feature.history.HistoryScreen
import com.quantforge.ultimate.feature.markets.MarketDetailScreen
import com.quantforge.ultimate.feature.markets.MarketsScreen
import com.quantforge.ultimate.feature.more.MoreScreen
import com.quantforge.ultimate.feature.onboarding.OnboardingScreen
import com.quantforge.ultimate.feature.paper.PaperAccountScreen
import com.quantforge.ultimate.feature.paper.PaperScreen
import com.quantforge.ultimate.feature.research.ResearchHub
import com.quantforge.ultimate.feature.research.ResearchRunScreen
import com.quantforge.ultimate.feature.risk.RiskScreen
import com.quantforge.ultimate.feature.settings.SettingsScreen
import com.quantforge.ultimate.feature.strategies.StrategyCompareScreen
import com.quantforge.ultimate.feature.strategies.StrategyDetailScreen

private data class Tab(val route: String, val label: String, val icon: ImageVector)

private val TABS = listOf(
    Tab("dashboard", "Panel", Icons.Outlined.Dashboard),
    Tab("markets", "Piyasalar", Icons.Outlined.CandlestickChart),
    Tab("research", "AI & Strateji", Icons.Outlined.Psychology),
    Tab("backtest", "Backtest", Icons.Outlined.EventNote),
    Tab("more", "Diğer", Icons.Outlined.Apps),
)

private val TITLES = mapOf(
    "dashboard" to "QuantForge", "markets" to "Piyasalar", "research" to "AI & Strateji", "backtest" to "Backtest",
    "more" to "Diğer", "paper" to "Paper Trading", "risk" to "Risk Merkezi", "analytics" to "Analitik",
    "history" to "Geçmiş", "settings" to "Ayarlar", "adaptive" to "Adaptif AI",
)

@Composable
fun QuantForgeRoot(container: AppContainer, settings: AppSettings?) {
    if (settings == null) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        return
    }
    val snackbar = remember { SnackbarHostState() }
    val nav = rememberNavController()
    CompositionLocalProvider(LocalContainer provides container, LocalNav provides nav, LocalSnackbar provides snackbar) {
        if (!settings.onboardingDone) OnboardingScreen() else MainScaffold(container)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MainScaffold(container: AppContainer) {
    val nav = LocalNav.current
    val snackbar = LocalSnackbar.current
    val entry by nav.currentBackStackEntryAsState()
    val route = entry?.destination?.route ?: "dashboard"
    val base = route.substringBefore("/")
    val link by container.realtime.state.collectAsState()
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(TITLES[base] ?: base.replaceFirstChar { it.uppercase() }, style = MaterialTheme.typography.titleLarge) },
                actions = {
                    val (txt, col) = when (link) {
                        LinkState.CONNECTED -> "CANLI BAĞLANTI" to Qf.colors.positive
                        LinkState.CONNECTING -> "BAĞLANIYOR" to Qf.colors.warning
                        LinkState.UNAUTHORIZED -> "EŞLEŞTİRME GEREKLİ" to Qf.colors.negative
                        LinkState.DISCONNECTED -> "BAĞLANTI YOK" to Qf.colors.negative
                    }
                    StatusPill(txt, col, Modifier.padding(end = 12.dp).testTag("link_state"))
                    StatusPill("PAPER", Qf.colors.gold, Modifier.padding(end = 12.dp))
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainerLow) {
                TABS.forEach { tab ->
                    val selected = base == tab.route || (tab.route == "more" && base in setOf("paper", "risk", "analytics",
                        "history", "settings", "paper_account")) || (tab.route == "research" && base in setOf("strategy",
                        "research_run", "compare", "adaptive")) || (tab.route == "markets" && base == "market") ||
                        (tab.route == "backtest" && base in setOf("backtest_detail", "task_edit"))
                    NavigationBarItem(
                        selected = selected,
                        onClick = {
                            nav.navigate(tab.route) {
                                popUpTo(nav.graph.findStartDestination().id) { saveState = true }
                                launchSingleTop = true
                                restoreState = true
                            }
                        },
                        icon = { Icon(tab.icon, contentDescription = tab.label) },
                        label = { Text(tab.label, maxLines = 1) },
                        modifier = Modifier.testTag("tab_${tab.route}"),
                    )
                }
            }
        },
        snackbarHost = { SnackbarHost(snackbar) },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        NavHost(nav, startDestination = "dashboard", modifier = Modifier.padding(pad)) {
            composable("dashboard") { DashboardScreen() }
            composable("markets") { MarketsScreen() }
            composable("market/{symbol}", listOf(navArgument("symbol") { type = NavType.StringType })) {
                MarketDetailScreen(it.arguments?.getString("symbol") ?: "XAUUSD")
            }
            composable("research") { ResearchHub() }
            composable("adaptive") { AdaptiveScreen() }
            composable("strategy/{id}") { StrategyDetailScreen(it.arguments?.getString("id") ?: "") }
            composable("compare/{ids}") { StrategyCompareScreen((it.arguments?.getString("ids") ?: "").split(",")) }
            composable("research_run/{id}") { ResearchRunScreen(it.arguments?.getString("id") ?: "") }
            composable("backtest") { BacktestHub() }
            composable("backtest_detail/{id}") { BacktestDetailScreen(it.arguments?.getString("id") ?: "") }
            composable("task_edit/{id}") { TaskEditorScreen(it.arguments?.getString("id")?.takeIf { id -> id != "new" }) }
            composable("more") { MoreScreen() }
            composable("paper") { PaperScreen() }
            composable("paper_account/{id}") { PaperAccountScreen(it.arguments?.getString("id") ?: "") }
            composable("risk") { RiskScreen() }
            composable("analytics") { AnalyticsScreen() }
            composable("history") { HistoryScreen() }
            composable("settings") { SettingsScreen() }
        }
    }
}

private val Int.dp get() = androidx.compose.ui.unit.Dp(this.toFloat())
