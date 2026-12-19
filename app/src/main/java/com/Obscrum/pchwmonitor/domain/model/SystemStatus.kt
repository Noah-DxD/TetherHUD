package com.Obscrum.pchwmonitor.domain.model

import com.Obscrum.pchwmonitor.data.AppError
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class SystemStatus(
    val type: String = "status",
    val timestamp: Long,
    val available: Boolean = true,
    val error: String? = null,
    val pc: PcInfo? = null,
    val cpu: CpuInfo? = null,
    val gpu: GpuInfo? = null,
    val igpu: GpuInfo? = null,
    val ram: RamInfo? = null,
    val disk: DiskInfo? = null,
    val net: NetInfo? = null,
    val fans: List<FanInfo>? = null,
    val fps: FpsInfo? = null,
)

@Serializable
data class PcInfo(
    val name: String? = null,
    val os: String? = null,
    val source: String? = null,
)

@Serializable
data class CpuInfo(
    val name: String? = null,
    @SerialName("usagePct") val usagePct: Float? = null,
    @SerialName("tempC") val tempC: Float? = null,
    @SerialName("clockMhz") val clockMhz: Float? = null,
    @SerialName("powerW") val powerW: Float? = null,
    val loads: List<Float>? = null,
)

@Serializable
data class GpuInfo(
    val name: String? = null,
    @SerialName("usagePct") val usagePct: Float? = null,
    @SerialName("tempC") val tempC: Float? = null,
    @SerialName("hotspotC") val hotspotC: Float? = null,
    @SerialName("vramUsedMb") val vramUsedMb: Float? = null,
    @SerialName("vramTotalMb") val vramTotalMb: Float? = null,
    @SerialName("coreClockMhz") val coreClockMhz: Float? = null,
    @SerialName("memClockMhz") val memClockMhz: Float? = null,
    @SerialName("powerW") val powerW: Float? = null,
)

@Serializable
data class RamInfo(
    @SerialName("usedGb") val usedGb: Float? = null,
    @SerialName("totalGb") val totalGb: Float? = null,
    @SerialName("usagePct") val usagePct: Float? = null,
    @SerialName("clockMhz") val clockMhz: Float? = null,
)

@Serializable
data class FanInfo(
    val label: String? = null,
    val rpm: Float? = null,
)

@Serializable
data class DiskInfo(
    @SerialName("usagePct") val usagePct: Float? = null,
    @SerialName("readMbPerSec") val readMbPerSec: Float? = null,
    @SerialName("writeMbPerSec") val writeMbPerSec: Float? = null,
)

@Serializable
data class NetInfo(
    @SerialName("downloadMbPerSec") val downloadMbPerSec: Float? = null,
    @SerialName("uploadMbPerSec") val uploadMbPerSec: Float? = null,
)

@Serializable
data class FpsInfo(
    val name: String? = null,
    val current: Float? = null,
    val avg: Float? = null,
    val min: Float? = null,
    val max: Float? = null,
    @SerialName("onePercentLow") val onePercentLow: Float? = null,
    @SerialName("pointOnePercentLow") val pointOnePercentLow: Float? = null,
    @SerialName("frameTimeMs") val frameTimeMs: Float? = null,
    @SerialName("frameTimePeakMs") val frameTimePeakMs: Float? = null,
    @SerialName("graphFrameMs") val graphFrameMs: Float? = null,
    @SerialName("graphPeakMs") val graphPeakMs: Float? = null,
    @SerialName("frameTimeP50Ms") val frameTimeP50Ms: Float? = null,
    @SerialName("frameTimeP95Ms") val frameTimeP95Ms: Float? = null,
    @SerialName("frameTimeP99Ms") val frameTimeP99Ms: Float? = null,
    @SerialName("frameTimeP999Ms") val frameTimeP999Ms: Float? = null,
    @SerialName("stutterPct") val stutterPct: Float? = null,
    @SerialName("stutterCount") val stutterCount: Int? = null,
    @SerialName("stutterThresholdMs") val stutterThresholdMs: Float? = null,
    @SerialName("displayedFps") val displayedFps: Float? = null,
    @SerialName("windowSeconds") val windowSeconds: Float? = null,
    @SerialName("sampleId") val sampleId: Long? = null,
    val streamId: Long? = null,
)

@Serializable
data class FrameMessage(
    val type: String = "frame",
    val timestamp: Long,
    val fps: FpsInfo,
)

@Serializable
data class WelcomeInfo(
    val type: String = "welcome",
    @SerialName("intervalMs") val intervalMs: Int,
    @SerialName("frameIntervalMs") val frameIntervalMs: Int = 100,
    @SerialName("protocolVersion") val protocolVersion: Int = 1,
    @SerialName("serverName") val serverName: String,
    val source: String,
    @SerialName("pcName") val pcName: String? = null,
)

sealed class WsMessage {
    data class Welcome(val info: WelcomeInfo) : WsMessage()
    data class Status(val status: SystemStatus) : WsMessage()
    data class Frame(val timestampMs: Long, val fps: FpsInfo) : WsMessage()
    data class Pong(val id: Long) : WsMessage()
    data class ParseFailure(val source: String, val reason: String, val error: AppError? = null) : WsMessage()
    data class CertUntrusted(val certHash: String, val serverName: String?) : WsMessage()
}
