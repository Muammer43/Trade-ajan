package com.quantforge.ultimate

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import com.quantforge.ultimate.core.theme.QuantForgeTheme
import com.quantforge.ultimate.data.AppSettings
import com.quantforge.ultimate.data.work.NotificationWorker
import com.quantforge.ultimate.data.work.Notifications
import com.quantforge.ultimate.navigation.QuantForgeRoot
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Compose UI flows on the JVM (Robolectric) against a fake HTTP backend. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class, qualifiers = "w411dp-h1200dp-xhdpi")
class UiFlowTest {
    @get:Rule val compose = createComposeRule()
    private var backend: FakeBackend? = null
    private val ctx: Context get() = ApplicationProvider.getApplicationContext()

    @After fun tearDown() { backend?.shutdown() }

    private fun container(routes: Map<String, Pair<Int, String>>): AppContainer {
        val b = FakeBackend(routes).also { backend = it }
        val c = AppContainer(ctx)
        runBlocking {
            c.settingsStore.setBaseUrl(b.baseUrl)
            c.settingsStore.setToken("tok")
            c.settingsStore.setOnboardingDone(true)
        }
        c.config.baseUrl = b.baseUrl
        c.config.token = "tok"
        return c
    }

    private val baseRoutes = mapOf(
        "/api/v1/dashboard" to (200 to Fixtures.EMPTY_DASHBOARD),
        "/api/v1/markets" to (200 to Fixtures.MARKETS),
        "/api/v1/strategies" to (200 to Fixtures.NO_STRATEGIES),
        "/api/v1/backtests" to (200 to """{"backtests":[]}"""),
        "/api/v1/calendar/occurrences" to (200 to """{"items":[],"now":1.0}"""),
        "/api/v1/calendar/queue" to (200 to """{"queue":[],"resources":{"load_per_core":0.1,"mem_available_mb":800},"worker":{}}"""),
        "/api/v1/paper/accounts" to (200 to """{"accounts":[],"mode":"PAPER_ONLY"}"""),
    )

    private fun setRoot(c: AppContainer, settings: AppSettings = AppSettings(baseUrl = backend!!.baseUrl, token = "tok", onboardingDone = true)) {
        compose.setContent { QuantForgeTheme { QuantForgeRoot(c, settings) } }
    }

    @Test fun dashboardShowsRealEmptyStates() {
        setRoot(container(baseRoutes))
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("card_system").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("Hiç piyasa verisi yok. Piyasalar ekranından senkronizasyon başlatın.").assertIsDisplayed()
        compose.onNodeWithTag("last_updated").assertIsDisplayed()
    }

    @Test fun bottomNavigationReachesAllSections() {
        setRoot(container(baseRoutes))
        compose.onNodeWithTag("tab_markets").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText("XAUUSD").fetchSemanticsNodes().isNotEmpty() }
        compose.onAllNodesWithText("Kripto")[0].performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithText("BTCUSDT").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("DEMO").assertIsDisplayed() // demo data is labelled, never shown as live
        compose.onNodeWithTag("tab_research").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("empty_state").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("tab_backtest").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("run_backtest").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("backtest_tab_1").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("month_grid").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("tab_more").performClick()
        compose.onNodeWithTag("more_paper").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("create_account").fetchSemanticsNodes().isNotEmpty() }
    }

    @Test fun backendDownShowsErrorStateWithRetry() {
        val c = container(baseRoutes)
        backend!!.shutdown()
        setRoot(c)
        compose.waitUntil(8_000) { compose.onAllNodesWithTag("error_state").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("Bağlantı yok").assertIsDisplayed()
        compose.onNodeWithText("Tekrar dene").assertIsDisplayed()
    }

    @Test fun calendarNewTaskOpensEditor() {
        val routes = baseRoutes + mapOf(
            "/api/v1/calendar/tasks" to (200 to """{"tasks":[]}"""),
            "/api/v1/calendar/task-types" to (200 to """[{"type":"daily_backtest","title":"Daily automated backtest","heavy":false}]"""),
        )
        setRoot(container(routes))
        compose.onNodeWithTag("tab_backtest").performClick()
        compose.onNodeWithTag("backtest_tab_1").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("new_task").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("new_task").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("save_task").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("task_title").assertIsDisplayed()
    }

    @Test fun settingsNotificationToggleIsPersisted() {
        val routes = baseRoutes + mapOf("/api/v1/settings" to (200 to """{"providers":[],"twelve_data_key_configured":false,"demo_mode":false,"preferences":{},"llm":{"provider":"none"},"system":{"api_version":"1.0.0","trading_mode":"PAPER_ONLY"}}"""))
        val c = container(routes)
        setRoot(c)
        compose.onNodeWithTag("tab_more").performClick()
        compose.onNodeWithTag("more_settings").performClick()
        compose.waitUntil(5_000) { compose.onAllNodesWithTag("notify_risk").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("notify_risk").performClick()
        compose.waitUntil(5_000) { runBlocking { c.settingsStore.current().notify["risk"] == false } }
    }

    @Test fun onboardingStartsWithBackendCheck() {
        val c = container(baseRoutes + mapOf("/api/v1/version" to (200 to """{"api_version":"1.0.0","live_trading":false}""")))
        setRoot(c, AppSettings(baseUrl = backend!!.baseUrl, token = null, onboardingDone = false))
        compose.onNodeWithText("Kurulum 1/9: Backend bağlantısı").assertIsDisplayed()
        compose.onNodeWithTag("check_backend").assertIsDisplayed()
    }

    @Test fun notificationWorkerPostsBackendEventsOnce() = runBlocking {
        shadowOf(ctx as Application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        Notifications.createChannels(ctx)
        val c = container(mapOf("/api/v1/history/notifications" to (200 to
            """{"notifications":[{"id":7,"ts":100.0,"category":"job","severity":"info","title":"Backtest completed","message":"done"}]}""")))
        NotificationWorker.deliver(ctx, c)
        NotificationWorker.deliver(ctx, c)
        val nm = ctx.getSystemService(NotificationManager::class.java)
        assertEquals(1, shadowOf(nm).allNotifications.size)
        assertEquals(100.0, c.settingsStore.current().lastNotificationTs, 1e-9)
    }

    @Test fun notificationWorkerWarnsWhenBackendDisappears() = runBlocking {
        shadowOf(ctx as Application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        Notifications.createChannels(ctx)
        val c = container(emptyMap())
        backend!!.shutdown()
        NotificationWorker.deliver(ctx, c)
        val nm = ctx.getSystemService(NotificationManager::class.java)
        assertTrue(shadowOf(nm).allNotifications.any { shadowOf(it).contentTitle == "Backend bağlantısı koptu" })
    }
}
