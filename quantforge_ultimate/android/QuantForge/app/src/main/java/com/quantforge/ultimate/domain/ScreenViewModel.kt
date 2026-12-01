package com.quantforge.ultimate.domain

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.quantforge.ultimate.data.Fetched
import com.quantforge.ultimate.data.Repository
import com.quantforge.ultimate.data.remote.ApiClient
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

sealed interface UiState {
    data object Loading : UiState
    /** [fromCache] = backend unreachable; [warning] explains why. */
    data class Ready(val data: JsonObject, val updatedAt: Long, val fromCache: Boolean, val warning: String?) : UiState
    data class Failed(val message: String, val code: Int) : UiState
}

/**
 * One ViewModel type serves every screen: it owns the loading/error/empty/data lifecycle for one
 * backend read plus user actions (POST/PUT) with result messages. Screens differ only in the loader.
 */
class ScreenViewModel(private val repo: Repository) : ViewModel() {
    private val _state = MutableStateFlow<UiState>(UiState.Loading)
    val state: StateFlow<UiState> = _state
    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val messages: SharedFlow<String> = _messages
    private val _busy = MutableStateFlow(false)
    val busy: StateFlow<Boolean> = _busy
    private var loader: (suspend (Repository) -> Fetched)? = null
    private var loadJob: Job? = null

    fun bind(loader: suspend (Repository) -> Fetched) {
        if (this.loader != null) return
        this.loader = loader
        refresh()
    }

    fun refresh(silent: Boolean = false) {
        val l = loader ?: return
        loadJob?.cancel()
        loadJob = viewModelScope.launch {
            if (!silent && _state.value !is UiState.Ready) _state.value = UiState.Loading
            _state.value = try {
                val f = l(repo)
                UiState.Ready(f.data, f.updatedAt, f.fromCache, f.error)
            } catch (t: Throwable) {
                if (t is kotlinx.coroutines.CancellationException) throw t
                val e = ApiClient.describe(t)
                UiState.Failed(e.message, e.code)
            }
        }
    }

    /** Runs a write action; shows [success] (or the backend's error) and refreshes the screen. */
    fun act(success: String? = null, block: suspend (Repository) -> Any?, after: (Any?) -> Unit = {}) {
        viewModelScope.launch {
            _busy.value = true
            try {
                val r = block(repo)
                success?.let { _messages.emit(it) }
                after(r)
                refresh(silent = true)
            } catch (t: Throwable) {
                if (t is kotlinx.coroutines.CancellationException) throw t
                _messages.emit(ApiClient.describe(t).message)
            } finally {
                _busy.value = false
            }
        }
    }

    fun say(message: String) { _messages.tryEmit(message) }

    class Factory(private val repo: Repository) : ViewModelProvider.Factory {
        @Suppress("UNCHECKED_CAST")
        override fun <T : ViewModel> create(modelClass: Class<T>): T = ScreenViewModel(repo) as T
    }
}
