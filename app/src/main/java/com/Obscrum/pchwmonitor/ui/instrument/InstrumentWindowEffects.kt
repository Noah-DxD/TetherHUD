package com.Obscrum.pchwmonitor.ui.instrument

import android.os.Build
import android.os.SystemClock
import android.view.Window
import android.view.WindowManager
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import com.Obscrum.pchwmonitor.data.AppSettings
import com.Obscrum.pchwmonitor.data.network.ConnectionState
import com.Obscrum.pchwmonitor.domain.model.SystemStatus
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow

@Composable
fun InstrumentWindowEffects(
    window: Window,
    settings: AppSettings,
    status: StateFlow<SystemStatus?>,
    connection: ConnectionState?,
) {
    DisposableEffect(settings.keepScreenOn) {
        val hadFlag = window.attributes.flags and WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON != 0
        if (settings.keepScreenOn) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        } else {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
        onDispose {
            if (!hadFlag) window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    val latestConnection by rememberUpdatedState(connection)
    var dimmed by remember { mutableStateOf(false) }
    LaunchedEffect(settings.idleDimEnabled) {
        var lastDataAt = SystemClock.elapsedRealtime()
        var lastSignal: Long? = null
        var quietSince: Long? = null
        if (!settings.idleDimEnabled) {
            dimmed = false
            return@LaunchedEffect
        }
        while (true) {
            val now = SystemClock.elapsedRealtime()
            val current = status.value
            val signal = current?.fps?.sampleId ?: current?.timestamp
            if (latestConnection == ConnectionState.CONNECTED && signal != null && signal != lastSignal) {
                lastSignal = signal
                lastDataAt = now
            }
            val connected = latestConnection == ConnectionState.CONNECTED
            val quiet = connected && isLowPcActivity(
                current?.cpu?.usagePct,
                current?.gpu?.usagePct,
                current?.fps?.current,
            )
            if (quiet) {
                if (quietSince == null) quietSince = now
            } else {
                quietSince = null
            }
            dimmed = when {
                !connected -> now - lastDataAt >= 15_000L
                quietSince != null -> now - quietSince >= 12_000L
                else -> false
            }
            delay(500L)
        }
    }

    LaunchedEffect(settings.screenBrightness, settings.idleDimEnabled, dimmed) {
        val attributes = window.attributes
        attributes.screenBrightness = if (settings.idleDimEnabled) {
            brightnessOverride(settings.screenBrightness, dimmed).coerceAtLeast(0.02f)
        } else {
            settings.screenBrightness.coerceIn(0.05f, 1f)
        }
        window.attributes = attributes
    }

    DisposableEffect(Unit) {
        onDispose {
            val attributes = window.attributes
            attributes.screenBrightness = WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
            window.attributes = attributes
        }
    }

    LaunchedEffect(settings.targetFrameRate) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return@LaunchedEffect
        runCatching {
            val target = settings.targetFrameRate.toFloat()
            val display = window.windowManager.defaultDisplay
            val modes = display.supportedModes.filter {
                it.physicalWidth == display.mode.physicalWidth && it.physicalHeight == display.mode.physicalHeight
            }
            val chosen = modes
                .filter { it.refreshRate <= target + 1f }
                .maxByOrNull { it.refreshRate }
                ?: modes.minByOrNull { it.refreshRate }
            if (chosen != null) {
                val attributes = window.attributes
                attributes.preferredDisplayModeId = chosen.modeId
                window.attributes = attributes
            }
        }
    }
}
