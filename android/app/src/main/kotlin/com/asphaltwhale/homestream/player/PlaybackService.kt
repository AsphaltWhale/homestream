package com.asphaltwhale.homestream.player

import android.app.PendingIntent
import android.content.Intent
import android.net.Uri
import android.os.Binder
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import androidx.media3.common.AudioAttributes
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import com.asphaltwhale.homestream.MainActivity
import com.asphaltwhale.homestream.net.Api
import com.asphaltwhale.homestream.net.Prefs
import com.asphaltwhale.homestream.net.Track
import com.asphaltwhale.homestream.ui.PlayerHolder
import com.asphaltwhale.homestream.ui.UiState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray

/**
 * Фоновый сервис воспроизведения: ExoPlayer + MediaSession (уведомление и
 * media-кнопки беру на себя MediaSessionService/MediaNotificationManager).
 * Очередь, позиции и настройки переживают смерть процесса (Prefs).
 */
class PlaybackService : MediaSessionService() {

    private var exo: ExoPlayer? = null
    private var session: MediaSession? = null
    private var scope: CoroutineScope? = null
    private val handler = Handler(Looper.getMainLooper())

    private var queue: List<Track> = emptyList()
    private var queueById: Map<Int, Track> = emptyMap()
    private var lastResumeTrackId = -1
    private var skipResumeOnce = false

    private val posSaver = object : Runnable {
        override fun run() {
            saveCurrentPosition()
            if (exo?.isPlaying == true) handler.postDelayed(this, 5000)
        }
    }

    private var refreshRunnable: Runnable? = null

    private val playerListener = object : Player.Listener {
        override fun onIsPlayingChanged(isPlaying: Boolean) {
            if (isPlaying) {
                handler.removeCallbacks(posSaver)
                handler.postDelayed(posSaver, 5000)
            } else {
                saveCurrentPosition()
            }
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            val p = exo ?: return
            when (playbackState) {
                Player.STATE_READY -> applyResumePosition()
                Player.STATE_ENDED -> {
                    currentTrack()?.let { Prefs.clearPos(it.id) }
                    if (p.repeatMode == Player.REPEAT_MODE_OFF) p.pause()
                }
            }
        }

        override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
            lastResumeTrackId = -1
        }

