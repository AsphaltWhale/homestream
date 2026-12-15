package com.asphaltwhale.homestream.net

import android.content.Context

/**
 * SharedPreferences-хранилище: адрес сервера, JWT-сессия, настройки плеера,
 * очередь и позиции воспроизведения (паритет с localStorage веб-плеера).
 */
object Prefs {
    private const val FILE = "homestream_prefs"

    private lateinit var appContext: Context

    fun init(context: Context) {
        if (!this::appContext.isInitialized) {
            appContext = context.applicationContext
        }
    }

    private val p get() = appContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    var serverUrl: String
        get() = p.getString("server", "") ?: ""
        set(v) = p.edit().putString("server", v).apply()

    var jwt: String
        get() = p.getString("jwt", "") ?: ""
        set(v) = p.edit().putString("jwt", v).apply()

    var jwtExpiryMs: Long
        get() = p.getLong("jwt_expiry", 0L)
        set(v) = p.edit().putLong("jwt_expiry", v).apply()

    var username: String
        get() = p.getString("username", "") ?: ""
        set(v) = p.edit().putString("username", v).apply()

    var userId: Int
        get() = p.getInt("user_id", 0)
        set(v) = p.edit().putInt("user_id", v).apply()

    /** "lossless" | "auto" | "96" | "160" | "320" */
    var quality: String
        get() = p.getString("quality", "auto") ?: "auto"
        set(v) = p.edit().putString("quality", v).apply()

    var shuffle: Boolean
        get() = p.getBoolean("shuffle", false)
        set(v) = p.edit().putBoolean("shuffle", v).apply()

    /** "off" | "all" | "one" */
    var repeat: String
        get() = p.getString("repeat", "off") ?: "off"
        set(v) = p.edit().putString("repeat", v).apply()

    var queueJson: String
        get() = p.getString("queue", "") ?: ""
        set(v) = p.edit().putString("queue", v).apply()

    fun pos(trackId: Int): Long = p.getLong("pos_$trackId", 0L)

    fun setPos(trackId: Int, ms: Long) = p.edit().putLong("pos_$trackId", ms).apply()

    fun clearPos(trackId: Int) = p.edit().remove("pos_$trackId").apply()

    fun clearAuth() {
        p.edit().remove("jwt").remove("jwt_expiry").apply()
    }
}