package com.asphaltwhale.homestream.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CalendarMonth
import androidx.compose.material.icons.filled.Category
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.FiberNew
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Logout
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.QueueMusic
import androidx.compose.material.icons.filled.Shuffle
import androidx.compose.material.icons.filled.Whatshot
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.asphaltwhale.homestream.net.Album
import com.asphaltwhale.homestream.net.Api
import com.asphaltwhale.homestream.net.Artist
import com.asphaltwhale.homestream.net.Decade
import com.asphaltwhale.homestream.net.Genre
import com.asphaltwhale.homestream.net.PlaylistSummary
import com.asphaltwhale.homestream.net.Track
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun HomeScreen() {
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(start = 16.dp, end = 8.dp, top = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "Homestream",
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.weight(1f),
            )
            if (Session.username.isNotEmpty()) {
                Text(
                    Session.username,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.width(4.dp))
            }
            IconButton(onClick = { Session.onLogout() }) {
                Icon(Icons.Default.Logout, contentDescription = "Выйти")
            }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (UiState.tab) {
                Tab.TRACKS -> TracksTab()
                Tab.BROWSE -> BrowseTab()
                Tab.ALBUMS -> AlbumsTab()
                Tab.ARTISTS -> ArtistsTab()
                Tab.PLAYLISTS -> PlaylistsTab()
            }
        }
    }
}

