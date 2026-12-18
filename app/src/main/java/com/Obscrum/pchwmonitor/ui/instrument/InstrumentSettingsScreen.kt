package com.Obscrum.pchwmonitor.ui.instrument

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.Obscrum.pchwmonitor.data.AppSettings
import com.Obscrum.pchwmonitor.data.ServerConfig
import com.Obscrum.pchwmonitor.data.isLoopbackTransport
import com.Obscrum.pchwmonitor.data.network.ConnectionState

@Composable
fun InstrumentSettingsScreen(
    settings: AppSettings,
    servers: List<ServerConfig>,
    activeServerId: String?,
    connection: ConnectionState?,
    latencyMs: Long?,
    onBack: () -> Unit,
    onManageLinks: () -> Unit,
    onTheme: (String) -> Unit,
    onTemperatureUnit: (String) -> Unit,
    onGraphHistory: (Int) -> Unit,
    onGpuAccent: (String?) -> Unit,
    onCpuAccent: (String?) -> Unit,
    onKeepScreenOn: (Boolean) -> Unit,
    onBrightness: (Float) -> Unit,
    onIdleDim: (Boolean) -> Unit,
    onBurnInMitigation: (Boolean) -> Unit,
    onTargetFrameRate: (Int) -> Unit,
    onShowCoreLoads: (Boolean) -> Unit,
    onShowStorageNetwork: (Boolean) -> Unit,
) {
    val palette = remember(settings.instrumentThemeId, settings.gpuAccentHex, settings.cpuAccentHex) {
        instrumentPalette(settings.instrumentThemeId, settings.gpuAccentHex, settings.cpuAccentHex)
    }
    val activeServer = servers.firstOrNull { it.id == activeServerId }

    CompositionLocalProvider(LocalTextStyle provides TextStyle.Default) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(palette.background)
                .padding(horizontal = 16.dp, vertical = 10.dp),
        ) {
        Row(
            modifier = Modifier.fillMaxWidth().height(36.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.size(34.dp)) {
                Icon(
                    imageVector = Icons.AutoMirrored.Outlined.ArrowBack,
                    contentDescription = "Return to dashboard",
                    tint = palette.textPrimary,
                    modifier = Modifier.size(18.dp),
                )
            }
            Spacer(modifier = Modifier.width(6.dp))
            Column {
                Text(
                    text = "INSTRUMENT SETTINGS",
                    color = palette.textPrimary,
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.sp,
                    letterSpacing = 1.8.sp,
                )
                Text(
                    text = "Dedicated monitor configuration · changes apply immediately",
                    color = palette.textSecondary,
                    fontFamily = InstrumentDisplayFamily,
                    fontSize = 8.5.sp,
                )
            }
            Spacer(modifier = Modifier.weight(1f))
            Text(
                text = activeServer?.let { server ->
                    val transport = if (server.id == "usb-direct" || server.isLoopbackTransport()) "USB" else "WI-FI"
                    "${server.name.ifBlank { "PC" }} · $transport · ${connection?.name ?: "OFFLINE"} · ${latencyMs ?: "—"} ms"
                } ?: "NO LINK CONFIGURED",
                color = palette.textSecondary,
                fontFamily = InstrumentNumericFamily,
                fontSize = 8.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(horizontal = 10.dp),
            )
            Button(
                onClick = onManageLinks,
                colors = ButtonDefaults.buttonColors(
                    containerColor = palette.surfaceElevated,
                    contentColor = palette.textPrimary,
                ),
                shape = RoundedCornerShape(50),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 14.dp, vertical = 7.dp),
            ) {
                Text(
                    text = "MANAGE LINKS",
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 8.sp,
                    letterSpacing = 1.sp,
                )
            }
            Spacer(modifier = Modifier.width(8.dp))
            Button(
                onClick = onBack,
                colors = ButtonDefaults.buttonColors(
                    containerColor = palette.textPrimary,
                    contentColor = palette.background,
                ),
                shape = RoundedCornerShape(50),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp, vertical = 7.dp),
            ) {
                Text(
                    text = "DONE",
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.Bold,
                    fontSize = 8.sp,
                    letterSpacing = 1.sp,
                )
            }
        }
        Spacer(modifier = Modifier.height(8.dp))

        Row(
            modifier = Modifier.fillMaxWidth().weight(1f),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Column(
                modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(9.dp),
            ) {
                SettingsPanel(title = "VISUAL SYSTEM", palette = palette) {
                    SettingLabel("THEME", palette)
                    Spacer(modifier = Modifier.height(5.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                        InstrumentThemeId.entries.forEach { theme ->
                            val selected = InstrumentThemeId.fromStorage(settings.instrumentThemeId) == theme
                            val preview = instrumentPalette(theme.storageId)
                            ThemeOption(
                                title = theme.title,
                                subtitle = theme.subtitle,
                                gpuColor = preview.gpuAccent,
                                cpuColor = preview.cpuAccent,
                                selected = selected,
                                palette = palette,
                                onClick = { onTheme(theme.storageId) },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                    Spacer(modifier = Modifier.height(10.dp))
                    SettingLabel("GPU / FPS ACCENT", palette)
                    Spacer(modifier = Modifier.height(5.dp))
                    ColorSwatches(
                        choices = listOf(null to "Theme", "#51E8B3" to "Mint", "#45F4FF" to "Cyan", "#B7F56A" to "Lime", "#FFBD6B" to "Amber", "#B47CFF" to "Violet"),
                        selected = settings.gpuAccentHex?.uppercase(),
                        palette = palette,
                        onSelect = onGpuAccent,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingLabel("CPU ACCENT", palette)
                    Spacer(modifier = Modifier.height(5.dp))
                    ColorSwatches(
                        choices = listOf(null to "Theme", "#66B7FF" to "Ice", "#69E6D4" to "Teal", "#B9A7FF" to "Lavender", "#FF7BA9" to "Rose", "#F2F7FB" to "White"),
                        selected = settings.cpuAccentHex?.uppercase(),
                        palette = palette,
                        onSelect = onCpuAccent,
                    )
                }

                SettingsPanel(title = "TELEMETRY & LAYOUT", palette = palette) {
                    SettingLabel("FRAME GRAPH HISTORY", palette)
                    Spacer(modifier = Modifier.height(5.dp))
                    ChoiceChips(
                        options = listOf(15 to "15 S", 30 to "30 S", 60 to "60 S", 120 to "120 S"),
                        selected = settings.graphHistorySeconds,
                        palette = palette,
                        onSelect = onGraphHistory,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingLabel("TEMPERATURE UNIT", palette)
                    Spacer(modifier = Modifier.height(5.dp))
                    ChoiceChips(
                        options = listOf("C" to "CELSIUS °C", "F" to "FAHRENHEIT °F"),
                        selected = settings.temperatureUnit,
                        palette = palette,
                        onSelect = onTemperatureUnit,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsToggleRow(
                        title = "Per-core load strip",
                        subtitle = "Show detected thread loads inside the CPU cluster",
                        checked = settings.showCoreLoads,
                        palette = palette,
                        onCheckedChange = onShowCoreLoads,
                    )
                    SettingsToggleRow(
                        title = "Storage & network readout",
                        subtitle = "Add disk throughput and network activity beside RAM / VRAM",
                        checked = settings.showStorageNetwork,
                        palette = palette,
                        onCheckedChange = onShowStorageNetwork,
                    )
                }
            }

            Column(
                modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(9.dp),
            ) {
                SettingsPanel(title = "DEDICATED DISPLAY", palette = palette) {
                    SettingsToggleRow(
                        title = "Keep screen awake",
                        subtitle = "Hold the AMOLED on while the instrument is active",
                        checked = settings.keepScreenOn,
                        palette = palette,
                        onCheckedChange = onKeepScreenOn,
                    )
                    Spacer(modifier = Modifier.height(5.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "Base brightness",
                                color = palette.textPrimary,
                                fontFamily = InstrumentDisplayFamily,
                                fontWeight = FontWeight.Medium,
                                fontSize = 10.sp,
                            )
                            Text(
                                text = "${(settings.screenBrightness * 100f).toInt()}% · independent of system brightness while running",
                                color = palette.textSecondary,
                                fontFamily = InstrumentDisplayFamily,
                                fontSize = 8.sp,
                            )
                        }
                        Slider(
                            value = settings.screenBrightness,
                            onValueChange = onBrightness,
                            valueRange = 0.05f..1f,
                            colors = SliderDefaults.colors(
                                thumbColor = palette.gpuAccent,
                                activeTrackColor = palette.gpuAccent,
                                inactiveTrackColor = palette.grid,
                            ),
                            modifier = Modifier.width(190.dp),
                        )
                    }
                    SettingsToggleRow(
                        title = "Idle dimming",
                        subtitle = "Lower brightness when the PC is quiet or disconnected",
                        checked = settings.idleDimEnabled,
                        palette = palette,
                        onCheckedChange = onIdleDim,
                    )
                    SettingsToggleRow(
                        title = "AMOLED pixel shift",
                        subtitle = "Subtle 1.5 dp content shift every 90 seconds",
                        checked = settings.burnInMitigation,
                        palette = palette,
                        onCheckedChange = onBurnInMitigation,
                    )
                    Spacer(modifier = Modifier.height(5.dp))
                    SettingLabel("TARGET DISPLAY REFRESH", palette)
                    Spacer(modifier = Modifier.height(5.dp))
                    ChoiceChips(
                        options = listOf(60 to "60 HZ · BALANCED", 120 to "120 HZ · ADAPTIVE"),
                        selected = settings.targetFrameRate,
                        palette = palette,
                        onSelect = onTargetFrameRate,
                    )
                }

                SettingsPanel(title = "USB-FIRST TRANSPORT", palette = palette) {
                    Text(
                        text = "The Windows supervisor installs ADB reverse forwarding on every authorized USB device and re-applies it after reconnects. Only raw telemetry JSON travels over the tunnel; the server binds to 127.0.0.1 unless Wi-Fi fallback is explicitly enabled.",
                        color = palette.textSecondary,
                        fontFamily = InstrumentDisplayFamily,
                        fontSize = 9.sp,
                        lineHeight = 13.sp,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        InfoBadge("USB ENDPOINT", "127.0.0.1:8765", palette, Modifier.weight(1f))
                        InfoBadge("FRAME STREAM", "10 Hz", palette, Modifier.weight(1f))
                        InfoBadge("HARDWARE", "1 Hz", palette, Modifier.weight(1f))
                    }
                }
            }
        }
    }
    }
}

@Composable
private fun SettingsPanel(
    title: String,
    palette: InstrumentPalette,
    content: @Composable () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(PanelShape)
            .background(palette.surface)
            .border(1.dp, palette.border, PanelShape)
            .padding(12.dp),
    ) {
        Text(
            text = title,
            color = palette.gpuAccent,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 8.sp,
            letterSpacing = 1.5.sp,
        )
        Spacer(modifier = Modifier.height(8.dp))
        content()
    }
}

@Composable
private fun SettingLabel(text: String, palette: InstrumentPalette) {
    Text(
        text = text,
        color = palette.textSecondary,
        fontFamily = InstrumentDisplayFamily,
        fontWeight = FontWeight.SemiBold,
        fontSize = 7.5.sp,
        letterSpacing = 1.1.sp,
    )
}

@Composable
private fun ThemeOption(
    title: String,
    subtitle: String,
    gpuColor: Color,
    cpuColor: Color,
    selected: Boolean,
    palette: InstrumentPalette,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(11.dp))
            .background(if (selected) palette.surfaceElevated else palette.background.copy(alpha = 0.35f))
            .border(1.dp, if (selected) palette.gpuAccent else palette.border, RoundedCornerShape(11.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 9.dp, vertical = 7.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            Box(modifier = Modifier.size(8.dp).clip(CircleShape).background(gpuColor))
            Box(modifier = Modifier.size(8.dp).clip(CircleShape).background(cpuColor))
        }
        Spacer(modifier = Modifier.height(5.dp))
        Text(
            text = title,
            color = palette.textPrimary,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 9.sp,
        )
        Text(
            text = subtitle,
            color = palette.textSecondary,
            fontFamily = InstrumentDisplayFamily,
            fontSize = 6.8.sp,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun ColorSwatches(
    choices: List<Pair<String?, String>>,
    selected: String?,
    palette: InstrumentPalette,
    onSelect: (String?) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        choices.forEach { (hex, label) ->
            val normalized = hex?.uppercase()
            val isSelected = normalized == selected || (normalized == null && selected == null)
            val color = parseInstrumentHex(normalized) ?: palette.textSecondary
            Row(
                modifier = Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(50))
                    .background(if (isSelected) palette.surfaceElevated else Color.Transparent)
                    .border(1.dp, if (isSelected) palette.textPrimary else palette.border, RoundedCornerShape(50))
                    .clickable { onSelect(normalized) }
                    .padding(horizontal = 5.dp, vertical = 5.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                Box(
                    modifier = Modifier
                        .size(9.dp)
                        .clip(CircleShape)
                        .background(color)
                        .border(1.dp, palette.textPrimary.copy(alpha = 0.25f), CircleShape),
                )
                Spacer(modifier = Modifier.width(4.dp))
                Text(
                    text = label,
                    color = palette.textSecondary,
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.Medium,
                    fontSize = 6.8.sp,
                    maxLines = 1,
                )
            }
        }
    }
}

@Composable
private fun <T> ChoiceChips(
    options: List<Pair<T, String>>,
    selected: T,
    palette: InstrumentPalette,
    onSelect: (T) -> Unit,
) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        options.forEach { (value, label) ->
            val isSelected = value == selected
            Box(
                modifier = Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(50))
                    .background(if (isSelected) palette.gpuAccent.copy(alpha = 0.16f) else palette.surfaceElevated)
                    .border(1.dp, if (isSelected) palette.gpuAccent else palette.border, RoundedCornerShape(50))
                    .clickable { onSelect(value) }
                    .padding(horizontal = 8.dp, vertical = 7.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = label,
                    color = if (isSelected) palette.textPrimary else palette.textSecondary,
                    fontFamily = InstrumentDisplayFamily,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 7.3.sp,
                    letterSpacing = 0.7.sp,
                    maxLines = 1,
                )
            }
        }
    }
}

