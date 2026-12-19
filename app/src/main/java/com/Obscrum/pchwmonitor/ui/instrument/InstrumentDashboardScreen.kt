package com.Obscrum.pchwmonitor.ui.instrument

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.displayCutoutPadding
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.Density
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.sp
import com.Obscrum.pchwmonitor.MonitorViewModel
import com.Obscrum.pchwmonitor.data.AppSettings
import com.Obscrum.pchwmonitor.data.ServerConfig
import com.Obscrum.pchwmonitor.data.isLoopbackTransport
import com.Obscrum.pchwmonitor.data.network.ConnectionState
import com.Obscrum.pchwmonitor.domain.model.CpuInfo
import com.Obscrum.pchwmonitor.domain.model.FanInfo
import com.Obscrum.pchwmonitor.domain.model.FpsInfo
import com.Obscrum.pchwmonitor.domain.model.GpuInfo
import com.Obscrum.pchwmonitor.domain.model.RamInfo
import com.Obscrum.pchwmonitor.domain.model.SystemStatus
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun InstrumentDashboardScreen(
    status: SystemStatus?,
    connection: ConnectionState?,
    latencyMs: Long?,
    serverConfig: ServerConfig?,
    settings: AppSettings,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier,
    authFailed: Boolean = false,
) {
    val palette = remember(settings.instrumentThemeId, settings.gpuAccentHex, settings.cpuAccentHex) {
        instrumentPalette(settings.instrumentThemeId, settings.gpuAccentHex, settings.cpuAccentHex)
    }
    val connected = connection == ConnectionState.CONNECTED
    val liveStatus = if (connected) status else null
    val liveFps = liveStatus?.fps
    val historySeconds = settings.graphHistorySeconds
    val frameRing = remember(historySeconds, serverConfig?.id, liveFps?.name, liveFps?.streamId) {
        FrameHistoryRing(historySeconds * 5)
    }

    var burnInClock by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(Unit) {
        while (true) {
            burnInClock = SystemClock.elapsedRealtime()
            delay(10_000L)
        }
    }
    val (shiftX, shiftY) = if (settings.burnInMitigation) burnInShiftDp(burnInClock) else 0f to 0f
    val loopback = serverConfig?.id == MonitorViewModel.USB_DIRECT_SERVER_ID || serverConfig?.isLoopbackTransport() == true
    val transportLabel = when {
        serverConfig == null -> "NO LINK"
        loopback -> "USB LINK"
        else -> "WI-FI"
    }

    BoxWithConstraints(modifier.fillMaxSize().background(palette.background).displayCutoutPadding()) {
        // Scale the instrument grid to the usable viewport. Keep system density
        // for the rest of the app, including the scrollable settings controls.
        val density = minOf(constraints.maxWidth / 840f, constraints.maxHeight / 386f)
        val fontScale = LocalDensity.current.fontScale.coerceIn(0.95f, 1.08f)
        CompositionLocalProvider(
            LocalDensity provides Density(density.coerceAtLeast(0.1f), fontScale),
            LocalTextStyle provides TextStyle.Default,
        ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(palette.background),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(horizontal = 12.dp, vertical = 9.dp)
                    .graphicsLayer {
                        translationX = shiftX.dp.toPx()
                        translationY = shiftY.dp.toPx()
                    },
            ) {
            InstrumentTopBar(
                status = liveStatus,
                connected = connected,
                connecting = connection == ConnectionState.CONNECTING,
                transportLabel = transportLabel,
                latencyMs = latencyMs,
                palette = palette,
                onOpenSettings = onOpenSettings,
            )
            Spacer(modifier = Modifier.height(7.dp))
            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                Column(modifier = Modifier.fillMaxSize()) {
                    Row(
                        modifier = Modifier.weight(1f).fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        GpuPanel(
                            gpu = liveStatus?.gpu ?: liveStatus?.igpu,
                            fans = liveStatus?.fans,
                            palette = palette,
                            temperatureUnit = settings.temperatureUnit,
                            modifier = Modifier.weight(0.255f).fillMaxHeight(),
                        )
                        CenterPerformanceColumn(
                            fps = liveFps,
                            ring = frameRing,
                            historySeconds = historySeconds,
                            palette = palette,
                            modifier = Modifier.weight(0.49f).fillMaxHeight(),
                        )
                        CpuPanel(
                            cpu = liveStatus?.cpu,
                            palette = palette,
                            temperatureUnit = settings.temperatureUnit,
                            showCores = settings.showCoreLoads,
                            modifier = Modifier.weight(0.255f).fillMaxHeight(),
                        )
                    }
                    Spacer(modifier = Modifier.height(7.dp))
                    BottomSystemStrip(
                        ram = liveStatus?.ram,
                        gpu = liveStatus?.gpu ?: liveStatus?.igpu,
                        status = liveStatus,
                        palette = palette,
                        showStorageNetwork = settings.showStorageNetwork,
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                    )
                }

                if (!connected || liveStatus == null) {
                    ConnectionOverlay(
                        connection = connection,
                        hasServer = serverConfig != null,
                        authFailed = authFailed,
                        loopback = loopback,
                        palette = palette,
                        onOpenSettings = onOpenSettings,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            }
            }
        }
        }
    }
}

