package com.Obscrum.pchwmonitor.ui.instrument

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.Obscrum.pchwmonitor.domain.model.FpsInfo
import kotlin.math.PI
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

val PanelShape = RoundedCornerShape(16.dp)

@Composable
fun InstrumentPanel(
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
    accent: Color? = null,
    contentPadding: Dp = 12.dp,
    content: @Composable BoxScope.() -> Unit,
) {
    Box(
        modifier = modifier
            .clip(PanelShape)
            .background(palette.surface)
            .border(1.dp, accent?.copy(alpha = 0.22f) ?: palette.border, PanelShape)
            .padding(contentPadding),
        content = content,
    )
}

@Composable
fun InstrumentGauge(
    value: Float?,
    accent: Color,
    palette: InstrumentPalette,
    label: String,
    modifier: Modifier = Modifier,
    compact: Boolean = false,
) {
    val target = normalizedPercent(value)?.div(100f) ?: 0f
    val animated by animateFloatAsState(
        targetValue = target,
        animationSpec = tween(durationMillis = 180, easing = FastOutSlowInEasing),
        label = "instrument-gauge",
    )
    Box(modifier = modifier, contentAlignment = Alignment.Center) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val stroke = if (compact) 7.dp.toPx() else 8.dp.toPx()
            val radius = min(size.width, size.height) / 2f - stroke * 1.6f
            val center = Offset(size.width / 2f, size.height / 2f)
            val startAngle = 140f
            val sweep = 260f
            val arcTopLeft = Offset(center.x - radius, center.y - radius)
            val arcSize = Size(radius * 2f, radius * 2f)

            for (i in 0..20) {
                val angle = (startAngle + sweep * i / 20f) * PI.toFloat() / 180f
                val major = i % 5 == 0
                val tickOuter = radius + stroke * 1.35f
                val tickInner = tickOuter - if (major) stroke * 0.85f else stroke * 0.42f
                val direction = Offset(cos(angle), sin(angle))
                drawLine(
                    color = if (major) palette.textSecondary.copy(alpha = 0.55f) else palette.grid,
                    start = center + direction * tickInner,
                    end = center + direction * tickOuter,
                    strokeWidth = if (major) 1.2.dp.toPx() else 0.8.dp.toPx(),
                    cap = StrokeCap.Round,
                )
            }

            drawArc(
                color = palette.grid,
                startAngle = startAngle,
                sweepAngle = sweep,
                useCenter = false,
                topLeft = arcTopLeft,
                size = arcSize,
                style = Stroke(width = stroke, cap = StrokeCap.Round),
            )
            if (value != null && animated > 0.002f) {
                drawArc(
                    color = accent.copy(alpha = 0.13f),
                    startAngle = startAngle,
                    sweepAngle = sweep * animated,
                    useCenter = false,
                    topLeft = arcTopLeft,
                    size = arcSize,
                    style = Stroke(width = stroke * 1.9f, cap = StrokeCap.Round),
                )
                drawArc(
                    color = accent,
                    startAngle = startAngle,
                    sweepAngle = sweep * animated,
                    useCenter = false,
                    topLeft = arcTopLeft,
                    size = arcSize,
                    style = Stroke(width = stroke, cap = StrokeCap.Round),
                )
                val endAngle = (startAngle + sweep * animated) * PI.toFloat() / 180f
                val endpoint = center + Offset(cos(endAngle), sin(endAngle)) * radius
                drawCircle(color = palette.background.copy(alpha = 0.9f), radius = stroke * 0.62f, center = endpoint)
                drawCircle(color = accent, radius = stroke * 0.38f, center = endpoint)
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Row(verticalAlignment = Alignment.Bottom) {
                Text(
                    text = normalizedPercent(value)?.let { "${it.toInt()}" } ?: "—",
                    color = if (value == null) palette.textSecondary else palette.textPrimary,
                    fontFamily = InstrumentNumericFamily,
                    fontWeight = FontWeight.Bold,
                    fontSize = if (compact) 30.sp else 34.sp,
                    lineHeight = if (compact) 31.sp else 35.sp,
                    letterSpacing = (-1).sp,
                )
                if (value != null) {
                    Text(
                        text = "%",
                        color = accent,
                        fontFamily = InstrumentNumericFamily,
                        fontWeight = FontWeight.SemiBold,
                        fontSize = 11.sp,
                        modifier = Modifier.padding(start = 2.dp, bottom = 4.dp),
                    )
                }
            }
            Text(
                text = label,
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 8.sp,
                letterSpacing = 1.5.sp,
            )
        }
    }
}