@Composable
private fun TracksTab() {
    var search by rememberSaveable { mutableStateOf("") }
    var loaded by remember { mutableStateOf<List<Track>?>(null) }
    var total by remember { mutableStateOf(0) }
    var error by remember { mutableStateOf<String?>(null) }
    var loadingMore by remember { mutableStateOf(false) }
    var pickerTrackId by remember { mutableStateOf<Int?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var gen by remember { mutableStateOf(0) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(search, reloadKey) {
        val myGen = ++gen
        delay(300) // debounce ввода
        try {
            val res = withContext(Dispatchers.IO) { Api.tracks(search.ifBlank { null }) }
            if (myGen == gen) {
                total = res.first
                loaded = res.second
                error = null
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (myGen == gen) {
                error = if (e is Api.ApiError) "Сервер вернул ошибку ${e.status}"
                else e.message ?: "Ошибка загрузки"
            }
        }
    }

    Column(Modifier.fillMaxSize()) {
        SearchField(search, { search = it })
        val list = loaded
        when {
            error != null && list == null -> ErrorState(error!!, onRetry = { error = null; reloadKey++ })
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState(if (search.isBlank()) "Библиотека пуста" else "Ничего не найдено")
            else -> LazyColumn(Modifier.fillMaxSize()) {
                itemsIndexed(list) { index, track ->
                    TrackRow(
                        track,
                        onPlay = { PlayerHolder.playQueue(list, index) },
                        onAddToPlaylist = { pickerTrackId = track.id },
                    )
                }
                if (list.size < total) {
                    item {
                        TextButton(
                            onClick = {
                                if (loadingMore) return@TextButton
                                loadingMore = true
                                scope.launch {
                                    try {
                                        val res = withContext(Dispatchers.IO) {
                                            Api.tracks(search.ifBlank { null }, limit = 300, offset = list.size)
                                        }
                                        loaded = list + res.second
                                        total = res.first
                                    } catch (_: Exception) {
                                        UiState.toast("Не удалось загрузить ещё")
                                    }
                                    loadingMore = false
                                }
                            },
                            modifier = Modifier.fillMaxWidth(),
                            enabled = !loadingMore,
                        ) {
                            Text(if (loadingMore) "Загрузка…" else "Показать ещё (${total - list.size})")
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

@Composable
private fun AlbumsTab() {
    var albums by remember { mutableStateOf<List<Album>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }

    LaunchedEffect(reloadKey) {
        try {
            albums = withContext(Dispatchers.IO) { Api.albums(null).second }
            error = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "Ошибка загрузки"
        }
    }

    val list = albums
    when {
        error != null && list == null -> ErrorState(error!!, onRetry = { error = null; reloadKey++ })
        list == null -> LoadingState()
        list.isEmpty() -> EmptyState("Альбомов пока нет")
        else -> LazyVerticalGrid(
            columns = GridCells.Fixed(2),
            contentPadding = PaddingValues(12.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            items(list) { album ->
                Column(
                    Modifier
                        .clickable { UiState.push(Screen.Album(album.id, album.title)) }
                        .padding(4.dp),
                ) {
                    CoverArt(album.coverUrl, Modifier.fillMaxWidth().aspectRatio(1f), RoundedCornerShape(8.dp))
                    Spacer(Modifier.height(6.dp))
                    Text(
                        album.title,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.titleSmall,
                    )
                    val sub = listOfNotNull(album.artist, album.year?.toString()).joinToString(" · ")
                    if (sub.isNotEmpty()) {
                        Text(
                            sub,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun ArtistsTab() {
    var artists by remember { mutableStateOf<List<Artist>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }

    LaunchedEffect(reloadKey) {
        try {
            artists = withContext(Dispatchers.IO) { Api.artists(null).second }
            error = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "Ошибка загрузки"
        }
    }

    val list = artists
    when {
        error != null && list == null -> ErrorState(error!!, onRetry = { error = null; reloadKey++ })
        list == null -> LoadingState()
        list.isEmpty() -> EmptyState("Исполнителей пока нет")
        else -> LazyColumn(Modifier.fillMaxSize()) {
            items(list) { a ->
                Row(
                    Modifier
                        .fillMaxWidth()
                        .clickable { UiState.push(Screen.Artist(a.id, a.name)) }
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        Modifier
                            .size(48.dp)
                            .clip(CircleShape)
                            .background(MaterialTheme.colorScheme.surfaceVariant),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            Icons.Default.Person,
                            contentDescription = null,
                            modifier = Modifier.size(24.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Spacer(Modifier.width(12.dp))
                    Text(a.name, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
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

@Composable
private fun PlaylistsTab() {
    var playlists by remember { mutableStateOf<List<PlaylistSummary>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var showCreate by remember { mutableStateOf(false) }
    var newName by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    LaunchedEffect(reloadKey) {
        try {
            playlists = withContext(Dispatchers.IO) { Api.playlists() }
            error = null
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message ?: "Ошибка загрузки"
        }
    }

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "Мои плейлисты",
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = { showCreate = true }) {
                Icon(Icons.Default.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(4.dp))
                Text("Создать")
            }
        }
        val list = playlists
        when {
            error != null && list == null -> ErrorState(error!!, onRetry = { error = null; reloadKey++ })
            list == null -> LoadingState()
            list.isEmpty() -> EmptyState("Плейлистов пока нет")
            else -> LazyColumn(Modifier.fillMaxSize()) {
                items(list) { pl ->
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable { UiState.push(Screen.Playlist(pl.id, pl.name)) }
                            .padding(horizontal = 16.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            Modifier
                                .size(48.dp)
                                .clip(RoundedCornerShape(6.dp))
                                .background(MaterialTheme.colorScheme.surfaceVariant),
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                Icons.Default.QueueMusic,
                                contentDescription = null,
                                modifier = Modifier.size(24.dp),
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(pl.name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(
                                trackCountLabel(pl.trackCount),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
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

    if (showCreate) {
        AlertDialog(
            onDismissRequest = { showCreate = false },
            confirmButton = {
                TextButton(
                    onClick = {
                        val n = newName.trim()
                        if (n.isEmpty()) return@TextButton
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { Api.createPlaylist(n) }
                                UiState.toast("Плейлист «$n» создан")
                                newName = ""
                                showCreate = false
                                reloadKey++
                            } catch (_: Exception) {
                                UiState.toast("Не удалось создать плейлист")
                            }
                        }
                    },
                ) { Text("Создать") }
            },
            dismissButton = {
                TextButton(onClick = { showCreate = false }) { Text("Отмена") }
            },
            title = { Text("Новый плейлист") },
            text = {
                OutlinedTextField(
                    value = newName,
                    onValueChange = { newName = it },
                    label = { Text("Название") },
                    singleLine = true,
                )
            },
        )
    }
}

// ---- M9: вкладка «Обзор» — умные подборки (/api/smart) ----

private data class SmartEntry(
    val kind: String,
    val title: String,
    val sub: String,
    val icon: ImageVector,
)

@Composable
private fun BrowseTab() {
    var genrePicker by remember { mutableStateOf(false) }
    var decadePicker by remember { mutableStateOf(false) }
    // Подзаголовки — паритет с web SmartView.
    val entries = listOf(
        SmartEntry("recent", "Недавно играли", "Последнее из вашей истории прослушивания", Icons.Default.History),
        SmartEntry("frequent", "Часто играемое", "Самое играемое за период", Icons.Default.Whatshot),
        SmartEntry("new", "Новинки", "Недавно добавленные в библиотеку", Icons.Default.FiberNew),
        SmartEntry("random", "Случайные треки", "Случайная выборка из библиотеки", Icons.Default.Shuffle),
        SmartEntry("genre", "По жанру", "Все треки выбранного жанра", Icons.Default.Category),
        SmartEntry("decade", "По десятилетию", "Треки альбомов выбранного десятилетия", Icons.Default.CalendarMonth),
    )

    Column(Modifier.fillMaxSize()) {
        Text(
            "Умные подборки",
            style = MaterialTheme.typography.titleMedium,
            modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 10.dp, bottom = 2.dp),
        )
        LazyColumn(Modifier.fillMaxSize()) {
            items(entries) { e ->
                Row(
                    Modifier
                        .fillMaxWidth()
                        .clickable {
                            when (e.kind) {
                                "genre" -> genrePicker = true
                                "decade" -> decadePicker = true
                                else -> UiState.push(Screen.Smart(e.kind))
                            }
                        }
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        Modifier
                            .size(40.dp)
                            .clip(RoundedCornerShape(8.dp))
                            .background(MaterialTheme.colorScheme.surfaceVariant),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            e.icon,
                            contentDescription = null,
                            modifier = Modifier.size(22.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(e.title, style = MaterialTheme.typography.bodyLarge)
                        Text(
                            e.sub,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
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

    if (genrePicker) {
        GenrePickerDialog(onDismiss = { genrePicker = false })
    }
    if (decadePicker) {
        DecadePickerDialog(onDismiss = { decadePicker = false })
    }
}

@Composable
private fun GenrePickerDialog(onDismiss: () -> Unit) {
    var genres by remember { mutableStateOf<List<Genre>?>(null) }
    LaunchedEffect(Unit) {
        genres = try {
            withContext(Dispatchers.IO) { Api.smartGenres() }
        } catch (_: Exception) {
            emptyList()
        }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Закрыть") } },
        title = { Text("Жанры") },
        text = {
            val list = genres
            when {
                list == null -> LinearProgressIndicator(Modifier.fillMaxWidth())
                list.isEmpty() -> Text(
                    "В библиотеке пока нет жанров",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                else -> LazyColumn(Modifier.heightIn(max = 320.dp)) {
                    items(list) { g ->
                        TextButton(
                            onClick = {
                                onDismiss()
                                UiState.push(Screen.Smart("genre", genre = g.name))
                            },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                                Text(
                                    g.name.replaceFirstChar { it.uppercase() },
                                    modifier = Modifier.weight(1f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Text(
                                    trackCountLabel(g.count),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
        },
    )
}

@Composable
private fun DecadePickerDialog(onDismiss: () -> Unit) {
    var decades by remember { mutableStateOf<List<Decade>?>(null) }
    LaunchedEffect(Unit) {
        decades = try {
            withContext(Dispatchers.IO) { Api.smartDecades() }
        } catch (_: Exception) {
            emptyList()
        }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Закрыть") } },
        title = { Text("Десятилетия") },
        text = {
            val list = decades
            when {
                list == null -> LinearProgressIndicator(Modifier.fillMaxWidth())
                list.isEmpty() -> Text(
                    "Альбомов без года в библиотеке нет — и десятилетий тоже",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                else -> LazyColumn(Modifier.heightIn(max = 320.dp)) {
                    items(list) { d ->
                        TextButton(
                            onClick = {
                                onDismiss()
                                UiState.push(Screen.Smart("decade", decade = d.decade))
                            },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                                Text(
                                    "${d.decade}-е",
                                    modifier = Modifier.weight(1f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Text(
                                    trackCountLabel(d.count),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
        },
    )
}