@Composable
private fun InstrumentTopBar(
    status: SystemStatus?,
    connected: Boolean,
    connecting: Boolean,
    transportLabel: String,
    latencyMs: Long?,
    palette: InstrumentPalette,
    onOpenSettings: () -> Unit,
) {
    var clockNow by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            clockNow = System.currentTimeMillis()
            delay(60_000L - clockNow % 60_000L)
        }
    }
    val clock = remember { SimpleDateFormat("HH:mm", Locale.getDefault()) }.format(Date(clockNow))
    Row(
        modifier = Modifier.fillMaxWidth().height(32.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier
                    .width(3.dp)
                    .height(22.dp)
                    .clip(RoundedCornerShape(50))
                    .background(palette.gpuAccent),
            )
            Spacer(modifier = Modifier.width(8.dp))
            Column(modifier = Modifier.widthIn(max = 200.dp)) {
                Text(
                    text = "TetherHUD",
                    color = palette.textPrimary,
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 13.sp,
                    lineHeight = 14.sp,
                    letterSpacing = 2.1.sp,
                )
                Text(
                    text = listOfNotNull(status?.pc?.name, status?.pc?.source?.uppercase())
                        .joinToString("  ·  ")
                        .ifBlank { if (status?.available == false) "SENSORS UNAVAILABLE" else "PC INSTRUMENT LINK" },
                    color = palette.textSecondary,
                    fontFamily = InstrumentNumericFamily,
                    fontWeight = FontWeight.Medium,
                    fontSize = 6.8.sp,
                    lineHeight = 9.sp,
                    letterSpacing = 0.6.sp,
                    maxLines = 1,
                )
            }
        }
        Spacer(modifier = Modifier.weight(1f))
        StatusChip(
            label = when {
                connected -> transportLabel
                connecting -> "SYNCING"
                else -> "OFFLINE"
            },
            dotColor = when {
                connected -> palette.success
                connecting -> palette.warning
                else -> palette.textSecondary
            },
            palette = palette,
        )
        Spacer(modifier = Modifier.width(6.dp))
        StatusChip(
            label = "${latencyMs ?: "—"} ms",
            dotColor = palette.cpuAccent.copy(alpha = if (connected) 1f else 0.4f),
            palette = palette,
            textColor = palette.textSecondary,
        )
        Spacer(modifier = Modifier.width(6.dp))
        Row(
            modifier = Modifier
                .widthIn(max = 215.dp)
                .clip(RoundedCornerShape(50))
                .background(palette.surface)
                .border(1.dp, palette.border, RoundedCornerShape(50))
                .padding(horizontal = 10.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "CAPTURE",
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 7.sp,
                letterSpacing = 1.1.sp,
            )
            Spacer(modifier = Modifier.width(7.dp))
            Box(modifier = Modifier.size(3.dp).clip(RoundedCornerShape(50)).background(palette.textSecondary.copy(alpha = 0.5f)))
            Spacer(modifier = Modifier.width(7.dp))
            Text(
                text = status?.fps?.name?.uppercase(Locale.US) ?: "NO FRAME DATA",
                color = if (status?.fps?.name != null) palette.gpuAccent else palette.textSecondary,
                fontFamily = InstrumentNumericFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 8.5.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(modifier = Modifier.width(9.dp))
        Text(
            text = clock,
            color = palette.textPrimary,
            fontFamily = InstrumentNumericFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 13.sp,
            letterSpacing = 0.6.sp,
        )
        IconButton(
            onClick = onOpenSettings,
            modifier = Modifier.size(32.dp),
        ) {
            Icon(
                imageVector = Icons.Outlined.Tune,
                contentDescription = "Open instrument settings",
                tint = palette.textSecondary,
                modifier = Modifier.size(16.dp),
            )
        }
    }
}

