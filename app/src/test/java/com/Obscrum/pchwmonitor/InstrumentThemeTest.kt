package com.Obscrum.pchwmonitor

import androidx.compose.ui.graphics.Color
import com.Obscrum.pchwmonitor.ui.instrument.FrameHistoryRing
import com.Obscrum.pchwmonitor.ui.instrument.InstrumentThemeId
import com.Obscrum.pchwmonitor.ui.instrument.brightnessOverride
import com.Obscrum.pchwmonitor.ui.instrument.burnInShiftDp
import com.Obscrum.pchwmonitor.ui.instrument.formatTemperature
import com.Obscrum.pchwmonitor.ui.instrument.frameGraphScale
import com.Obscrum.pchwmonitor.ui.instrument.instrumentPalette
import com.Obscrum.pchwmonitor.ui.instrument.isLowPcActivity
import com.Obscrum.pchwmonitor.ui.instrument.parseInstrumentHex
import com.Obscrum.pchwmonitor.ui.instrument.percentOf
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class InstrumentThemeTest {
    @Test
    fun obsidianPaletteMatchesSpecifiedColors() {
        val palette = instrumentPalette("obsidian")
        assertEquals(Color(0xFF000000), palette.background)
        assertEquals(Color(0xFF111923), palette.surface)
        assertEquals(Color(0xFF51E8B3), palette.gpuAccent)
        assertEquals(Color(0xFF66B7FF), palette.cpuAccent)
        assertEquals(Color(0xFF8B9AAA), palette.textSecondary)
        assertEquals(InstrumentThemeId.OBSIDIAN, InstrumentThemeId.fromStorage("unknown"))
    }

    @Test
    fun accentOverridesValidateHexAndFallBackToTheme() {
        assertEquals(Color(0xFF51E8B3), parseInstrumentHex("#51E8B3"))
        assertNull(parseInstrumentHex("#12"))
        assertNull(parseInstrumentHex("mint"))
        val palette = instrumentPalette("obsidian", gpuAccentHex = "#FFBD6B", cpuAccentHex = "bad")
        assertEquals(Color(0xFFFFBD6B), palette.gpuAccent)
        assertEquals(Color(0xFF66B7FF), palette.cpuAccent)
        assertEquals(Color(0xFFB47CFF), instrumentPalette("cyberpunk").cpuAccent)
    }

    @Test
    fun temperatureAndPercentFormattingNeverInventMissingValues() {
        assertEquals("—", formatTemperature(null, "C"))
        assertEquals("20", formatTemperature(20f, "C"))
        assertEquals("68", formatTemperature(20f, "F"))
        assertNull(percentOf(null, 100f))
        assertNull(percentOf(5f, 0f))
        assertEquals(50f, percentOf(4f, 8f)!!, 0.001f)
    }

    @Test
    fun frameHistoryIsBoundedAndDeduplicatesSampleIds() {
        val ring = FrameHistoryRing(3)
        ring.append(200L, 8f, 10f)
        ring.append(200L, 99f, 99f)
        ring.append(400L, 9f, 12f)
        ring.append(600L, 10f, 18f)
        ring.append(800L, 11f, 20f)
        assertEquals(3, ring.size)
        assertEquals(20f, ring.maximumPeak(), 0f)
        val averages = mutableListOf<Float>()
        val slots = mutableListOf<Int>()
        ring.forEachChronological { slot, average, _ ->
            slots += slot
            averages += average
        }
        assertEquals(listOf(9f, 10f, 11f), averages)
        assertEquals(listOf(0, 1, 2), slots)
        val snapshot = ring.snapshot()
        assertEquals(0, snapshot.startSlot)
        assertEquals(listOf(9f, 10f, 11f), snapshot.averageMs.toList())
        assertEquals(listOf(12f, 18f, 20f), snapshot.peakMs.toList())
        assertEquals(20f, snapshot.maxPeakMs, 0f)

        val partial = FrameHistoryRing(5)
        partial.append(200L, 7f, 8f)
        partial.append(400L, 9f, 11f)
        val partialSnapshot = partial.snapshot()
        assertEquals(3, partialSnapshot.startSlot)
        assertEquals(listOf(7f, 9f), partialSnapshot.averageMs.toList())

        val bucketed = FrameHistoryRing(5)
        bucketed.append(101L, 8f, 9f)
        bucketed.append(151L, 10f, 24f)
        val bucketedSnapshot = bucketed.snapshot()
        assertEquals(1, bucketedSnapshot.averageMs.size)
        assertEquals(9f, bucketedSnapshot.averageMs[0], 0f)
        assertEquals(24f, bucketedSnapshot.peakMs[0], 0f)
        bucketed.append(190L, 15f, 20f)
        bucketed.append(600L, 16f, 17f)
        val sparse = bucketed.snapshot()
        assertEquals(11f, sparse.averageMs[0], 0f)
        assertEquals(4, sparse.averageMs.size)
        assertEquals(true, sparse.averageMs[1].isNaN())
    }

    @Test
    fun displayPolicyHelpersAreDeterministic() {
        assertEquals(33.333332f, frameGraphScale(20f), 0.001f)
        assertEquals(60f, frameGraphScale(48f), 0.001f)
        assertEquals(0.238f, brightnessOverride(0.85f, true), 0.001f)
        assertEquals(0.85f, brightnessOverride(0.85f, false), 0.001f)
        assertEquals(0f to 0f, burnInShiftDp(0L))
        assertEquals(1.5f to 0f, burnInShiftDp(90_000L))
        assertTrue(isLowPcActivity(4f, 3f, null))
        assertFalse(isLowPcActivity(4f, 3f, 60f))
        assertFalse(isLowPcActivity(25f, 3f, null))
    }
}
