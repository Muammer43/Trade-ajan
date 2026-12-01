package com.quantforge.ultimate

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.Repository
import com.quantforge.ultimate.data.local.AppDatabase
import com.quantforge.ultimate.data.remote.ApiClient
import com.quantforge.ultimate.data.remote.ApiException
import com.quantforge.ultimate.data.remote.ConnectionConfig
import com.quantforge.ultimate.domain.ScreenViewModel
import com.quantforge.ultimate.domain.UiState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** API connection behaviour against a real HTTP server (MockWebServer), incl. offline cache fallback. */
@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = android.app.Application::class)
class ApiConnectionTest {
    private lateinit var backend: FakeBackend
    private lateinit var db: AppDatabase
    private lateinit var repo: Repository
    private lateinit var config: ConnectionConfig

    @Before fun setUp() {
        Dispatchers.setMain(Dispatchers.Unconfined)
        backend = FakeBackend(mapOf(
            "/health" to (200 to """{"status":"ok","mode":"PAPER_ONLY"}"""),
            "/api/v1/dashboard" to (200 to Fixtures.EMPTY_DASHBOARD),
            "/api/v1/strategies" to (200 to Fixtures.NO_STRATEGIES),
            "/api/v1/auth/check" to (401 to """{"error":"unauthorized","message":"Missing or invalid token"}"""),
            "/api/v1/markets/GBPUSD/candles" to (503 to """{"error":"data_unavailable","message":"No stored real data for GBPUSD 1h."}"""),
        ))
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), AppDatabase::class.java).allowMainThreadQueries().build()
        config = ConnectionConfig(backend.baseUrl, "test-token")
        repo = Repository(ApiClient(config), db)
    }

    @After fun tearDown() { backend.shutdown(); db.close(); Dispatchers.resetMain() }

    @Test fun sendsTokenAndClientVersionHeaders() = runBlocking {
        repo.health()
        val r = backend.requests.last()
        assertEquals("Bearer test-token", r.getHeader("Authorization"))
        assertEquals(BuildConfig.VERSION_NAME, r.getHeader("X-Client-Version"))
    }

    @Test fun mapsBackendErrorsToMessages() = runBlocking {
        try { repo.checkAuth(); fail() } catch (e: ApiException) { assertEquals(401, e.code); assertTrue(e.message.contains("eşleştirin")) }
        try { repo.candles("GBPUSD", "1h"); fail() } catch (e: ApiException) {
            assertEquals(503, e.code); assertEquals("data_unavailable", e.error); assertTrue(e.message.contains("No stored real data"))
        }
    }

    @Test fun offlineFallsBackToClearlyMarkedCache() = runBlocking {
        val fresh = repo.dashboard()
        assertEquals(false, fresh.fromCache)
        backend.shutdown()
        val cached = repo.dashboard()
        assertTrue(cached.fromCache)
        assertTrue(cached.error!!.contains("Backend'e ulaşılamıyor"))
        assertEquals("running", (cached.data["system"] as kotlinx.serialization.json.JsonObject).str("status"))
    }

    @Test fun offlineWithoutCacheIsAnError() = runBlocking {
        config.baseUrl = "http://127.0.0.1:1"
        try { repo.markets(); fail() } catch (e: ApiException) { assertEquals(0, e.code) }
    }

    @Test fun viewModelGoesLoadingToReadyAndFailed() = runBlocking {
        val vm = ScreenViewModel(repo)
        vm.bind { it.strategies(null) }
        val ready = withTimeout(5_000) { vm.state.first { it !is UiState.Loading } }
        assertTrue(ready is UiState.Ready)
        val vm2 = ScreenViewModel(repo)
        vm2.bind { it.candles("GBPUSD", "1h") }
        val failed = withTimeout(5_000) { vm2.state.first { it !is UiState.Loading } }
        assertTrue(failed is UiState.Failed && failed.code == 503)
    }
}