        override fun onPlayerError(error: PlaybackException) {
            val p = exo ?: return
            val expired = Prefs.jwt.isNotEmpty() && Prefs.jwtExpiryMs in 1 until System.currentTimeMillis()
            if (expired) {
                // Токен истёк: обновляем и пересобираем очередь, а не скипаем трек.
                scope?.launch {
                    if (withContext(Dispatchers.IO) { Api.refreshNow() }) {
                        rebaseQueueToken()
                    } else {
                        UiState.toast("Сессия истекла — войдите заново")
                        p.pause()
                    }
                }
            } else {
                UiState.toast("Не удалось воспроизвести трек — переключаюсь на следующий")
                if (p.hasNextMediaItem()) p.seekToNextMediaItem() else p.pause()
            }
        }
    }

    inner class LocalBinder : Binder() {
        fun getService(): PlaybackService = this@PlaybackService
    }

    override fun onCreate() {
        super.onCreate()
        PlayerHolder.svc = this
        scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

        val player = ExoPlayer.Builder(this)
            .setAudioAttributes(AudioAttributes.DEFAULT, true)
            .setHandleAudioBecomingNoisy(true)
            .build()
        player.addListener(playerListener)
        exo = player

        restoreQueue()

        val pendingIntent = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        session = MediaSession.Builder(this, player)
            .setId("homestream")
            .setSessionActivity(pendingIntent)
            .build()

        scheduleTokenRefresh()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession = session!!

    override fun onBind(intent: Intent): IBinder {
        super.onBind(intent)
        return LocalBinder()
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        val p = exo
        // Не играем — сервис не нужен; играем — foreground-сервис продолжает работать.
        if (p == null || !p.playWhenReady) stopSelf()
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        saveCurrentPosition()
        session?.release()
        session = null
        exo?.release()
        exo = null
        scope?.cancel()
        scope = null
        PlayerHolder.svc = null
        super.onDestroy()
    }

    // ---- публичный API для Activity ----

    fun playerOrNull(): ExoPlayer? = exo

    fun hasQueue(): Boolean = (exo?.mediaItemCount ?: 0) > 0

    fun currentTrack(): Track? {
        val item = exo?.currentMediaItem ?: return null
        val id = item.mediaId?.toIntOrNull() ?: return null
        return queueById[id]
    }

    fun playQueue(tracks: List<Track>, startIndex: Int) {
        val p = exo ?: return
        if (tracks.isEmpty()) return
        queue = tracks
        queueById = tracks.associateBy { it.id }
        Prefs.queueJson = serializeQueue(tracks)
        lastResumeTrackId = -1
        skipResumeOnce = false
        val idx = startIndex.coerceIn(0, tracks.size - 1)
        p.setMediaItems(tracks.map { mediaItemFor(it) }, idx, 0L)
        p.prepare()
        p.play()
    }

    fun togglePlayPause() {
        val p = exo ?: return
        if (p.mediaItemCount == 0) return
        if (p.isPlaying) p.pause() else p.play()
    }

    fun next() {
        exo?.seekToNext()
    }

    fun previous() {
        exo?.seekToPrevious()
    }

    fun cycleRepeat() {
        val p = exo ?: return
        val next = when (p.repeatMode) {
            Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
            Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
            else -> Player.REPEAT_MODE_OFF
        }
        p.repeatMode = next
        Prefs.repeat = repeatName(next)
    }

    fun toggleShuffle() {
        val p = exo ?: return
        p.shuffleModeEnabled = !p.shuffleModeEnabled
        Prefs.shuffle = p.shuffleModeEnabled
    }

    fun setQuality(mode: String) {
        Prefs.quality = mode
        reloadCurrent()
    }

    fun clearQueue() {
        val p = exo ?: return
        p.stop()
        p.clearMediaItems()
        queue = emptyList()
        queueById = emptyMap()
        Prefs.queueJson = ""
    }

    // ---- внутреннее ----

    private fun mediaItemFor(t: Track): MediaItem {
        val path = when {
            Prefs.quality == "lossless" -> t.streamUrl
            Prefs.quality == "auto" -> t.hlsUrl
            else -> "/api/stream/${t.id}/hls/${Prefs.quality}k/index.m3u8"
        }
        val meta = MediaMetadata.Builder()
            .setTitle(t.title)
            .setArtist(t.artist ?: "")
            .setAlbumTitle(t.album ?: "")
            .setDurationMs(t.durationS * 1000L)
            .setTrackNumber(t.trackNo)
            .apply {
                if (t.hasCover && t.coverUrl.isNotEmpty()) {
                    setArtworkUri(Uri.parse(Api.mediaUrl(Prefs.serverUrl, t.coverUrl, Prefs.jwt)))
                }
            }
            .build()
        return MediaItem.Builder()
            .setUri(Uri.parse(Api.mediaUrl(Prefs.serverUrl, path, Prefs.jwt)))
            .setMediaId(t.id.toString())
            .setMediaMetadata(meta)
            .build()
    }

    private fun applyResumePosition() {
        val p = exo ?: return
        if (skipResumeOnce) {
            skipResumeOnce = false
            return
        }
        val t = currentTrack() ?: return
        if (t.id == lastResumeTrackId) return
        lastResumeTrackId = t.id
        val saved = Prefs.pos(t.id)
        val dur = if (p.duration > 0) p.duration else t.durationS * 1000L
        if (saved > 10_000 && dur > 0 && saved < dur - 10_000) {
            p.seekTo(saved)
        }
    }

    private fun saveCurrentPosition() {
        val p = exo ?: return
        val t = currentTrack() ?: return
        val pos = p.currentPosition
        val dur = p.duration
        when {
            dur > 0 && pos >= 1 && pos < dur -> Prefs.setPos(t.id, pos)
            pos <= 1 -> Prefs.clearPos(t.id)
        }
    }

    /** Смена качества: пересобрать текущий элемент, сохранив позицию. */
    private fun reloadCurrent() {
        val p = exo ?: return
        val t = currentTrack() ?: return
        if (p.mediaItemCount == 0) return
        val pos = p.currentPosition
        val wasPlaying = p.playWhenReady
        val idx = p.currentMediaItemIndex
        skipResumeOnce = true
        p.setMediaItem(mediaItemFor(t), idx)
        p.prepare()
        p.seekTo(pos)
        if (wasPlaying) p.play()
    }

    /** Токен обновился: пересобрать ВСЕ элементы очереди с новым токеном. */
    private fun rebaseQueueToken() {
        val p = exo ?: return
        if (p.mediaItemCount == 0) return
        val idx = p.currentMediaItemIndex
        val pos = p.currentPosition
        val wasPlaying = p.playWhenReady
        val items = (0 until p.mediaItemCount).map { i ->
            val item = p.getMediaItemAt(i)
            val id = item.mediaId?.toIntOrNull()
            val t = id?.let { queueById[it] }
            if (t != null) mediaItemFor(t) else item
        }
        skipResumeOnce = true
        p.setMediaItems(items, idx, pos)
        p.prepare()
        if (wasPlaying) p.play()
    }

    private fun repeatName(mode: Int): String = when (mode) {
        Player.REPEAT_MODE_ALL -> "all"
        Player.REPEAT_MODE_ONE -> "one"
        else -> "off"
    }

    private fun repeatFromName(name: String): Int = when (name) {
        "all" -> Player.REPEAT_MODE_ALL
        "one" -> Player.REPEAT_MODE_ONE
        else -> Player.REPEAT_MODE_OFF
    }

    private fun serializeQueue(tracks: List<Track>): String {
        val arr = JSONArray()
        tracks.forEach { arr.put(Track.toJson(it)) }
        return arr.toString()
    }

    /** Восстановить очередь после смерти процесса (на паузе, паритет с web). */
    private fun restoreQueue() {
        val json = Prefs.queueJson
        if (json.isEmpty()) return
        try {
            val arr = JSONArray(json)
            val list = (0 until arr.length()).map { Track.fromJson(arr.getJSONObject(it)) }
            if (list.isEmpty()) return
            queue = list
            queueById = list.associateBy { it.id }
            val p = exo
            if (p != null) {
                p.setMediaItems(list.map { mediaItemFor(it) }, 0, 0L)
                p.repeatMode = repeatFromName(Prefs.repeat)
                p.shuffleModeEnabled = Prefs.shuffle
                p.prepare()
            }
        } catch (_: Exception) {
            Prefs.queueJson = ""
        }
    }

    /** Плановое обновление JWT за 30 минут до истечения (паритет с api.js). */
    private fun scheduleTokenRefresh() {
        refreshRunnable?.let { handler.removeCallbacks(it) }
        val exp = Prefs.jwtExpiryMs
        if (exp <= 0) return
        val delayMs = (exp - System.currentTimeMillis() - 30 * 60 * 1000L)
            .coerceAtLeast(60_000L)
        val r = object : Runnable {
            override fun run() {
                scope?.launch {
                    val ok = withContext(Dispatchers.IO) { Api.refreshNow() }
                    if (ok) rebaseQueueToken()
                    scheduleTokenRefresh()
                }
            }
        }
        refreshRunnable = r
        handler.postDelayed(r, delayMs)
    }
}