package com.asphaltwhale.homestream

import android.Manifest
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Album
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.Logout
import androidx.compose.material.icons.filled.MusicNote
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.QueueMusic
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.core.content.ContextCompat
import androidx.activity.compose.BackHandler
import com.asphaltwhale.homestream.net.Prefs
import com.asphaltwhale.homestream.player.PlaybackService
import com.asphaltwhale.homestream.ui.AlbumScreen
import com.asphaltwhale.homestream.ui.ArtistScreen
import com.asphaltwhale.homestream.ui.HomeScreen
import com.asphaltwhale.homestream.ui.LoginScreen
import com.asphaltwhale.homestream.ui.MiniPlayerBar
import com.asphaltwhale.homestream.ui.NowPlayingSheet
import com.asphaltwhale.homestream.ui.PlaylistScreen
import com.asphaltwhale.homestream.ui.PlayerHolder
import com.asphaltwhale.homestream.ui.Screen
import com.asphaltwhale.homestream.ui.Session
import com.asphaltwhale.homestream.ui.SmartScreen
import com.asphaltwhale.homestream.ui.Tab
import com.asphaltwhale.homestream.ui.UiState
import kotlinx.coroutines.delay

class MainActivity : ComponentActivity() {

    private var bound = false

    private val conn = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, svc: IBinder?) {
            // Инстанс сервиса уже опубликован в PlaybackService.onCreate (PlayerHolder.svc = this);
            // у MediaSessionService onBind занят стаб-биндером, кастить нечего.
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            PlayerHolder.svc = null
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Prefs.init(this)
        Session.init()
        enableEdgeToEdge()
        bindService(Intent(this, PlaybackService::class.java), conn, Context.BIND_AUTO_CREATE)
        bound = true
        requestNotificationPermission()

        setContent {
            com.asphaltwhale.homestream.ui.HomestreamTheme {
                AppRoot()
            }
        }
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(
                this, Manifest.permission.POST_NOTIFICATIONS
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
    }

    override fun onDestroy() {
        if (bound) {
            unbindService(conn)
            bound = false
        }
        super.onDestroy()
    }
}

@Composable
fun AppRoot() {
    val snackbarHostState = remember { SnackbarHostState() }
    LaunchedEffect(UiState.snackbar) {
        UiState.snackbar?.let {
            snackbarHostState.showSnackbar(it)
            UiState.snackbar = null
        }
    }

    if (!Session.authed) {
        LoginScreen()
        return
    }

    val stack = UiState.stack
    BackHandler(stack.size > 1) { stack.removeLast() }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        bottomBar = {
            Column {
                if (PlayerHolder.hasQueue()) {
                    MiniPlayerBar(onExpand = { UiState.showNowPlaying = true })
                }
                if (stack.last() is Screen.Home) {
                    NavigationBar {
                        Tab.entries.forEach { t ->
                            NavigationBarItem(
                                selected = UiState.tab == t,
                                onClick = { UiState.tab = t },
                                icon = { Icon(tabIcon(t), contentDescription = t.label) },
                                label = { Text(t.label) },
                            )
                        }
                    }
                }
            }
        },
    ) { padding ->
        Box(Modifier.padding(padding)) {
            when (val top = stack.last()) {
                Screen.Home -> HomeScreen()
                is Screen.Album -> AlbumScreen(top.id, top.title)
                is Screen.Artist -> ArtistScreen(top.id, top.name)
                is Screen.Playlist -> PlaylistScreen(top.id, top.name)
                is Screen.Smart -> SmartScreen(top.kind, top.genre, top.decade)
            }
            if (UiState.showNowPlaying && PlayerHolder.hasQueue()) {
                NowPlayingSheet(onDismiss = { UiState.showNowPlaying = false })
            }
        }
    }
}

private fun tabIcon(tab: Tab): ImageVector = when (tab) {
    Tab.TRACKS -> Icons.Default.MusicNote
    Tab.BROWSE -> Icons.Default.Explore
    Tab.ALBUMS -> Icons.Default.Album
    Tab.ARTISTS -> Icons.Default.Person
    Tab.PLAYLISTS -> Icons.Default.QueueMusic
}