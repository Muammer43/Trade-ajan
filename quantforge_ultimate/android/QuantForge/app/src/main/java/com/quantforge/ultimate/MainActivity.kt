package com.quantforge.ultimate

import android.Manifest
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import com.quantforge.ultimate.core.theme.QuantForgeTheme
import com.quantforge.ultimate.data.AppSettings
import com.quantforge.ultimate.navigation.QuantForgeRoot

class MainActivity : ComponentActivity() {
    private val notifPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val container = (application as QuantForgeApp).container
        if (Build.VERSION.SDK_INT >= 33) notifPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        container.realtime.start()
        setContent {
            val settings by container.settingsStore.settings.collectAsState(initial = null)
            val s: AppSettings? = settings
            QuantForgeTheme(themePref = s?.theme ?: "dark") {
                QuantForgeRoot(container = container, settings = s)
            }
        }
    }
}
