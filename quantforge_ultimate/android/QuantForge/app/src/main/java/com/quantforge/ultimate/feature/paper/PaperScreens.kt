package com.quantforge.ultimate.feature.paper

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import com.quantforge.ultimate.core.theme.Qf
import com.quantforge.ultimate.core.ui.ActionRow
import com.quantforge.ultimate.core.ui.ChipSelector
import com.quantforge.ultimate.core.ui.ConfirmDialog
import com.quantforge.ultimate.core.ui.Dropdown
import com.quantforge.ultimate.core.ui.KeyValue
import com.quantforge.ultimate.core.ui.LineChart
import com.quantforge.ultimate.core.ui.MetricRow
import com.quantforge.ultimate.core.ui.MetricTile
import com.quantforge.ultimate.core.ui.NumberField
import com.quantforge.ultimate.core.ui.QfCard
import com.quantforge.ultimate.core.ui.SectionTitle
import com.quantforge.ultimate.core.ui.Series
import com.quantforge.ultimate.core.ui.SmallButton
import com.quantforge.ultimate.core.ui.StateScreen
import com.quantforge.ultimate.core.ui.StatusPill
import com.quantforge.ultimate.core.ui.pnlColor
import com.quantforge.ultimate.core.ui.statusColor
import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.bool
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.objects
import com.quantforge.ultimate.core.util.points
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.Fetched
import com.quantforge.ultimate.data.jsonOf
import com.quantforge.ultimate.feature.research.SYMBOLS
import com.quantforge.ultimate.navigation.LocalNav
import com.quantforge.ultimate.navigation.RefreshOn
import com.quantforge.ultimate.navigation.rememberScreenVm
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

