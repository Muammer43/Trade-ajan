package com.quantforge.ultimate.core.util

import java.text.DecimalFormat
import java.text.DecimalFormatSymbols
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs

object Fmt {
    private val symbols = DecimalFormatSymbols(Locale.US)
    private val money = DecimalFormat("#,##0.00", symbols)
    private val zone: ZoneId get() = ZoneId.systemDefault()
    private val dateTime = DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm")
    private val date = DateTimeFormatter.ofPattern("dd.MM.yyyy")
    private val time = DateTimeFormatter.ofPattern("HH:mm")

    const val DASH = "—"

    fun money(v: Double?, suffix: String = " $"): String = v?.let { money.format(it) + suffix } ?: DASH
    fun signedMoney(v: Double?): String = v?.let { (if (it >= 0) "+" else "−") + money.format(abs(it)) + " $" } ?: DASH

    /** Prices: precision adapts to magnitude (FX 5 decimals, gold 2). */
    fun price(v: Double?): String = when {
        v == null -> DASH
        abs(v) >= 1000 -> DecimalFormat("#,##0.00", symbols).format(v)
        abs(v) >= 10 -> DecimalFormat("0.000", symbols).format(v)
        else -> DecimalFormat("0.00000", symbols).format(v)
    }

    /** fraction (0.0123) -> "1.23%" */
    fun pctFraction(v: Double?, digits: Int = 2): String = v?.let { String.format(Locale.US, "%.${digits}f%%", it * 100) } ?: DASH
    /** already-percent value (1.23) -> "1.23%" */
    fun pct(v: Double?, digits: Int = 2): String = v?.let { String.format(Locale.US, "%.${digits}f%%", it) } ?: DASH
    fun signedPct(v: Double?, digits: Int = 2): String =
        v?.let { (if (it >= 0) "+" else "") + String.format(Locale.US, "%.${digits}f%%", it) } ?: DASH
    fun num(v: Double?, digits: Int = 2): String = v?.let { String.format(Locale.US, "%.${digits}f", it) } ?: DASH
    fun r(v: Double?): String = v?.let { String.format(Locale.US, "%+.3fR", it) } ?: DASH

    fun dateTime(epochSeconds: Double?): String = epochSeconds?.let {
        dateTime.format(Instant.ofEpochMilli((it * 1000).toLong()).atZone(zone))
    } ?: DASH
    fun date(epochSeconds: Double?): String = epochSeconds?.let {
        date.format(Instant.ofEpochMilli((it * 1000).toLong()).atZone(zone))
    } ?: DASH
    fun time(epochSeconds: Double?): String = epochSeconds?.let {
        time.format(Instant.ofEpochMilli((it * 1000).toLong()).atZone(zone))
    } ?: DASH

    fun ago(epochMillis: Long, now: Long = System.currentTimeMillis()): String {
        val s = (now - epochMillis) / 1000
        return when {
            s < 5 -> "az önce"
            s < 60 -> "$s sn önce"
            s < 3600 -> "${s / 60} dk önce"
            s < 86400 -> "${s / 3600} sa önce"
            else -> "${s / 86400} gün önce"
        }
    }

    fun minutes(v: Double?): String = when {
        v == null -> DASH
        v < 60 -> "${v.toInt()} dk"
        v < 1440 -> String.format(Locale.US, "%.1f sa", v / 60)
        else -> String.format(Locale.US, "%.1f gün", v / 1440)
    }

    private val statusTr = mapOf(
        "validated" to "Doğrulandı", "rejected" to "Reddedildi", "inconclusive" to "Yetersiz kanıt",
        "paper" to "Paper'da aktif", "review" to "İncelemede", "retired" to "Emekli", "demo" to "DEMO",
        "candidate" to "Aday", "scheduled" to "Planlandı", "queued" to "Sırada", "running" to "Çalışıyor",
        "completed" to "Tamamlandı", "failed" to "Başarısız", "cancelled" to "İptal", "missed" to "Kaçırıldı",
        "filled" to "Gerçekleşti", "pending" to "Bekliyor", "open" to "Açık", "closed" to "Kapalı",
        "ok" to "Güncel", "stale" to "Gecikmeli", "no_data" to "Veri yok",
    )
    fun status(s: String?): String = s?.let { statusTr[it] ?: it } ?: DASH

    private val regimeTr = mapOf(
        "strong_trend" to "Güçlü trend", "weak_trend" to "Zayıf trend", "sideways" to "Yatay",
        "high_volatility" to "Yüksek volatilite", "low_volatility" to "Düşük volatilite",
        "volatility_expansion" to "Volatilite genişlemesi", "volatility_contraction" to "Volatilite daralması",
        "unstable" to "Dengesiz piyasa", "transition" to "Geçiş rejimi", "unknown" to "Belirsiz",
    )
    fun regime(s: String?): String = s?.let { regimeTr[it] ?: it } ?: DASH
}
