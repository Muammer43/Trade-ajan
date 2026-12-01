package com.quantforge.ultimate

import android.app.Application
import android.content.Context
import com.quantforge.ultimate.data.Repository
import com.quantforge.ultimate.data.SettingsStore
import com.quantforge.ultimate.data.local.AppDatabase
import com.quantforge.ultimate.data.remote.ApiClient
import com.quantforge.ultimate.data.remote.ConnectionConfig
import com.quantforge.ultimate.data.remote.RealtimeClient
import com.quantforge.ultimate.data.work.NotificationWorker
import com.quantforge.ultimate.data.work.Notifications
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** Manual dependency container (small app; avoids annotation-processing DI on a phone-first build). */
class AppContainer(context: Context) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    val settingsStore = SettingsStore(context)
    val config = ConnectionConfig(BuildConfig.DEFAULT_BASE_URL, null)
    val apiClient = ApiClient(config)
    val db = AppDatabase.create(context)
    val repository = Repository(apiClient, db)
    val realtime = RealtimeClient(apiClient, scope)

    init {
        scope.launch {
            settingsStore.settings.collect { s ->
                val changed = s.baseUrl != config.baseUrl || s.token != config.token
                config.baseUrl = s.baseUrl
                config.token = s.token
                if (changed && s.token != null) realtime.restart()
            }
        }
    }
}

class QuantForgeApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        Notifications.createChannels(this)
        NotificationWorker.schedule(this)
    }
}
