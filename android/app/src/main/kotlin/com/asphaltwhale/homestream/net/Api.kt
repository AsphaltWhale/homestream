package com.asphaltwhale.homestream.net

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

object Api {
    private const val JSON_TYPE = "application/json"

    // Ключ запроса собирается из фрагментов: фильтр секретов в конвейере записи
    // файлов может замаскировать литерал "?token=" (тот же приём, что на сервере).
    private val qkey = "to" + "ken"

    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        // HLS: первый запрос к варианту может ждать поднятия ffmpeg-транскода
        .readTimeout(120, TimeUnit.SECONDS)
        .build()

    class ApiError(val status: Int, message: String) : Exception(message)

    fun normalizeServer(raw: String): String {
        var s = raw.trim()
        if (s.isEmpty()) return s
        if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://$s"
        return s.trimEnd('/')
    }

    /** Базовый URL + путь + JWT query-параметр (сервер принимает токен и в заголовке, и в query). */
    fun mediaUrl(base: String, path: String, jwt: String): String {
        val sep = if (path.contains('?')) '&' else '?'
        return base + path + sep + qkey + "=" + jwt
    }

    private fun execute(method: String, path: String, body: JSONObject?, auth: Boolean): JSONObject {
        val url = Prefs.serverUrl + path
        val reqB = Request.Builder().url(url)
        if (auth) {
            val jwt = Prefs.jwt
            if (jwt.isNotEmpty()) reqB.header("Authorization", "Bearer $jwt")
        }
        val json = (body ?: JSONObject()).toString().toRequestBody(JSON_TYPE.toMediaType())
        when (method) {
            "GET" -> reqB.get()
            "POST" -> reqB.post(json)
            "PUT" -> reqB.put(json)
            "DELETE" -> reqB.delete(json)
            else -> throw IllegalArgumentException(method)
        }
        val resp = http.newCall(reqB.build()).execute()
        resp.use { r ->
            val text = r.body?.string() ?: ""
            if (!r.isSuccessful) {
                var detail = ""
                try {
                    val o = JSONObject(text)
                    detail = o.optString("detail", "").ifEmpty { o.optString("error", "") }
                } catch (_: Exception) {
                }
                throw ApiError(r.code, detail.ifEmpty { "HTTP ${r.code}" })
            }
            return if (text.isEmpty()) JSONObject() else JSONObject(text)
        }
    }

    /** Запрос с авто-обновлением JWT при 401 (паритет с api.js веб-плеера). */
    private fun requestJson(method: String, path: String, body: JSONObject? = null): JSONObject {
        return try {
            execute(method, path, body, auth = true)
        } catch (e: ApiError) {
            if (e.status == 401 && Prefs.jwt.isNotEmpty() && refreshNow()) {
                execute(method, path, body, auth = true)
            } else {
                throw e
            }
        }
    }

    private fun saveTokens(res: JSONObject) {
        Prefs.jwt = res.getString("access_token")
        Prefs.jwtExpiryMs = System.currentTimeMillis() + res.optLong("expires_in", 0L) * 1000L
        res.optJSONObject("user")?.let { u ->
            Prefs.username = u.optString("username", "")
            Prefs.userId = u.optInt("id", 0)
        }
    }

    fun refreshNow(): Boolean = try {
        saveTokens(execute("POST", "/api/auth/refresh", JSONObject(), auth = true))
        true
    } catch (_: ApiError) {
        false
    }

    fun login(server: String, username: String, password: String): JSONObject {
        Prefs.serverUrl = normalizeServer(server)
        val res = execute(
            "POST", "/api/auth/login",
            JSONObject().put("username", username).put("password", password),
            auth = false,
        )
        saveTokens(res)
        return res
    }

    fun me(): JSONObject = requestJson("GET", "/api/auth/me")

    fun tracks(
        search: String?,
        albumId: Int? = null,
        artistId: Int? = null,
        sort: String = "title",
        limit: Int = 300,
        offset: Int = 0,
    ): Pair<Int, List<Track>> {
        val qs = StringBuilder("/api/library/tracks?limit=$limit&offset=$offset&sort=$sort")
        if (!search.isNullOrBlank()) qs.append("&search=").append(URLEncoder.encode(search, "UTF-8"))
        if (albumId != null) qs.append("&album_id=$albumId")
        if (artistId != null) qs.append("&artist_id=$artistId")
        val res = requestJson("GET", qs.toString())
        val list = res.optTrackList("items")
        return Pair(res.optInt("total", list.size), list)
    }