@Composable
fun DetailMetric(
    label: String,
    value: String,
    unit: String,
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
    valueColor: Color = palette.textPrimary,
    alignEnd: Boolean = false,
) {
    Column(
        modifier = modifier,
        horizontalAlignment = if (alignEnd) Alignment.End else Alignment.Start,
    ) {
        Text(
            text = label.uppercase(),
            color = palette.textSecondary,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.Medium,
            fontSize = 7.5.sp,
            letterSpacing = 1.15.sp,
            maxLines = 1,
        )
        Spacer(modifier = Modifier.height(1.dp))
        Row(verticalAlignment = Alignment.Bottom) {
            Text(
                text = value,
                color = valueColor,
                fontFamily = InstrumentNumericFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 13.sp,
                lineHeight = 15.sp,
                maxLines = 1,
            )
            if (unit.isNotBlank() && value != "—") {
                Text(
                    text = unit,
                    color = palette.textSecondary,
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.Medium,
                    fontSize = 7.5.sp,
                    modifier = Modifier.padding(start = 2.dp, bottom = 1.dp),
                    maxLines = 1,
                )
            }
        }
    }
}

fun frameGraphScale(peakMs: Float): Float {
    val floor = 1000f / 30f
    if (peakMs <= floor) return floor
    return ceil((peakMs * 1.12f) / 10f) * 10f
}

@Composable
fun FrameTimeGraph(
    ring: FrameHistoryRing,
    fps: FpsInfo?,
    historySeconds: Int,
    palette: InstrumentPalette,
    accent: Color,
    modifier: Modifier = Modifier,
) {
    val snapshot = remember(ring, fps?.sampleId) {
        if (fps != null) {
            ring.append(fps.sampleId, fps.graphFrameMs ?: fps.frameTimeMs, fps.graphPeakMs ?: fps.frameTimePeakMs)
        }
        ring.snapshot()
    }
    val scale = frameGraphScale(snapshot.maxPeakMs)
    val averagePath = remember { Path() }
    val peakPath = remember { Path() }
    Box(modifier = modifier) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val w = size.width
            val h = size.height
            if (w <= 0f || h <= 0f) return@Canvas
            for (i in 1..3) {
                val y = h * i / 4f
                drawLine(palette.grid.copy(alpha = 0.7f), Offset(0f, y), Offset(w, y), 1.dp.toPx() * 0.65f)
            }
            for (i in 1..5) {
                val x = w * i / 6f
                drawLine(palette.grid.copy(alpha = 0.38f), Offset(x, 0f), Offset(x, h), 1.dp.toPx() * 0.5f)
            }

            val capacity = ring.capacity.coerceAtLeast(2)
            var hasPrevious = false
            var lastX = 0f
            var lastAvgY = h
            var lastPeakY = h
            averagePath.reset()
            peakPath.reset()

            for (index in snapshot.averageMs.indices) {
                val averageMs = snapshot.averageMs[index]
                if (!averageMs.isFinite()) {
                    hasPrevious = false
                    continue
                }
                val peakMs = snapshot.peakMs[index]
                val slot = snapshot.startSlot + index
                val x = slot.toFloat() / (capacity - 1).toFloat() * w
                val avgY = h - (averageMs / scale).coerceIn(0f, 1f) * h
                val peakY = h - (peakMs / scale).coerceIn(0f, 1f) * h
                if (hasPrevious) {
                    averagePath.lineTo(x, avgY)
                    peakPath.lineTo(x, peakY)
                } else {
                    averagePath.moveTo(x, avgY)
                    peakPath.moveTo(x, peakY)
                }
                hasPrevious = true
                lastX = x
                lastAvgY = avgY
                lastPeakY = peakY
            }

            if (hasPrevious) {
                drawPath(peakPath, accent.copy(alpha = 0.52f), style = Stroke(1.2.dp.toPx(), cap = StrokeCap.Round))
                drawPath(averagePath, accent, style = Stroke(2.15.dp.toPx(), cap = StrokeCap.Round))
                drawCircle(palette.background, 4.2.dp.toPx(), Offset(lastX, lastAvgY))
                drawCircle(accent, 2.6.dp.toPx(), Offset(lastX, lastAvgY))
                if (lastPeakY < lastAvgY - 2f) {
                    drawCircle(accent.copy(alpha = 0.85f), 1.8.dp.toPx(), Offset(lastX, lastPeakY))
                }
            }
        }

        Text(
            text = "FRAME TIME · MS",
            color = palette.textSecondary,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 8.sp,
            letterSpacing = 1.2.sp,
            modifier = Modifier.align(Alignment.TopStart),
        )
        Text(
            text = if (fps?.current != null) "LIVE · ${historySeconds}s" else "NO FRAME STREAM",
            color = if (fps?.current != null) accent.copy(alpha = 0.9f) else palette.textSecondary,
            fontFamily = InstrumentNumericFamily,
            fontWeight = FontWeight.Medium,
            fontSize = 8.sp,
            modifier = Modifier.align(Alignment.TopEnd),
        )
        Text(
            text = "${formatDecimal(scale, 0)} ms ceiling",
            color = palette.textSecondary.copy(alpha = 0.82f),
            fontFamily = InstrumentNumericFamily,
            fontSize = 7.5.sp,
            modifier = Modifier.align(Alignment.BottomEnd),
        )
        if (snapshot.averageMs.size < 2) {
            Text(
                text = "AWAITING FRAME TELEMETRY",
                color = palette.textSecondary.copy(alpha = 0.62f),
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.Medium,
                fontSize = 9.sp,
                letterSpacing = 1.3.sp,
                modifier = Modifier.align(Alignment.Center),
            )
        }
    }
}

