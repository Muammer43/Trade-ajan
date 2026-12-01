package com.quantforge.ultimate

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest

/** Fake backend: answers by path prefix; records requests for assertions. */
class FakeBackend(private val routes: Map<String, Pair<Int, String>>) {
    val server = MockWebServer()
    val requests = mutableListOf<RecordedRequest>()

    init {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requests.add(request)
                val path = request.path?.substringBefore("?") ?: ""
                val match = routes.entries.filter { path.startsWith(it.key) }.maxByOrNull { it.key.length }
                    ?: return MockResponse().setResponseCode(404).setBody("""{"error":"not_found","message":"no route $path"}""")
                return MockResponse().setResponseCode(match.value.first).setHeader("Content-Type", "application/json").setBody(match.value.second)
            }
        }
        server.start()
    }

    val baseUrl: String get() = server.url("/").toString().trimEnd('/')
    fun shutdown() = server.shutdown()
}

object Fixtures {
    const val EMPTY_DASHBOARD = """{"generated_at":1.0,"system":{"status":"running","uptime_s":120,"api_version":"1.0.0","trading_mode":"PAPER_ONLY","resources":{"load_per_core":0.1,"mem_available_mb":900},"worker":{},"demo_mode":false},
      "data":{"markets_with_data":0,"markets_total":10,"stale":[],"items":[]},"ai":{"last_decision":null,"research":[]},"strategies":[],
      "paper":{"equity":0,"balance":0,"accounts":0,"open_positions":0,"day":{"pnl":null,"pct":null},"week":{"pnl":null,"pct":null},"month":{"pnl":null,"pct":null},"max_drawdown_pct":0},
      "risk":{"level":"normal","emergency_stop":false,"accounts":[]},"jobs":{"running":[],"queued":0,"failed_24h":0,"next_task":null},"positions":[],"recent_trades":[]}"""
    const val MARKETS = """{"markets":[{"symbol":"XAUUSD","asset_class":"metal","spread_assumption":0.3,"session":"open","data_status":"ok","price":3649.5,"provider":"twelve_data","is_demo":false,"age_minutes":20,"change_24h_pct":-0.13,"volatility_ann_pct":27.8,"quality_score":99.1},
      {"symbol":"BTCUSDT","asset_class":"crypto","spread_assumption":0.02,"session":"open","data_status":"demo","price":60000,"provider":"demo","is_demo":true}],"demo_mode":true}"""
    const val NO_STRATEGIES = """{"strategies":[]}"""
}