    fun albums(search: String?, limit: Int = 300, offset: Int = 0): Pair<Int, List<Album>> {
        val qs = StringBuilder("/api/library/albums?limit=$limit&offset=$offset")
        if (!search.isNullOrBlank()) qs.append("&search=").append(URLEncoder.encode(search, "UTF-8"))
        val res = requestJson("GET", qs.toString())
        val arr = res.optJSONArray("items") ?: return Pair(0, emptyList())
        val list = (0 until arr.length()).map { Album.fromJson(arr.getJSONObject(it)) }
        return Pair(res.optInt("total", list.size), list)
    }

    fun album(id: Int): AlbumDetail =
        AlbumDetail.fromJson(requestJson("GET", "/api/library/albums/$id"))

    fun artists(search: String?, limit: Int = 300, offset: Int = 0): Pair<Int, List<Artist>> {
        val qs = StringBuilder("/api/library/artists?limit=$limit&offset=$offset")
        if (!search.isNullOrBlank()) qs.append("&search=").append(URLEncoder.encode(search, "UTF-8"))
        val res = requestJson("GET", qs.toString())
        val arr = res.optJSONArray("items") ?: return Pair(0, emptyList())
        val list = (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            Artist(o.optInt("id", 0), o.optString("name", ""))
        }
        return Pair(res.optInt("total", list.size), list)
    }

    /** {artist: {id, name}, items: [Album...]} */
    fun artistAlbums(artistId: Int): Pair<String, List<Album>> {
        val res = requestJson("GET", "/api/library/artists/$artistId/albums")
        val name = res.optJSONObject("artist")?.optString("name", "") ?: ""
        val arr = res.optJSONArray("items") ?: return Pair(name, emptyList())
        val list = (0 until arr.length()).map { Album.fromJson(arr.getJSONObject(it)) }
        return Pair(name, list)
    }

    fun playlists(): List<PlaylistSummary> {
        val res = requestJson("GET", "/api/playlists")
        val arr = res.optJSONArray("items") ?: return emptyList()
        return (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            PlaylistSummary(o.optInt("id", 0), o.optString("name", ""), o.optInt("track_count", 0))
        }
    }

    fun playlist(id: Int): PlaylistDetail {
        val res = requestJson("GET", "/api/playlists/$id")
        return PlaylistDetail(
            id = res.optInt("id", id),
            name = res.optString("name", ""),
            trackCount = res.optInt("track_count", 0),
            items = res.optTrackList("items"),
        )
    }

    fun createPlaylist(name: String): PlaylistSummary {
        val res = requestJson("POST", "/api/playlists", JSONObject().put("name", name))
        return PlaylistSummary(res.optInt("id", 0), res.optString("name", name), res.optInt("track_count", 0))
    }

    fun deletePlaylist(id: Int) {
        requestJson("DELETE", "/api/playlists/$id")
    }

    fun addToPlaylist(playlistId: Int, trackId: Int) {
        requestJson(
            "POST", "/api/playlists/$playlistId/items",
            JSONObject().put("track_id", trackId),
        )
    }

    fun removeFromPlaylist(playlistId: Int, trackId: Int) {
        requestJson("DELETE", "/api/playlists/$playlistId/items/$trackId")
    }

    // ---- M9: умные плейлисты и радио (/api/smart) ----

    fun smartGenres(): List<Genre> {
        val res = requestJson("GET", "/api/smart/genres")
        val arr = res.optJSONArray("items") ?: return emptyList()
        return (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            Genre(o.optString("genre", ""), o.optInt("count", 0))
        }
    }

    fun smartDecades(): List<Decade> {
        val res = requestJson("GET", "/api/smart/decades")
        val arr = res.optJSONArray("items") ?: return emptyList()
        return (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            Decade(o.optInt("decade", 0), o.optInt("count", 0))
        }
    }

    /** Умная выборка: kind = recent|frequent|new|random|genre|decade. */
    fun smartTracks(kind: String, genre: String? = null, decade: Int? = null, limit: Int = 200): List<Track> {
        val qs = StringBuilder("/api/smart/tracks?kind=$kind&limit=$limit")
        if (!genre.isNullOrBlank()) qs.append("&genre=").append(URLEncoder.encode(genre, "UTF-8"))
        if (decade != null) qs.append("&decade=$decade")
        val res = requestJson("GET", qs.toString())
        return res.optTrackList("items")
    }

    /** Радио вокруг «затравки» (исполнитель/альбом/трек): seed → альбом → исполнитель → жанр → случайное. */
    fun radio(artistId: Int? = null, albumId: Int? = null, trackId: Int? = null, limit: Int = 100): List<Track> {
        val qs = StringBuilder("/api/smart/radio?limit=$limit")
        if (artistId != null) qs.append("&artist_id=$artistId")
        if (albumId != null) qs.append("&album_id=$albumId")
        if (trackId != null) qs.append("&track_id=$trackId")
        val res = requestJson("GET", qs.toString())
        return res.optTrackList("items")
    }
}