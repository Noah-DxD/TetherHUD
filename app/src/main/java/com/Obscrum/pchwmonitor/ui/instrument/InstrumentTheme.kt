package com.Obscrum.pchwmonitor.ui.instrument

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import com.Obscrum.pchwmonitor.R
import java.util.Locale
import kotlin.math.roundToInt

enum class InstrumentThemeId(val storageId: String, val title: String, val subtitle: String) {
    OBSIDIAN("obsidian", "Obsidian", "AMOLED black · mint + ice"),
    CYBERPUNK("cyberpunk", "Cyberpunk", "Deep violet · cyan + plasma"),
    MINIMAL("minimal", "Minimal", "Monochrome instrument glass"),
    ;

    companion object {
        fun fromStorage(value: String?): InstrumentThemeId =
            entries.firstOrNull { it.storageId == value } ?: OBSIDIAN
    }
}

data class InstrumentPalette(
    val background: Color,
    val surface: Color,
    val surfaceElevated: Color,
    val border: Color,
    val grid: Color,
    val gpuAccent: Color,
    val cpuAccent: Color,
    val textPrimary: Color,
    val textSecondary: Color,
    val warning: Color,
    val danger: Color,
    val success: Color,
)

fun instrumentPalette(
    themeId: String?,
    gpuAccentHex: String? = null,
    cpuAccentHex: String? = null,
): InstrumentPalette {
    val base = when (InstrumentThemeId.fromStorage(themeId)) {
        InstrumentThemeId.OBSIDIAN -> InstrumentPalette(
            background = Color(0xFF000000),
            surface = Color(0xFF111923),
            surfaceElevated = Color(0xFF15212D),
            border = Color(0xFF203040),
            grid = Color(0xFF1A2A38),
            gpuAccent = Color(0xFF51E8B3),
            cpuAccent = Color(0xFF66B7FF),
            textPrimary = Color(0xFFF2F7FB),
            textSecondary = Color(0xFF8B9AAA),
            warning = Color(0xFFFFBD6B),
            danger = Color(0xFFFF667D),
            success = Color(0xFF51E8B3),
        )
        InstrumentThemeId.CYBERPUNK -> InstrumentPalette(
            background = Color(0xFF05030C),
            surface = Color(0xFF120C24),
            surfaceElevated = Color(0xFF1A1231),
            border = Color(0xFF31205A),
            grid = Color(0xFF271847),
            gpuAccent = Color(0xFF45F4FF),
            cpuAccent = Color(0xFFB47CFF),
            textPrimary = Color(0xFFF8F4FF),
            textSecondary = Color(0xFF9B91B5),
            warning = Color(0xFFFFD166),
            danger = Color(0xFFFF5C9A),
            success = Color(0xFF45F4FF),
        )
        InstrumentThemeId.MINIMAL -> InstrumentPalette(
            background = Color(0xFF000000),
            surface = Color(0xFF111111),
            surfaceElevated = Color(0xFF181818),
            border = Color(0xFF2B2B2B),
            grid = Color(0xFF242424),
            gpuAccent = Color(0xFFF2F2F2),
            cpuAccent = Color(0xFFB2B2B2),
            textPrimary = Color(0xFFF6F6F6),
            textSecondary = Color(0xFF8B8B8B),
            warning = Color(0xFFD7D7D7),
            danger = Color(0xFFF0F0F0),
            success = Color(0xFFF2F2F2),
        )
    }
    return base.copy(
        gpuAccent = parseInstrumentHex(gpuAccentHex) ?: base.gpuAccent,
        cpuAccent = parseInstrumentHex(cpuAccentHex) ?: base.cpuAccent,
    )
}

fun parseInstrumentHex(raw: String?): Color? {
    val value = raw?.trim()?.removePrefix("#") ?: return null
    if (value.length != 6 || value.any { it.digitToIntOrNull(16) == null }) return null
    val rgb = value.toLong(16).toInt()
    return Color(0xFF000000.toInt() or rgb)
}

val InstrumentDisplayFamily: FontFamily = FontFamily(
    Font(R.font.sora_variable, FontWeight.Normal),
    Font(R.font.sora_variable, FontWeight.Medium),
    Font(R.font.sora_variable, FontWeight.SemiBold),
    Font(R.font.sora_variable, FontWeight.Bold),
)

val InstrumentNumericFamily: FontFamily = FontFamily(
    Font(R.font.jetbrains_mono_variable, FontWeight.Normal),
    Font(R.font.jetbrains_mono_variable, FontWeight.Medium),
    Font(R.font.jetbrains_mono_variable, FontWeight.SemiBold),
    Font(R.font.jetbrains_mono_variable, FontWeight.Bold),
)

fun formatTemperature(celsius: Float?, unit: String): String {
    if (celsius == null || celsius.isNaN()) return "—"
    val value = if (unit == "F") celsius * 9f / 5f + 32f else celsius
    return String.format(Locale.US, "%.0f", value)
}

fun temperatureUnitLabel(unit: String): String = if (unit == "F") "°F" else "°C"

fun formatDecimal(value: Float?, decimals: Int = 0): String {
    if (value == null || value.isNaN()) return "—"
    return String.format(Locale.US, "%.${decimals.coerceIn(0, 3)}f", value)
}

fun normalizedPercent(value: Float?): Float? = value?.takeIf { it.isFinite() }?.coerceIn(0f, 100f)