@Composable
private fun GpuPanel(
    gpu: GpuInfo?,
    fans: List<FanInfo>?,
    palette: InstrumentPalette,
    temperatureUnit: String,
    modifier: Modifier = Modifier,
) {
    val accent = palette.gpuAccent
    val gpuFans = fans?.filter { it.label?.contains("gpu", ignoreCase = true) == true }.orEmpty()
    val gpuFan = gpuFans.maxByOrNull { it.rpm ?: -1f }
    InstrumentPanel(modifier = modifier, palette = palette, accent = accent, contentPadding = 10.dp) {
        Column(modifier = Modifier.fillMaxSize()) {
            SectionHeader(
                eyebrow = "GRAPHICS",
                title = gpu?.name ?: "GPU UNAVAILABLE",
                accent = accent,
                palette = palette,
            )
            InstrumentGauge(
                value = gpu?.usagePct,
                accent = accent,
                palette = palette,
                label = "GPU LOAD",
                modifier = Modifier.fillMaxWidth().height(98.dp).align(Alignment.CenterHorizontally),
                compact = true,
            )
            Spacer(modifier = Modifier.height(2.dp))
            DetailRow(
                leftLabel = "TEMP",
                leftValue = formatTemperature(gpu?.tempC, temperatureUnit),
                leftUnit = temperatureUnitLabel(temperatureUnit),
                leftColor = temperatureSeverity(gpu?.tempC, palette, accent),
                rightLabel = "HOTSPOT",
                rightValue = formatTemperature(gpu?.hotspotC, temperatureUnit),
                rightUnit = temperatureUnitLabel(temperatureUnit),
                rightColor = temperatureSeverity(gpu?.hotspotC, palette, accent),
                palette = palette,
            )
            DetailRow(
                leftLabel = "CORE CLOCK",
                leftValue = formatDecimal(gpu?.coreClockMhz, 0),
                leftUnit = "MHz",
                rightLabel = "MEM CLOCK",
                rightValue = formatDecimal(gpu?.memClockMhz, 0),
                rightUnit = "MHz",
                palette = palette,
            )
            DetailRow(
                leftLabel = "POWER",
                leftValue = formatDecimal(gpu?.powerW, 0),
                leftUnit = "W",
                rightLabel = "FAN",
                rightValue = formatDecimal(gpuFan?.rpm, 0),
                rightUnit = "RPM",
                palette = palette,
            )
        }
    }
}

