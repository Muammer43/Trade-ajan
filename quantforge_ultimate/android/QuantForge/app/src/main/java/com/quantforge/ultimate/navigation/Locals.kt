package com.quantforge.ultimate.navigation

import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavHostController
import com.quantforge.ultimate.AppContainer
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.Fetched
import com.quantforge.ultimate.data.Repository
import com.quantforge.ultimate.domain.ScreenViewModel
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.filter

val LocalContainer = staticCompositionLocalOf<AppContainer> { error("no container") }
val LocalNav = staticCompositionLocalOf<NavHostController> { error("no nav") }
val LocalSnackbar = staticCompositionLocalOf { SnackbarHostState() }

/** ViewModel bound to one backend read, with action messages routed to the global snackbar. */
@Composable
fun rememberScreenVm(key: String, loader: suspend (Repository) -> Fetched): ScreenViewModel {
    val container = LocalContainer.current
    val vm: ScreenViewModel = viewModel(key = key, factory = ScreenViewModel.Factory(container.repository))
    val snack = LocalSnackbar.current
    LaunchedEffect(vm) { vm.bind(loader) }
    LaunchedEffect(vm) { vm.messages.collect { snack.showSnackbar(it) } }
    return vm
}

/** Refresh silently when the backend pushes a matching WebSocket event (jobs, trades, research ...). */
@OptIn(FlowPreview::class)
@Composable
fun RefreshOn(vm: ScreenViewModel, vararg types: String) {
    val container = LocalContainer.current
    LaunchedEffect(vm) {
        container.realtime.events
            .filter { e -> types.isEmpty() || e.str("type") in types || e.str("category") in types }
            .debounce(800)
            .collect { vm.refresh(silent = true) }
    }
}
