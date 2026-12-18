package com.asphaltwhale.homestream.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.asphaltwhale.homestream.net.Api
import com.asphaltwhale.homestream.net.Track
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Заголовок умной подборки — паритет с web SmartView. */
internal fun smartTitle(kind: String, genre: String?, decade: Int?): String = when (kind) {
    "recent" -> "Недавно играли"
    "frequent" -> "Часто играемое"
    "new" -> "Новинки"
    "random" -> "Случайные треки"
    "genre" -> genre?.let { "Жанр: ${it.replaceFirstChar { c -> c.uppercase() }}" } ?: "По жанру"
    "decade" -> decade?.let { "$it-е" } ?: "По десятилетию"
    else -> "Умная подборка"
}

internal fun smartSubtitle(kind: String): String = when (kind) {
    "recent" -> "Последнее из вашей истории прослушивания"
    "frequent" -> "Самое играемое за период"
    "new" -> "Недавно добавленные в библиотеку"
    "random" -> "Случайная выборка из библиотеки"
    "genre" -> "Все треки выбранного жанра"
    "decade" -> "Треки альбомов выбранного десятилетия"
    else -> ""
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SmartScreen(kind: String, genre: String?, decade: Int?) {
    var tracks by remember { mutableStateOf<List<Track>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var pickerTrackId by remember { mutableStateOf<Int?>(null) }

    LaunchedEffect(kind, genre, decade, reloadKey) {
        try {
            tracks = withContext(Dispatchers.IO) { Api.smartTracks(kind, genre, decade) }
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
                title = { Text(smartTitle(kind, genre, decade), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    IconButton(onClick = { UiState.pop() }) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Назад")
                    }
                },
                actions = {
                    // «Случайные треки» осмысленно обновляются новым запросом к серверу.
                    if (kind == "random") {
                        IconButton(onClick = { tracks = null; reloadKey++ }) {
                            Icon(Icons.Default.Refresh, contentDescription = "Обновить выборку")
                        }
                    }
                },
            )
        },
    ) { padding ->
        val list = tracks
        when {
            error != null && list == null -> ErrorState(error!!, Modifier.padding(padding)) { error = null; reloadKey++ }
            list == null -> LoadingState(Modifier.padding(padding))
            else -> {
                Column(Modifier.padding(padding)) {
                    Text(
                        smartSubtitle(kind),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                    )
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Button(
                            onClick = { PlayerHolder.playQueue(list, 0) },
                            enabled = list.isNotEmpty(),
                            modifier = Modifier.weight(1f),
                        ) { Text("Играть") }
                        OutlinedButton(
                            onClick = { PlayerHolder.playQueue(list.shuffled(), 0) },
                            enabled = list.isNotEmpty(),
                            modifier = Modifier.weight(1f),
                        ) { Text("Вперемешку") }
                    }
                    if (list.isEmpty()) {
                        EmptyState(
                            when (kind) {
                                "recent", "frequent" -> "Истории прослушивания пока нет"
                                else -> "Ничего не найдено"
                            },
                            Modifier.fillMaxSize(),
                        )
                    } else {
                        LazyColumn(Modifier.fillMaxSize()) {
                            itemsIndexed(list) { index, t ->
                                TrackRow(
                                    t,
                                    onPlay = { PlayerHolder.playQueue(list, index) },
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