@Composable
fun PaperScreen() {
    val vm = rememberScreenVm("paper_accounts") { it.accounts() }
    RefreshOn(vm, "paper", "risk")
    val state by vm.state.collectAsState()
    val nav = LocalNav.current
    var create by remember { mutableStateOf(false) }
    StateScreen(state, onRefresh = { vm.refresh() }, isEmpty = { it.arr("accounts").isEmpty() },
        emptyMessage = "Sanal hesap yok. Bir paper hesabı oluşturun.",
        emptyAction = { Button(onClick = { create = true }, modifier = Modifier.testTag("create_account")) { Text("Hesap oluştur") } }) { d ->
        item {
            ActionRow {
                Text("Mod: ${d.str("mode")} – gerçek emir gönderilmez", style = MaterialTheme.typography.bodySmall, color = Qf.colors.gold, modifier = Modifier.weight(1f))
                SmallButton("Yeni hesap", { create = true })
            }
        }
        d.arr("accounts").objects().forEach { a ->
            item(key = a.str("id")) {
                QfCard(title = a.str("name"), subtitle = a.str("id"), onClick = { nav.navigate("paper_account/${a.str("id")}") },
                    action = { if (a.bool("auto_trade") == true) StatusPill("OTO", Qf.colors.info) }) {
                    MetricRow {
                        MetricTile("Equity", Fmt.money(a.dbl("equity")), Modifier.weight(1f))
                        MetricTile("Bakiye", Fmt.money(a.dbl("balance")), Modifier.weight(1f))
                    }
                    MetricRow {
                        MetricTile("Açık K/Z", Fmt.signedMoney(a.dbl("open_pnl")), Modifier.weight(1f), pnlColor(a.dbl("open_pnl")))
                        MetricTile("Gerçekleşen", Fmt.signedMoney(a.dbl("realized_pnl")), Modifier.weight(1f), pnlColor(a.dbl("realized_pnl")))
                        MetricTile("Getiri", Fmt.signedPct(a.dbl("return_pct")), Modifier.weight(1f), pnlColor(a.dbl("return_pct")))
                    }
                    KeyValue("Açık pozisyon / kapanan işlem", "${a.int("open_positions")} / ${a.int("closed_trades")}")
                    if (a.arr("stale_prices").isNotEmpty()) Text("Fiyat verisi yok: ${a.arr("stale_prices")}", color = Qf.colors.warning, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
    if (create) CreateAccountDialog(onDismiss = { create = false }) { name, bal, auto, ids ->
        vm.act("Hesap oluşturuldu", { r -> r.createAccount(name, bal, ids, auto) })
    }
}

@Composable
fun CreateAccountDialog(onDismiss: () -> Unit, onCreate: (String, Double, Boolean, List<String>) -> Unit) {
    val vm = rememberScreenVm("strategies_for_account") { it.strategies("validated,paper,demo") }
    val state by vm.state.collectAsState()
    var name by remember { mutableStateOf("Ana paper hesap") }
    var bal by remember { mutableStateOf("10000") }
    var auto by remember { mutableStateOf(false) }
    val ids = remember { mutableStateListOf<String>() }
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Yeni paper hesap") }, text = {
        Column {
            OutlinedTextField(name, { name = it }, label = { Text("Ad") }, modifier = Modifier.fillMaxWidth())
            NumberField("Başlangıç sermayesi", bal, { bal = it }, Modifier.fillMaxWidth(), "$")
            Row(verticalAlignment = Alignment.CenterVertically) { Text("Otomatik işlem (adaptif seçim)", Modifier.weight(1f)); Switch(auto, { auto = it }) }
            val list = (state as? com.quantforge.ultimate.domain.UiState.Ready)?.data?.arr("strategies")?.objects().orEmpty()
            if (list.isEmpty()) Text("Doğrulanmış strateji yok; otomatik işlem sinyal üretmez.", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
            list.take(8).forEach { s ->
                val id = s.str("id") ?: return@forEach
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(id in ids, { if (it) ids.add(id) else ids.remove(id) })
                    Text(s.str("name") ?: id, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }, confirmButton = {
        TextButton(onClick = { onCreate(name, bal.toDoubleOrNull() ?: 10000.0, auto, ids.toList()); onDismiss() }) { Text("Oluştur") }
    }, dismissButton = { TextButton(onClick = onDismiss) { Text("Vazgeç") } })
}

@Composable
fun PaperAccountScreen(id: String) {
    var tab by remember { mutableStateOf("open") }
    val vm = rememberScreenVm("account_$id") { r ->
        val a = r.account(id); val eq = r.equity(id)
        val pos = r.positions(id, "open"); val closed = r.positions(id, "closed"); val ord = r.orders(id)
        Fetched(JsonObject(mapOf("account" to a.data, "equity" to (eq.data["points"] ?: JsonArray(emptyList())),
            "open" to (pos.data["positions"] ?: JsonArray(emptyList())), "closed" to (closed.data["positions"] ?: JsonArray(emptyList())),
            "orders" to (ord.data["orders"] ?: JsonArray(emptyList())))), a.updatedAt, a.fromCache, a.error)
    }
    RefreshOn(vm, "paper", "risk")
    val state by vm.state.collectAsState()
    var ticket by remember { mutableStateOf(false) }
    var closeId by remember { mutableStateOf<String?>(null) }
    StateScreen(state, onRefresh = { vm.refresh() }) { d ->
        val a = d.obj("account")
        item {
            QfCard(title = a.str("name"), subtitle = a.str("pricing_note")) {
                MetricRow {
                    MetricTile("Equity", Fmt.money(a.dbl("equity")), Modifier.weight(1f))
                    MetricTile("Bakiye", Fmt.money(a.dbl("balance")), Modifier.weight(1f))
                    MetricTile("Serbest marjin", Fmt.money(a.dbl("free_margin")), Modifier.weight(1f))
                }
                MetricRow {
                    MetricTile("Açık K/Z", Fmt.signedMoney(a.dbl("open_pnl")), Modifier.weight(1f), pnlColor(a.dbl("open_pnl")))
                    MetricTile("Gerçekleşen K/Z", Fmt.signedMoney(a.dbl("realized_pnl")), Modifier.weight(1f), pnlColor(a.dbl("realized_pnl")))
                    MetricTile("Kullanılan marjin", Fmt.money(a.dbl("margin_used")), Modifier.weight(1f))
                }
                LineChart(listOf(Series("equity", d.arr("equity").points())), height = 140.androidDp, yFormat = { Fmt.money(it) })
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Otomatik işlem", Modifier.weight(1f))
                    Switch(a.bool("auto_trade") == true, { v -> vm.act(if (v) "Otomatik işlem açık" else "Otomatik işlem kapalı",
                        { r -> r.updateAccount(id, jsonOf("auto_trade" to v)) }) })
                }
                ActionRow {
                    Button(onClick = { ticket = true }, modifier = Modifier.testTag("new_order")) { Text("Yeni emir") }
                    SmallButton("Bekleyenleri işle", { vm.act("İşlendi", { r -> r.processAccount(id) }) })
                }
            }
        }
        item { ChipSelector(listOf("open" to "Açık pozisyonlar", "orders" to "Emirler", "closed" to "İşlem geçmişi"), tab, { tab = it }) }
        when (tab) {
            "open" -> {
                val list = d.arr("open").objects()
                if (list.isEmpty()) item { Text("Açık pozisyon yok", color = Qf.colors.muted) }
                list.forEach { p -> item {
                    QfCard(title = "${p.str("symbol")} · ${p.str("side")} ${p.dbl("quantity")} lot", subtitle = "Giriş ${Fmt.price(p.dbl("entry_price"))} · ${Fmt.dateTime(p.dbl("opened_at"))}",
                        action = { Text(Fmt.signedMoney(p.dbl("unrealized_pnl")), color = pnlColor(p.dbl("unrealized_pnl"))) }) {
                        KeyValue("Stop / hedef", "${Fmt.price(p.dbl("stop_loss"))} / ${Fmt.price(p.dbl("take_profit"))}")
                        KeyValue("Risk / marjin", "${Fmt.money(p.dbl("risk_amount"))} / ${Fmt.money(p.dbl("margin"))}")
                        KeyValue("Son fiyat", Fmt.price(p.dbl("last_mark_price")))
                        p.str("strategy_id")?.let { KeyValue("Strateji / rejim", "$it · ${Fmt.regime(p.str("regime_at_entry"))}") }
                        SmallButton("Piyasadan kapat", { closeId = p.str("id") })
                    }
                } }
            }
            "orders" -> d.arr("orders").objects().forEach { o -> item {
                QfCard(title = "${o.str("symbol")} ${o.str("side")} ${o.str("order_type")} ${o.dbl("quantity")}", subtitle = Fmt.dateTime(o.dbl("created_at")),
                    action = { StatusPill(Fmt.status(o.str("status")), statusColor(o.str("status"))) }) {
                    o.dbl("fill_price")?.let { KeyValue("Dolum", Fmt.price(it)) }
                    o.dbl("limit_price")?.let { KeyValue("Limit", Fmt.price(it)) }
                    o.dbl("stop_price")?.let { KeyValue("Stop emri", Fmt.price(it)) }
                    o.str("reason")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted) }
                    if (o.str("status") == "pending") SmallButton("İptal", { vm.act("Emir iptal edildi", { r -> r.cancelOrder(o.str("id") ?: "") }) })
                }
            } }
            else -> d.arr("closed").objects().forEach { p -> item {
                KeyValue("${Fmt.dateTime(p.dbl("closed_at"))} ${p.str("symbol")} ${p.str("side")} · ${p.str("exit_reason")}",
                    Fmt.signedMoney(p.dbl("realized_pnl")), pnlColor(p.dbl("realized_pnl")))
            } }
        }
    }
    closeId?.let { pid -> ConfirmDialog("Pozisyonu kapat", "Son kapanmış mum fiyatından spread ve slippage ile kapatılacak.",
        onConfirm = { vm.act("Pozisyon kapatıldı", { r -> r.closePosition(pid) }) }, onDismiss = { closeId = null }) }
    if (ticket) OrderTicket(id, onDismiss = { ticket = false }) { body -> vm.act(null, { r -> r.placeOrder(body) }, { res ->
        val o = (res as? JsonObject).obj("order")
        vm.say(if (o.str("status") == "rejected") "Risk motoru reddetti: ${o.str("reason")}" else "Emir: ${Fmt.status(o.str("status"))}")
    }) }
}

@Composable
private fun OrderTicket(accountId: String, onDismiss: () -> Unit, onSubmit: (JsonObject) -> Unit) {
    var symbol by remember { mutableStateOf("XAUUSD") }
    var side by remember { mutableStateOf("buy") }
    var type by remember { mutableStateOf("market") }
    var sl by remember { mutableStateOf("") }
    var tp by remember { mutableStateOf("") }
    var price by remember { mutableStateOf("") }
    var qty by remember { mutableStateOf("") }
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Paper emir") }, text = {
        Column {
            Dropdown("Sembol", SYMBOLS.map { it to it }, symbol, { symbol = it })
            ChipSelector(listOf("buy" to "Al", "sell" to "Sat"), side, { side = it })
            ChipSelector(listOf("market" to "Piyasa", "limit" to "Limit", "stop" to "Stop"), type, { type = it })
            if (type != "market") NumberField(if (type == "limit") "Limit fiyatı" else "Stop fiyatı", price, { price = it }, Modifier.fillMaxWidth())
            NumberField("Stop-loss (zorunlu)", sl, { sl = it }, Modifier.fillMaxWidth())
            NumberField("Take-profit", tp, { tp = it }, Modifier.fillMaxWidth())
            NumberField("Lot (boş = risk bazlı)", qty, { qty = it }, Modifier.fillMaxWidth())
            Text("Boyut boş bırakılırsa risk motoru limitine göre hesaplanır.", style = MaterialTheme.typography.bodySmall, color = Qf.colors.muted)
        }
    }, confirmButton = {
        TextButton(enabled = sl.toDoubleOrNull() != null, onClick = {
            onSubmit(jsonOf("account_id" to accountId, "symbol" to symbol, "side" to side, "order_type" to type,
                "stop_loss" to sl.toDoubleOrNull(), "take_profit" to tp.toDoubleOrNull(), "quantity" to qty.toDoubleOrNull(),
                "limit_price" to if (type == "limit") price.toDoubleOrNull() else null,
                "stop_price" to if (type == "stop") price.toDoubleOrNull() else null))
            onDismiss()
        }) { Text("Gönder") }
    }, dismissButton = { TextButton(onClick = onDismiss) { Text("Vazgeç") } })
}

private val Int.androidDp get() = androidx.compose.ui.unit.Dp(this.toFloat())
