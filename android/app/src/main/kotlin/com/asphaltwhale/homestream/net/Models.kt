package com.asphaltwhale.homestream.net

import org.json.JSONObject

data class User(val id: Int, val username: String, val role: String)

data class Track(
    val id: Int,
    val title: String,
    val artist: String?,
    val album: String?,
    val albumId: Int?,
    val trackNo: Int?,
    val discNo: Int?,
    val durationS: Int,
    val bitrate: Int?,
    val sampleRate: Int?,
    val codec: String?,
    val fileSize: Long?,
    val hasCover: Boolean,
    val genre: String?,
    val streamUrl: String,
    val hlsUrl: String,
    val coverUrl: String,
) {
    fun fmtDuration(): String {
        val s = durationS
        val h = s / 3600
        val m = (s % 3600) / 60
        val sec = s % 60
        return if (h > 0) "%d:%02d:%02d".format(h, m, sec) else "%d:%02d".format(m, sec)
    }

    companion object {
        fun fromJson(o: JSONObject) = Track(
            id = o.getInt("id"),
            title = o.optString("title", ""),
            artist = o.optStr("artist"),
            album = o.optStr("album"),
            albumId = o.optIntOrNull("album_id"),
            trackNo = o.optIntOrNull("track_no"),
            discNo = o.optIntOrNull("disc_no"),
            durationS = o.optInt("duration_s", 0),
            bitrate = o.optIntOrNull("bitrate"),
            sampleRate = o.optIntOrNull("sample_rate"),
            codec = o.optStr("codec"),
            fileSize = o.optLongOrNull("file_size"),
            hasCover = o.optInt("has_cover", 0) == 1,
            genre = o.optStr("genre"),
            streamUrl = o.optString("stream_url", ""),
            hlsUrl = o.optString("hls_url", ""),
            coverUrl = o.optString("cover_url", ""),
        )

        fun toJson(t: Track): JSONObject = JSONObject()
            .put("id", t.id)
            .put("title", t.title)
            .put("artist", t.artist ?: "")
            .put("album", t.album ?: "")
            .put("album_id", t.albumId ?: JSONObject.NULL)
            .put("track_no", t.trackNo ?: JSONObject.NULL)
            .put("disc_no", t.discNo ?: JSONObject.NULL)
            .put("duration_s", t.durationS)
            .put("bitrate", t.bitrate ?: JSONObject.NULL)
            .put("sample_rate", t.sampleRate ?: JSONObject.NULL)
            .put("codec", t.codec ?: "")
            .put("file_size", t.fileSize ?: JSONObject.NULL)
            .put("has_cover", if (t.hasCover) 1 else 0)
            .put("genre", t.genre ?: "")
            .put("stream_url", t.streamUrl)
            .put("hls_url", t.hlsUrl)
            .put("cover_url", t.coverUrl)
    }
}

data class Album(
    val id: Int,
    val title: String,
    val year: Int?,
    val artist: String?,
    val trackCount: Int,
    val coverUrl: String?,
) {
    companion object {
        fun fromJson(o: JSONObject) = Album(
            id = o.getInt("id"),
            title = o.optString("title", ""),
            year = o.optIntOrNull("year"),
            artist = o.optStr("artist"),
            trackCount = o.optInt("track_count", 0),
            coverUrl = o.optStr("cover_url"),
        )
    }
}

data class AlbumDetail(
    val id: Int,
    val title: String,
    val year: Int?,
    val artist: String?,
    val tracks: List<Track>,
) {
    companion object {
        fun fromJson(o: JSONObject) = AlbumDetail(
            id = o.getInt("id"),
            title = o.optString("title", ""),
            year = o.optIntOrNull("year"),
            artist = o.optStr("artist"),
            tracks = o.optTrackList("tracks"),
        )
    }
}

data class Artist(val id: Int, val name: String)

/** M9: жанр библиотеки со счётчиком треков (/api/smart/genres). */
data class Genre(val name: String, val count: Int)

/** M9: десятилетие альбомов со счётчиком треков (/api/smart/decades). */
data class Decade(val decade: Int, val count: Int)

data class PlaylistSummary(val id: Int, val name: String, val trackCount: Int)

data class PlaylistDetail(val id: Int, val name: String, val trackCount: Int, val items: List<Track>)

// ---- helpers над org.json (null-безопасность) ----

internal fun JSONObject.optStr(name: String): String? {
    val v = opt(name)
    if (v == null || v == JSONObject.NULL) return null
    val s = v.toString()
    return s.takeIf { it.isNotEmpty() }
}

internal fun JSONObject.optIntOrNull(name: String): Int? {
    val v = opt(name)
    if (v == null || v == JSONObject.NULL) return null
    return v.toString().toIntOrNull()
}

internal fun JSONObject.optLongOrNull(name: String): Long? {
    val v = opt(name)
    if (v == null || v == JSONObject.NULL) return null
    return v.toString().toLongOrNull()
}

internal fun JSONObject.optTrackList(name: String): List<Track> {
    val arr = optJSONArray(name) ?: return emptyList()
    return (0 until arr.length()).map { Track.fromJson(arr.getJSONObject(it)) }
}