@Composable
private fun CpuPanel(
    cpu: CpuInfo?,
    palette: InstrumentPalette,
    temperatureUnit: String,
    showCores: Boolean,
    modifier: Modifier = Modifier,
) {
    val accent = palette.cpuAccent
    InstrumentPanel(modifier = modifier, palette = palette, accent = accent, contentPadding = 10.dp) {
        Column(modifier = Modifier.fillMaxSize()) {
            SectionHeader(
                eyebrow = "PROCESSOR",
                title = cpu?.name ?: "CPU UNAVAILABLE",
                accent = accent,
                palette = palette,
            )
            InstrumentGauge(
                value = cpu?.usagePct,
                accent = accent,
                palette = palette,
                label = "CPU LOAD",
                modifier = Modifier.fillMaxWidth().height(98.dp).align(Alignment.CenterHorizontally),
                compact = true,
            )
            Spacer(modifier = Modifier.height(2.dp))
            DetailRow(
                leftLabel = "TEMP",
                leftValue = formatTemperature(cpu?.tempC, temperatureUnit),
                leftUnit = temperatureUnitLabel(temperatureUnit),
                leftColor = temperatureSeverity(cpu?.tempC, palette, accent),
                rightLabel = "PACKAGE POWER",
                rightValue = formatDecimal(cpu?.powerW, 0),
                rightUnit = "W",
                palette = palette,
            )
            DetailRow(
                leftLabel = "CORE CLOCK",
                leftValue = formatDecimal(cpu?.clockMhz, 0),
                leftUnit = "MHz",
                rightLabel = "THREADS",
                rightValue = cpu?.loads?.size?.toString() ?: "—",
                rightUnit = "",
                palette = palette,
            )
            if (showCores) {
                Spacer(modifier = Modifier.weight(1f))
                CoreLoadStrip(
                    loads = cpu?.loads,
                    accent = accent,
                    palette = palette,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

@Composable
private fun SectionHeader(
    eyebrow: String,
    title: String,
    accent: Color,
    palette: InstrumentPalette,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier
                    .width(4.dp)
                    .height(4.dp)
                    .clip(RoundedCornerShape(50))
                    .background(accent),
            )
            Spacer(modifier = Modifier.width(5.dp))
            Text(
                text = eyebrow,
                color = accent,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 7.sp,
                letterSpacing = 1.35.sp,
            )
        }
        Text(
            text = title,
            color = palette.textPrimary,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 10.sp,
            lineHeight = 12.sp,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(top = 1.dp),
        )
    }
}

@Composable
private fun DetailRow(
    leftLabel: String,
    leftValue: String,
    leftUnit: String,
    rightLabel: String,
    rightValue: String,
    rightUnit: String,
    palette: InstrumentPalette,
    leftColor: Color = palette.textPrimary,
    rightColor: Color = palette.textPrimary,
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 2.5.dp),
        horizontalArrangement = Arrangement.spacedBy(7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        DetailMetric(
            label = leftLabel,
            value = leftValue,
            unit = leftUnit,
            palette = palette,
            valueColor = leftColor,
            modifier = Modifier.weight(1f),
        )
        Box(modifier = Modifier.width(1.dp).height(24.dp).background(palette.border.copy(alpha = 0.7f)))
        DetailMetric(
            label = rightLabel,
            value = rightValue,
            unit = rightUnit,
            palette = palette,
            valueColor = rightColor,
            modifier = Modifier.weight(1f),
        )
    }
}

@Composable
private fun CenterPerformanceColumn(
    fps: FpsInfo?,
    ring: FrameHistoryRing,
    historySeconds: Int,
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier) {
        FpsHeroPanel(
            fps = fps,
            palette = palette,
            modifier = Modifier.fillMaxWidth().height(138.dp),
        )
        Spacer(modifier = Modifier.height(7.dp))
        InstrumentPanel(
            modifier = Modifier.fillMaxWidth().weight(1f),
            palette = palette,
            accent = palette.gpuAccent,
            contentPadding = 10.dp,
        ) {
            FrameTimeGraph(
                ring = ring,
                fps = fps,
                historySeconds = historySeconds,
                palette = palette,
                accent = palette.gpuAccent,
                modifier = Modifier.fillMaxSize(),
            )
        }
    }
}

