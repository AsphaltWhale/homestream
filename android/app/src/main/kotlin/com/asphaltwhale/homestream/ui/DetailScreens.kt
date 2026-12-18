package com.asphaltwhale.homestream.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Radio
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.asphaltwhale.homestream.net.Album
import com.asphaltwhale.homestream.net.AlbumDetail
import com.asphaltwhale.homestream.net.Api
import com.asphaltwhale.homestream.net.PlaylistDetail
import com.asphaltwhale.homestream.net.Track
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AlbumScreen(albumId: Int, title: String) {
    var detail by remember { mutableStateOf<AlbumDetail?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var pickerTrackId by remember { mutableStateOf<Int?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(albumId, reloadKey) {
        try {
            detail = withContext(Dispatchers.IO) { Api.album(albumId) }
            error = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "Ошибка загрузки"
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(detail?.title ?: title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    IconButton(onClick = { UiState.pop() }) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Назад")
                    }
                },
            )
        },
    ) { padding ->
        val d = detail
        when {
            error != null && d == null -> ErrorState(error!!, Modifier.padding(padding)) { error = null; reloadKey++ }
            d == null -> LoadingState(Modifier.padding(padding))
            else -> {
                val tracks = d.tracks
                Column(Modifier.padding(padding)) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(16.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        val cover = tracks.firstOrNull { it.hasCover && it.coverUrl.isNotEmpty() }?.coverUrl
                        CoverArt(cover, Modifier.size(96.dp))
                        Spacer(Modifier.width(16.dp))
                        Column(Modifier.weight(1f)) {
                            Text(d.title, style = MaterialTheme.typography.titleLarge, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            d.artist?.let {
                                Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            // M9: доминирующий жанр альбома — по тегам его треков.
                            val genre = tracks.mapNotNull { it.genre }
                                .groupingBy { it.lowercase() }
                                .eachCount()
                                .maxByOrNull { it.value }
                                ?.key
                                ?.replaceFirstChar { it.uppercase() }
                            val meta = listOfNotNull(
                                d.year?.toString(),
                                trackCountLabel(tracks.size),
                                genre,
                            ).joinToString(" · ")
                            Text(meta, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Button(
                            onClick = { PlayerHolder.playQueue(tracks, 0) },
                            enabled = tracks.isNotEmpty(),
                            modifier = Modifier.weight(1f),
                        ) { Text("Играть") }
                        OutlinedButton(
                            onClick = { PlayerHolder.playQueue(tracks.shuffled(), 0) },
                            enabled = tracks.isNotEmpty(),
                            modifier = Modifier.weight(1f),
                        ) { Text("Вперемешку") }
                        OutlinedButton(
                            onClick = { launchRadio(scope, albumId = albumId) },
                            modifier = Modifier.weight(1f),
                        ) {
                            Icon(Icons.Default.Radio, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Радио")
                        }
                    }
                    if (tracks.isEmpty()) {
                        EmptyState("В альбоме нет треков", Modifier.fillMaxSize())
                    } else {
                        LazyColumn(Modifier.fillMaxSize()) {
                            itemsIndexed(tracks) { index, t ->
                                TrackRow(
                                    t,
                                    onPlay = { PlayerHolder.playQueue(tracks, index) },
                                    onAddToPlaylist = { pickerTrackId = t.id },
                                )
                            }
                        }
                    }
                }
            }
        }
    }
    if (pickerTrackId != null) {
        PlaylistPickerDialog(pickerTrackId!!, onDismiss = { pickerTrackId = null })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ArtistScreen(artistId: Int, name: String) {
    var data by remember { mutableStateOf<Pair<String, List<Album>>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(artistId, reloadKey) {
        try {
            data = withContext(Dispatchers.IO) { Api.artistAlbums(artistId) }
            error = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "Ошибка загрузки"
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    val n = data?.first?.ifEmpty { name } ?: name
                    Text(n, maxLines = 1, overflow = TextOverflow.Ellipsis)
                },
                navigationIcon = {
                    IconButton(onClick = { UiState.pop() }) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Назад")
                    }
                },
            )
        },
    ) { padding ->
        val d = data
        when {
            error != null && d == null -> ErrorState(error!!, Modifier.padding(padding)) { error = null; reloadKey++ }
            d == null -> LoadingState(Modifier.padding(padding))
            d.second.isEmpty() -> EmptyState("Альбомов нет", Modifier.padding(padding))
            else -> LazyColumn(
                Modifier
                    .padding(padding)
                    .fillMaxSize(),
                contentPadding = PaddingValues(vertical = 8.dp),
            ) {
                item {
                    // M9: радио от исполнителя (аналог кнопки на web ArtistView).
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 4.dp),
                    ) {
                        OutlinedButton(onClick = { launchRadio(scope, artistId = artistId) }) {
                            Icon(Icons.Default.Radio, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Радио исполнителя")
                        }
                    }
                }
                items(d.second) { album ->
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable { UiState.push(Screen.Album(album.id, album.title)) }
                            .padding(horizontal = 16.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        CoverArt(album.coverUrl, Modifier.size(64.dp))
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(album.title, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            val sub = listOfNotNull(album.year?.toString(), trackCountLabel(album.trackCount)).joinToString(" · ")
                            Text(sub, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Icon(
                            Icons.Default.ChevronRight,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PlaylistScreen(playlistId: Int, name: String) {
    var detail by remember { mutableStateOf<PlaylistDetail?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var confirmDelete by remember { mutableStateOf(false) }
    var pickerTrackId by remember { mutableStateOf<Int?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(playlistId, reloadKey) {
        try {
            detail = withContext(Dispatchers.IO) { Api.playlist(playlistId) }
            error = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "Ошибка загрузки"
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(detail?.name ?: name, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    IconButton(onClick = { UiState.pop() }) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Назад")
                    }
                },
                actions = {
                    IconButton(onClick = { confirmDelete = true }) {
                        Icon(Icons.Default.Delete, contentDescription = "Удалить плейлист")
                    }
                },
            )
        },
    ) { padding ->
        val d = detail
        when {
            error != null && d == null -> ErrorState(error!!, Modifier.padding(padding)) { error = null; reloadKey++ }
            d == null -> LoadingState(Modifier.padding(padding))
            else -> {
                val items = d.items
                Column(Modifier.padding(padding)) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(16.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Button(
                            onClick = { PlayerHolder.playQueue(items, 0) },
                            enabled = items.isNotEmpty(),
                            modifier = Modifier.weight(1f),
                        ) { Text("Играть") }
                        OutlinedButton(
                            onClick = { PlayerHolder.playQueue(items.shuffled(), 0) },
                            enabled = items.isNotEmpty(),
                            modifier = Modifier.weight(1f),
                        ) { Text("Вперемешку") }
                    }
                    if (items.isEmpty()) {
                        EmptyState("Плейлист пуст", Modifier.fillMaxSize())
                    } else {
                        LazyColumn(Modifier.fillMaxSize()) {
                            itemsIndexed(items) { index, t ->
                                TrackRow(
                                    t,
                                    onPlay = { PlayerHolder.playQueue(items, index) },
                                    onAddToPlaylist = { pickerTrackId = t.id },
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmDelete = false
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { Api.deletePlaylist(playlistId) }
                                UiState.toast("Плейлист удалён")
                                UiState.pop()
                            } catch (_: Exception) {
                                UiState.toast("Не удалось удалить плейлист")
                            }
                        }
                    },
                ) { Text("Удалить", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = false }) { Text("Отмена") }
            },
            title = { Text("Удалить плейлист?") },
            text = { Text("«${detail?.name ?: name}» будет удалён безвозвратно.") },
        )
    }
    if (pickerTrackId != null) {
        PlaylistPickerDialog(pickerTrackId!!, onDismiss = { pickerTrackId = null })
    }
}