fun usageSeverity(value: Float?, palette: InstrumentPalette, accent: Color): Color = when {
    value == null -> palette.textSecondary
    value >= 95f -> palette.danger
    value >= 85f -> palette.warning
    else -> accent
}

fun temperatureSeverity(celsius: Float?, palette: InstrumentPalette, accent: Color): Color = when {
    celsius == null -> palette.textSecondary
    celsius >= 95f -> palette.danger
    celsius >= 82f -> palette.warning
    else -> accent
}

fun percentOf(used: Float?, total: Float?): Float? {
    if (used == null || total == null || used.isNaN() || total.isNaN() || total <= 0f) return null
    return (used / total * 100f).coerceIn(0f, 100f)
}

fun brightnessOverride(baseBrightness: Float, dimmed: Boolean): Float =
    baseBrightness.coerceIn(0.05f, 1f) * if (dimmed) 0.28f else 1f

fun burnInShiftDp(elapsedMs: Long): Pair<Float, Float> {
    val step = ((elapsedMs / 90_000L) % 4L).toInt()
    return when (step) {
        0 -> 0f to 0f
        1 -> 1.5f to 0f
        2 -> 1.5f to 1.5f
        else -> 0f to 1.5f
    }
}

fun formatPercent(value: Float?): String = value?.let { "${it.roundToInt()}%" } ?: "—"

/** Five time buckets per second, including gaps in delivery. */
class FrameHistoryRing(val capacity: Int) {
    private val averages = FloatArray(capacity.coerceAtLeast(2))
    private val peaks = FloatArray(capacity.coerceAtLeast(2))
    private var head = 0
    private var count = 0
    private var lastSampleId: Long = Long.MIN_VALUE
    private var lastBucket: Long = Long.MIN_VALUE
    private var bucketCount = 0

    val size: Int
        @Synchronized get() = count

    @Synchronized
    fun append(sampleId: Long?, average: Float?, peak: Float?) {
        if (sampleId != null && sampleId == lastSampleId) return
        if (average == null || !average.isFinite() || average < 0f) return
        val safeAverage = average.coerceAtMost(250f)
        val safePeak = (peak ?: average).takeIf { it.isFinite() && it >= 0f }?.coerceAtLeast(safeAverage)?.coerceAtMost(500f)
            ?: safeAverage
        val bucket = sampleId?.floorDiv(200L)
        if (bucket != null && bucket == lastBucket && count > 0) {
            val index = (head - 1 + averages.size) % averages.size
            bucketCount++
            averages[index] += (safeAverage - averages[index]) / bucketCount
            peaks[index] = maxOf(peaks[index], safePeak)
            lastSampleId = sampleId
            return
        }
        if (bucket != null && lastBucket != Long.MIN_VALUE) {
            val gap = bucket - lastBucket - 1
            if (gap < 0 || gap >= averages.size) {
                clear()
            } else {
                repeat(gap.toInt()) {
                    averages[head] = Float.NaN
                    peaks[head] = 0f
                    head = (head + 1) % averages.size
                    if (count < averages.size) count++
                }
            }
        }
        bucketCount = 1
        averages[head] = safeAverage
        peaks[head] = safePeak
        head = (head + 1) % averages.size
        if (count < averages.size) count++
        if (sampleId != null) lastSampleId = sampleId
        if (bucket != null) lastBucket = bucket
    }

    @Synchronized
    fun forEachChronological(block: (slot: Int, averageMs: Float, peakMs: Float) -> Unit) {
        val start = if (count < averages.size) 0 else head
        val offset = averages.size - count
        for (i in 0 until count) {
            val index = (start + i) % averages.size
            block(offset + i, averages[index], peaks[index])
        }
    }

    @Synchronized
    fun clear() {
        head = 0
        count = 0
        lastSampleId = Long.MIN_VALUE
        lastBucket = Long.MIN_VALUE
    }

    @Synchronized
    fun maximumPeak(): Float {
        var highest = 0f
        for (i in 0 until count) {
            if (peaks[i] > highest) highest = peaks[i]
        }
        return highest
    }

    /** Immutable render snapshot in chronological order; bounded by [capacity]. */
    @Synchronized
    fun snapshot(): FrameSnapshot {
        val outAverage = FloatArray(count)
        val outPeak = FloatArray(count)
        val start = if (count < averages.size) 0 else head
        var highest = 0f
        for (i in 0 until count) {
            val index = (start + i) % averages.size
            outAverage[i] = averages[index]
            outPeak[i] = peaks[index]
            if (peaks[index] > highest) highest = peaks[index]
        }
        return FrameSnapshot(
            startSlot = averages.size - count,
            averageMs = outAverage,
            peakMs = outPeak,
            maxPeakMs = highest,
        )
    }
}

class FrameSnapshot(
    val startSlot: Int,
    val averageMs: FloatArray,
    val peakMs: FloatArray,
    val maxPeakMs: Float,
)

fun isLowPcActivity(cpuUsage: Float?, gpuUsage: Float?, fps: Float?): Boolean {
    val hardwareQuiet = (cpuUsage == null || cpuUsage < 10f) && (gpuUsage == null || gpuUsage < 10f)
    val noFrames = fps == null || fps < 2f
    return hardwareQuiet && noFrames
}
