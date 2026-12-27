package com.uestc.energymonitor.data.storage

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import com.uestc.energymonitor.data.model.Reading

class HistoryDb(context: Context) : SQLiteOpenHelper(context, DB_NAME, null, DB_VERSION) {
    private val lock = Any()

    override fun onConfigure(db: SQLiteDatabase) {
        super.onConfigure(db)
        db.enableWriteAheadLogging()
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                user_id TEXT NOT NULL,
                balance REAL NOT NULL,
                kwh REAL,
                room TEXT,
                meter TEXT
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_readings_user_ts ON readings (user_id, ts)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit

    fun record(
        userId: String,
        balance: Double,
        kwh: Double?,
        room: String?,
        meter: String?,
        tsSec: Long = System.currentTimeMillis() / 1000L,
    ) {
        if (userId.isBlank()) return
        synchronized(lock) {
            val cv = ContentValues().apply {
                put("ts", tsSec)
                put("user_id", userId)
                put("balance", balance)
                if (kwh != null) put("kwh", kwh) else putNull("kwh")
                if (room != null) put("room", room) else putNull("room")
                if (meter != null) put("meter", meter) else putNull("meter")
            }
            writableDatabase.insert("readings", null, cv)
        }
    }

    fun queryAll(userId: String): List<Reading> {
        if (userId.isBlank()) return emptyList()
        synchronized(lock) {
            val out = mutableListOf<Reading>()
            readableDatabase.rawQuery(
                "SELECT ts, balance, kwh, room, meter FROM readings WHERE user_id = ? ORDER BY ts ASC, id ASC",
                arrayOf(userId),
            ).use { cursor ->
                while (cursor.moveToNext()) {
                    out.add(
                        Reading(
                            tsSec = cursor.getLong(0),
                            balance = cursor.getDouble(1),
                            kwh = if (cursor.isNull(2)) null else cursor.getDouble(2),
                            room = if (cursor.isNull(3)) null else cursor.getString(3),
                            meter = if (cursor.isNull(4)) null else cursor.getString(4),
                        )
                    )
                }
            }
            return out
        }
    }

    fun deleteForUser(userId: String) {
        synchronized(lock) {
            writableDatabase.delete("readings", "user_id = ?", arrayOf(userId))
        }
    }

    companion object {
        private const val DB_NAME = "energy_history.db"
        private const val DB_VERSION = 1
    }
}