@Composable
private fun FpsHeroPanel(
    fps: FpsInfo?,
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
) {
    val accent = palette.gpuAccent
    InstrumentPanel(modifier = modifier, palette = palette, accent = accent, contentPadding = 12.dp) {
        Row(modifier = Modifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.width(172.dp).fillMaxHeight()) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = "CURRENT FPS",
                        color = palette.textSecondary,
                        fontFamily = InstrumentDisplayFamily,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 8.sp,
                        letterSpacing = 1.5.sp,
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = when {
                            fps?.current == null -> "NO CAPTURE"
                            (fps.stutterPct ?: 0f) > 2f -> "STUTTER"
                            else -> "PRESENTING"
                        },
                        color = if ((fps?.stutterPct ?: 0f) > 2f) palette.warning else accent,
                        fontFamily = InstrumentDisplayFamily,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 6.5.sp,
                        letterSpacing = 1.sp,
                    )
                }
                Row(verticalAlignment = Alignment.Bottom) {
                    Text(
                        text = formatDecimal(fps?.current, 0),
                        color = palette.textPrimary,
                        fontFamily = InstrumentNumericFamily,
                        fontWeight = FontWeight.Bold,
                        fontSize = if ((fps?.current ?: 0f) >= 1000f) 46.sp else 56.sp,
                        maxLines = 1,
                        lineHeight = 57.sp,
                        letterSpacing = (-3.2).sp,
                    )
                    Text(
                        text = "FPS",
                        color = accent,
                        fontFamily = InstrumentDisplayFamily,
                        fontWeight = FontWeight.Bold,
                        fontSize = 11.sp,
                        letterSpacing = 1.sp,
                        modifier = Modifier.padding(start = 6.dp, bottom = 11.dp),
                    )
                }
                Spacer(modifier = Modifier.weight(1f))
                Text(
                    text = buildString {
                        append("MIN ${formatDecimal(fps?.min, 0)} · MAX ${formatDecimal(fps?.max, 0)}")
                        fps?.stutterPct?.let { append(" · STUTTER ${formatDecimal(it, 1)}%") }
                    },
                    color = palette.textSecondary,
                    fontFamily = InstrumentNumericFamily,
                    fontSize = 7.sp,
                    maxLines = 1,
                )
                fps?.displayedFps?.let { displayed ->
                    Text(
                        text = "DISPLAY ${formatDecimal(displayed, 0)} · PRESENT ${formatDecimal(fps.current, 0)} FPS",
                        color = palette.textSecondary.copy(alpha = 0.78f),
                        fontFamily = InstrumentNumericFamily,
                        fontSize = 6.8.sp,
                        maxLines = 1,
                        modifier = Modifier.padding(top = 2.dp),
                    )
                }
            }
            Spacer(modifier = Modifier.width(12.dp))
            Box(modifier = Modifier.width(1.dp).fillMaxHeight().background(palette.border.copy(alpha = 0.8f)))
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f).fillMaxHeight()) {
                Row(modifier = Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    HeroStat(
                        label = "AVERAGE",
                        value = fps?.avg,
                        unit = "FPS",
                        palette = palette,
                        valueColor = palette.textPrimary,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                    HeroStat(
                        label = "1% LOW",
                        value = fps?.onePercentLow,
                        unit = "FPS",
                        palette = palette,
                        valueColor = palette.cpuAccent,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                }
                Spacer(modifier = Modifier.height(7.dp))
                Row(modifier = Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    HeroStat(
                        label = "0.1% LOW",
                        value = fps?.pointOnePercentLow,
                        unit = "FPS",
                        palette = palette,
                        valueColor = palette.warning,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                    HeroStat(
                        label = "FRAME TIME",
                        value = fps?.frameTimeMs,
                        unit = "MS",
                        decimals = 1,
                        palette = palette,
                        valueColor = accent,
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                }
            }
        }
    }
}

@Composable
private fun HeroStat(
    label: String,
    value: Float?,
    unit: String,
    palette: InstrumentPalette,
    valueColor: Color,
    modifier: Modifier = Modifier,
    decimals: Int = 0,
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(10.dp))
            .background(palette.surfaceElevated.copy(alpha = 0.72f))
            .border(1.dp, palette.border.copy(alpha = 0.7f), RoundedCornerShape(10.dp))
            .padding(horizontal = 6.dp, vertical = 5.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text(
            text = label,
            color = palette.textSecondary,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 6.8.sp,
            letterSpacing = 1.05.sp,
            maxLines = 1,
        )
        val number = formatDecimal(value, decimals)
        Row(verticalAlignment = Alignment.Bottom) {
            Text(
                text = number,
                color = if (value == null) palette.textSecondary else valueColor,
                fontFamily = InstrumentNumericFamily,
                fontWeight = FontWeight.Bold,
                fontSize = when {
                    number.length >= 5 -> 12.sp
                    number.length == 4 -> 15.sp
                    else -> 18.sp
                },
                lineHeight = 19.sp,
                letterSpacing = (-0.8).sp,
                maxLines = 1,
            )
            Spacer(modifier = Modifier.width(4.dp))
            Text(
                text = unit,
                maxLines = 1,
                softWrap = false,
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 6.5.sp,
                letterSpacing = 0.7.sp,
                modifier = Modifier.padding(bottom = 3.dp),
            )
        }
    }
}

