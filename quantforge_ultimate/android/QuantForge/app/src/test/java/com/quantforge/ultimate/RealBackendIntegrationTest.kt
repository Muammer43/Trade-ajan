package com.quantforge.ultimate

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.Repository
import com.quantforge.ultimate.data.jsonOf
import com.quantforge.ultimate.data.local.AppDatabase
import com.quantforge.ultimate.data.remote.ApiClient
import com.quantforge.ultimate.data.remote.ConnectionConfig
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * Talks to a REAL running QuantForge backend. Skipped unless started with
 *   ./gradlew testDebugUnitTest -Pqf.it.baseUrl=http://127.0.0.1:8765 -Pqf.it.pairCode=XXXXXXXX
 * (scripts/android_integration.sh does this end to end).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = android.app.Application::class)
class RealBackendIntegrationTest {
    @Test fun appDataLayerWorksAgainstRealBackend() = runBlocking {
        val base = System.getProperty("qf.it.baseUrl")
        val code = System.getProperty("qf.it.pairCode")
        assumeTrue("real backend not configured", !base.isNullOrBlank() && !code.isNullOrBlank())
        val db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), AppDatabase::class.java).build()
        val config = ConnectionConfig(base!!, null)
        val repo = Repository(ApiClient(config), db)

        assertEquals(false, repo.version().bool("live_trading"))
        val token = repo.pair(code!!, "robolectric-it").str("token")
        assertNotNull(token)
        config.token = token

        val dash = repo.dashboard()
        assertFalse(dash.fromCache)
        assertEquals("PAPER_ONLY", dash.data.obj("system").str("trading_mode"))
        val markets = repo.markets().data.arr("markets").objects()
        assertTrue(markets.any { it.str("symbol") == "XAUUSD" })
        repo.strategies(null)
        repo.risk()
        repo.researchRuns()
        repo.calendar()
        val acc = repo.createAccount("IT account", 10_000.0, emptyList(), false)
        assertEquals("PAPER", acc.str("mode"))
        val task = repo.createTask(jsonOf("title" to "IT task", "task_type" to "monthly_report",
            "start_at" to System.currentTimeMillis() / 1000 + 3600, "recurrence" to "weekly"))
        repo.deleteTask(task.str("id")!!)
        db.close()
    }

    private suspend fun Repository.calendar() = occurrences(System.currentTimeMillis() / 1000.0, System.currentTimeMillis() / 1000.0 + 7 * 86400)
}
