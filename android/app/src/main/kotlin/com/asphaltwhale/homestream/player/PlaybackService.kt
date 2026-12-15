package com.asphaltwhale.homestream.player

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.media3.common.AudioAttributes
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import com.asphaltwhale.homestream.MainActivity
import com.asphaltwhale.homestream.R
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

    companion object {
        const val CHANNEL_ID = "playback"
        const val NOTIF_ID = 1
        const val ACTION_TOGGLE = "com.asphaltwhale.homestream.TOGGLE"
        const val ACTION_NEXT = "com.asphaltwhale.homestream.NEXT"
        const val ACTION_PREV = "com.asphaltwhale.homestream.PREV"
    }

    private var exo: ExoPlayer? = null
    private var session: MediaSession? = null
    private var scope: CoroutineScope? = null
    private val handler = Handler(Looper.getMainLooper())
    private lateinit var appPendingIntent: PendingIntent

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
            // Переводим сервис в foreground и обновляем медиа-уведомление:
            // без него MIUI/Android 14 режет фоновое воспроизведение, а в shade нет кнопок.
            if (exo != null) refreshNotification()
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            val p = exo ?: return
            when (playbackState) {
                Player.STATE_READY -> {
                    applyResumePosition()
                    refreshNotification()
                }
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

    override fun onCreate() {
        super.onCreate()
        PlayerHolder.svc = this
        scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val chan = NotificationChannel(
                CHANNEL_ID,
                "Воспроизведение",
                NotificationManager.IMPORTANCE_LOW,
            ).apply { description = "Медиа-плеер Homestream" }
            getSystemService(NotificationManager::class.java).createNotificationChannel(chan)
        }
        appPendingIntent = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )

        val player = ExoPlayer.Builder(this)
            .setAudioAttributes(AudioAttributes.DEFAULT, true)
            .setHandleAudioBecomingNoisy(true)
            .build()
        player.addListener(playerListener)
        exo = player

        restoreQueue()
        PlayerHolder.queueEmpty = (player.mediaItemCount) == 0

        val pendingIntent = appPendingIntent
        session = MediaSession.Builder(this, player)
            .setId("homestream")
            .setSessionActivity(pendingIntent)
            .build()

        scheduleTokenRefresh()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession = session!!

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        when (intent?.action) {
            ACTION_TOGGLE -> exo?.let { if (it.isPlaying) it.pause() else it.play() }
            ACTION_NEXT -> exo?.seekToNext()
            ACTION_PREV -> exo?.seekToPrevious()
            else -> return START_NOT_STICKY
        }
        refreshNotification()
        return START_NOT_STICKY
    }

    /** Переводит сервис в foreground и рисует медиа-уведомление с transport-кнопками. */
    private fun refreshNotification() {
        val p = exo ?: return
        val t = currentTrack()
        val playing = p.isPlaying
        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(t?.title ?: getString(R.string.app_name))
            .setContentText(listOfNotNull(t?.artist, t?.album).joinToString(" · "))
            .setContentIntent(appPendingIntent)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setSilent(true)
            .addAction(
                android.R.drawable.ic_media_previous,
                "Предыдущий",
                actionIntent(ACTION_PREV),
            )
            .addAction(
                if (playing) android.R.drawable.ic_media_pause else android.R.drawable.ic_media_play,
                if (playing) "Пауза" else "Играть",
                actionIntent(ACTION_TOGGLE),
            )
            .addAction(android.R.drawable.ic_media_next, "Следующий", actionIntent(ACTION_NEXT))
        val n: Notification = builder.build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ServiceCompat.startForeground(
                this, NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK,
            )
        } else {
            startForeground(NOTIF_ID, n)
        }
    }

    private fun actionIntent(action: String) = PendingIntent.getService(
        this,
        action.hashCode(),
        Intent(this, PlaybackService::class.java).setAction(action),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    // onBind не переопределяем: у MediaSessionService он занят (стаб-биндер сессии),
    // а инстанс сервиса и так публикуется в PlayerHolder.svc из onCreate —
    // Activity держит сервис через bindService(BIND_AUTO_CREATE) без каста биндера.

    override fun onTaskRemoved(rootIntent: Intent?) {
        val p = exo
        // Не играем — сервис не нужен; играем — foreground-сервис продолжает работать.
        if (p == null || !p.playWhenReady) stopSelf()
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        saveCurrentPosition()
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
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
        PlayerHolder.queueEmpty = false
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
        PlayerHolder.queueEmpty = true
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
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
        p.replaceMediaItem(idx, mediaItemFor(t))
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