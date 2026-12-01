package com.quantforge.ultimate.feature.more

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AccountBalanceWallet
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Insights
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.navigation.LocalNav

@Composable
fun MoreScreen() {
    val nav = LocalNav.current
    val entries = listOf(
        Triple("paper", "Paper Trading", "Sanal hesaplar, emirler, pozisyonlar") to Icons.Outlined.AccountBalanceWallet,
        Triple("risk", "Risk Merkezi", "Limitler, kullanım, acil durdurma") to Icons.Outlined.Shield,
        Triple("analytics", "Analitik", "Equity, drawdown, dağılımlar, rejim zaman çizelgesi") to Icons.Outlined.Insights,
        Triple("history", "Geçmiş", "Sistem olayları, işlemler, hatalar") to Icons.Outlined.History,
        Triple("settings", "Ayarlar", "Bağlantı, veri sağlayıcı, bildirimler, yedekleme") to Icons.Outlined.Settings,
    )
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        entries.forEach { (t, icon) ->
            item {
                QfCard(onClick = { nav.navigate(t.first) }, modifier = Modifier.testTag("more_${t.first}")) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(icon, null, tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.width(14.dp))
                        androidx.compose.foundation.layout.Column {
                            Text(t.second, style = MaterialTheme.typography.titleMedium)
                            Text(t.third, style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
                        }
                    }
                }
            }
        }
    }
}