@Composable
private fun SettingsToggleRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    palette: InstrumentPalette,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = palette.textPrimary,
                fontFamily = InstrumentDisplayFamily,
                fontWeight = FontWeight.Medium,
                fontSize = 9.5.sp,
            )
            Text(
                text = subtitle,
                color = palette.textSecondary,
                fontFamily = InstrumentDisplayFamily,
                fontSize = 7.8.sp,
            )
        }
        Switch(
            checked = checked,
            onCheckedChange = onCheckedChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = palette.background,
                checkedTrackColor = palette.gpuAccent,
                uncheckedThumbColor = palette.textSecondary,
                uncheckedTrackColor = palette.grid,
                uncheckedBorderColor = palette.border,
            ),
            modifier = Modifier.height(30.dp),
        )
    }
}

@Composable
private fun InfoBadge(label: String, value: String, palette: InstrumentPalette, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(9.dp))
            .background(palette.surfaceElevated)
            .padding(horizontal = 8.dp, vertical = 6.dp),
    ) {
        Text(
            text = label,
            color = palette.textSecondary,
            fontFamily = InstrumentDisplayFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 6.5.sp,
            letterSpacing = 0.9.sp,
        )
        Text(
            text = value,
            color = palette.textPrimary,
            fontFamily = InstrumentNumericFamily,
            fontWeight = FontWeight.SemiBold,
            fontSize = 9.sp,
        )
    }
}
