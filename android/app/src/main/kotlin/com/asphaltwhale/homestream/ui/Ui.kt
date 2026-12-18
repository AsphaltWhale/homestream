package com.asphaltwhale.homestream.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.asphaltwhale.homestream.net.Prefs
import com.asphaltwhale.homestream.net.Track
import com.asphaltwhale.homestream.player.PlaybackService

sealed interface Screen {
    data object Home : Screen
    data class Album(val id: Int, val title: String) : Screen
    data class Artist(val id: Int, val name: String) : Screen
    data class Playlist(val id: Int, val name: String) : Screen

    /** M9: умная подборка. kind = recent|frequent|new|random|genre|decade. */
    data class Smart(val kind: String, val genre: String? = null, val decade: Int? = null) : Screen
}

enum class Tab(val label: String) {
    TRACKS("Треки"),
    BROWSE("Обзор"),
    ALBUMS("Альбомы"),
    ARTISTS("Исполнители"),
    PLAYLISTS("Плейлисты"),
}

object UiState {
    val stack = mutableStateListOf<Screen>(Screen.Home)
    var tab by mutableStateOf(Tab.TRACKS)
    var snackbar by mutableStateOf<String?>(null)
    var showNowPlaying by mutableStateOf(false)

    fun toast(msg: String) {
        snackbar = msg
    }

    fun push(s: Screen) {
        stack.add(s)
    }

    fun pop() {
        if (stack.size > 1) stack.removeLast()
    }

    fun resetToHome() {
        stack.clear()
        stack.add(Screen.Home)
    }
}

object PlayerHolder {
    // Snapshot-state: сервис и очередь меняются асинхронно (bindService, playQueue),
    // обычный var не триггерит перерисовку Compose — мини-плеер не появлялся.
    var svc: PlaybackService? by mutableStateOf(null)
    var queueEmpty by mutableStateOf(true)

    fun hasQueue(): Boolean = !queueEmpty && svc?.hasQueue() == true

    fun playQueue(tracks: List<Track>, index: Int) {
        val s = svc
        if (s == null) {
            UiState.toast("Плеер не подключён")
            return
        }
        s.playQueue(tracks, index)
    }
}

object Session {
    var authed by mutableStateOf(false)
        private set
    var username by mutableStateOf("")
        private set

    fun init() {
        username = Prefs.username
        authed = Prefs.jwt.isNotEmpty() && Prefs.jwtExpiryMs > System.currentTimeMillis()
    }

    fun onLogin(user: String) {
        username = user
        authed = true
    }

    fun onLogout() {
        Prefs.clearAuth()
        authed = false
        username = ""
        PlayerHolder.svc?.clearQueue()
        UiState.resetToHome()
        UiState.tab = Tab.TRACKS
        UiState.showNowPlaying = false
    }
}