@Composable
private fun BottomSystemStrip(
    ram: RamInfo?,
    gpu: GpuInfo?,
    status: SystemStatus?,
    palette: InstrumentPalette,
    showStorageNetwork: Boolean,
    modifier: Modifier = Modifier,
) {
    val ramPercent = normalizedPercent(ram?.usagePct) ?: percentOf(ram?.usedGb, ram?.totalGb)
    val vramPercent = percentOf(gpu?.vramUsedMb, gpu?.vramTotalMb)
    val ramDetail = when {
        ram?.usedGb != null && ram.totalGb != null -> "${formatDecimal(ram.usedGb, 1)} / ${formatDecimal(ram.totalGb, 1)} GB"
        ram?.clockMhz != null -> "${formatDecimal(ram.clockMhz, 0)} MHz"
        else -> "unavailable"
    }
    val vramDetail = if (gpu?.vramUsedMb != null && gpu.vramTotalMb != null) {
        val usedGb = gpu.vramUsedMb / 1024f
        val totalGb = gpu.vramTotalMb / 1024f
        "${formatDecimal(usedGb, 1)} / ${formatDecimal(totalGb, 1)} GB"
    } else {
        "unavailable"
    }
    InstrumentPanel(modifier = modifier, palette = palette, contentPadding = 8.dp) {
        Row(
            modifier = Modifier.fillMaxSize(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            UtilizationBar(
                label = "SYSTEM RAM",
                percent = ramPercent,
                detail = ramDetail,
                accent = palette.cpuAccent,
                palette = palette,
                modifier = Modifier.weight(1f),
            )
            Box(modifier = Modifier.width(1.dp).height(22.dp).background(palette.border))
            UtilizationBar(
                label = "GPU VRAM",
                percent = vramPercent,
                detail = vramDetail,
                accent = palette.gpuAccent,
                palette = palette,
                modifier = Modifier.weight(1f),
            )
            if (showStorageNetwork) {
                Box(modifier = Modifier.width(1.dp).height(22.dp).background(palette.border))
                Column(modifier = Modifier.width(118.dp)) {
                    Text(
                        text = "DISK  R ${formatDecimal(status?.disk?.readMbPerSec, 1)}  W ${formatDecimal(status?.disk?.writeMbPerSec, 1)} MB/s",
                        color = palette.textPrimary,
                        fontFamily = InstrumentNumericFamily,
                        fontSize = 7.8.sp,
                        maxLines = 1,
                    )
                    Text(
                        text = "NET  ↓ ${formatDecimal(status?.net?.downloadMbPerSec, 1)}  ↑ ${formatDecimal(status?.net?.uploadMbPerSec, 1)} MB/s",
                        color = palette.textSecondary,
                        fontFamily = InstrumentNumericFamily,
                        fontSize = 7.2.sp,
                        maxLines = 1,
                        modifier = Modifier.padding(top = 3.dp),
                    )
                }
            }
        }
    }
}

@Composable
private fun ConnectionOverlay(
    connection: ConnectionState?,
    hasServer: Boolean,
    authFailed: Boolean,
    loopback: Boolean,
    palette: InstrumentPalette,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(16.dp))
            .background(Color.Black.copy(alpha = 0.72f)),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier = Modifier
                .width(390.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(palette.surface.copy(alpha = 0.97f))
                .border(1.dp, palette.border, RoundedCornerShape(18.dp))
                .padding(horizontal = 24.dp, vertical = 18.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            if (connection == ConnectionState.CONNECTING) {
                CircularProgressIndicator(
                    color = palette.gpuAccent,
                    strokeWidth = 2.dp,
                    modifier = Modifier.size(22.dp),
                )
                Spacer(modifier = Modifier.height(10.dp))
            }
            Text(
                text = when {
                    !hasServer -> "NO TELEMETRY SOURCE"
                    authFailed -> "ACCESS KEY REJECTED"
                    connection == ConnectionState.CONNECTED -> "WAITING FOR TELEMETRY"
                    connection == ConnectionState.CONNECTING && loopback -> "NEGOTIATING USB LINK"
                    connection == ConnectionState.CONNECTING -> "CONNECTING TO PC"
                    loopback -> "USB TELEMETRY LINK INTERRUPTED"
                    else -> "NETWORK TELEMETRY LINK LOST"
                },
                color = palette.textPrimary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 14.sp,
                letterSpacing = 1.4.sp,
                textAlign = TextAlign.Center,
            )
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = when {
                    !hasServer -> "Enable USB debugging, authorize this PC and start TetherHUD on Windows."
                    authFailed && !loopback -> "Update the access key in link settings."
                    connection == ConnectionState.CONNECTED -> "Connected to the server. Waiting for the first reading."
                    loopback -> "Check the USB data cable and debugging prompt. Restart TetherHUD on Windows to refresh the key."
                    else -> "Reconnecting in the background. Live readings will resume as soon as the server answers."
                },
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontSize = 9.5.sp,
                lineHeight = 13.sp,
                textAlign = TextAlign.Center,
            )
            Spacer(modifier = Modifier.height(12.dp))
            Button(
                onClick = onOpenSettings,
                colors = ButtonDefaults.buttonColors(
                    containerColor = palette.textPrimary,
                    contentColor = palette.background,
                ),
                shape = RoundedCornerShape(50),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 18.dp, vertical = 8.dp),
            ) {
                Text(
                    text = "LINK SETTINGS",
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.Bold,
                    fontSize = 8.5.sp,
                    letterSpacing = 1.2.sp,
                )
            }
        }
    }
}