@Composable
fun UtilizationBar(
    label: String,
    percent: Float?,
    detail: String,
    accent: Color,
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
) {
    val target = normalizedPercent(percent)?.div(100f) ?: 0f
    val fraction = target.coerceIn(0f, 1f)
    Column(modifier = modifier) {
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.Bottom) {
            Text(
                text = label,
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 8.sp,
                letterSpacing = 1.3.sp,
            )
            Spacer(modifier = Modifier.weight(1f))
            Text(
                text = detail,
                color = palette.textSecondary,
                fontFamily = InstrumentNumericFamily,
                fontSize = 8.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(end = 7.dp),
            )
            Text(
                text = formatPercent(percent),
                color = if (percent == null) palette.textSecondary else palette.textPrimary,
                fontFamily = InstrumentNumericFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 11.sp,
            )
        }
        Spacer(modifier = Modifier.height(5.dp))
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(5.dp),
        ) {
            val radius = size.height / 2f
            drawRoundRect(color = palette.grid, cornerRadius = androidx.compose.ui.geometry.CornerRadius(radius, radius))
            if (percent != null && fraction > 0f) {
                val width = max(size.height, size.width * fraction)
                drawRoundRect(
                    color = accent,
                    size = Size(width, size.height),
                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(radius, radius),
                )
            }
        }
    }
}

@Composable
fun CoreLoadStrip(
    loads: List<Float>?,
    accent: Color,
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
    maxCores: Int = 16,
) {
    if (loads.isNullOrEmpty()) {
        Row(modifier = modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "CORE LOADS  —  UNAVAILABLE",
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.Medium,
                fontSize = 7.5.sp,
                letterSpacing = 1.1.sp,
            )
        }
        return
    }
    val shown = loads.take(maxCores)
    Column(modifier = modifier) {
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "CORE LOADS",
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.SemiBold,
                fontSize = 7.5.sp,
                letterSpacing = 1.15.sp,
            )
            Spacer(modifier = Modifier.weight(1f))
            Text(
                text = "${shown.size} THREADS",
                color = palette.textSecondary.copy(alpha = 0.8f),
                fontFamily = InstrumentNumericFamily,
                fontSize = 7.sp,
            )
        }
        Spacer(modifier = Modifier.height(4.dp))
        Row(
            modifier = Modifier.fillMaxWidth().height(24.dp),
            horizontalArrangement = Arrangement.spacedBy(if (shown.size > 12) 2.dp else 4.dp),
            verticalAlignment = Alignment.Bottom,
        ) {
            shown.forEachIndexed { index, raw ->
                val load = normalizedPercent(raw) ?: 0f
                val fraction = (load / 100f).coerceIn(0f, 1f)
                Canvas(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(),
                ) {
                    val barWidth = size.width
                    drawRoundRect(
                        color = palette.grid,
                        cornerRadius = androidx.compose.ui.geometry.CornerRadius(barWidth * 0.25f),
                    )
                    val filledHeight = max(barWidth, size.height * fraction)
                    drawRoundRect(
                        color = if (load >= 90f) palette.warning else accent.copy(alpha = 0.86f),
                        topLeft = Offset(0f, size.height - filledHeight),
                        size = Size(barWidth, filledHeight),
                        cornerRadius = androidx.compose.ui.geometry.CornerRadius(barWidth * 0.25f),
                    )
                }
            }
        }
    }
}

@Composable
fun StatusChip(
    label: String,
    dotColor: Color,
    palette: InstrumentPalette,
    modifier: Modifier = Modifier,
    textColor: Color = palette.textPrimary,
) {
    Row(
        modifier = modifier
            .clip(RoundedCornerShape(50))
            .background(palette.surfaceElevated)
            .border(1.dp, palette.border, RoundedCornerShape(50))
            .padding(horizontal = 9.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(5.dp)
                .clip(RoundedCornerShape(50))
                .background(dotColor),
        )
        Spacer(modifier = Modifier.width(5.dp))
        Text(
            text = label,
            color = textColor,
            fontFamily = InstrumentNumericFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 8.5.sp,
            letterSpacing = 0.6.sp,
            maxLines = 1,
        )
    }
}
