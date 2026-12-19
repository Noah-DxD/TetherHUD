package com.Obscrum.pchwmonitor

import com.Obscrum.pchwmonitor.data.AppError
import com.Obscrum.pchwmonitor.data.local.HistoryStore
import com.Obscrum.pchwmonitor.data.network.ConnectionState
import com.Obscrum.pchwmonitor.data.network.WsClient
import com.Obscrum.pchwmonitor.domain.model.SystemStatus
import com.Obscrum.pchwmonitor.domain.model.WsMessage
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class MonitorController(
    private val client: WsClient,
    private val history: HistoryStore,
    private val scope: CoroutineScope,
    private val pcId: String = "default",
    private val recordIntervalMs: Long = 5_000L,
) {
    val connection: StateFlow<ConnectionState> = client.connectionState
    val latency: StateFlow<Long?> = client.latencyMs

    private val _status = MutableStateFlow<SystemStatus?>(null)
    val status: StateFlow<SystemStatus?> = _status.asStateFlow()

    private val _lastError = MutableStateFlow<AppError?>(null)
    val lastError: StateFlow<AppError?> = _lastError.asStateFlow()

    private val _certHash = MutableStateFlow<String?>(null)
    val certHash: StateFlow<String?> = _certHash.asStateFlow()

    private var currentUrl: String? = null
    private var currentToken: String? = null
    private var lastRecordedAt = Long.MIN_VALUE

    internal var startJob: Job? = null
    private var sensorExpiry: Job? = null
    private var frameExpiry: Job? = null
    private var sensorTimeout = 0L
    private var separateFrames = false

    private fun clearSamples() {
        sensorExpiry?.cancel()
        frameExpiry?.cancel()
        _status.value = null
    }

    private fun awaitSensors() {
        if (sensorTimeout == 0L) return
        sensorExpiry?.cancel()
        sensorExpiry = scope.launch {
            delay(sensorTimeout)
            val current = _status.value
            _status.value = SystemStatus(timestamp = current?.timestamp ?: 0L, available = false, fps = current?.fps)
            _lastError.value = AppError.DataUnavailable
        }
    }

    fun start() {
        if (startJob?.isActive == true) return
        startJob = scope.launch {
            launch {
                connection.collect { if (it != ConnectionState.CONNECTED) clearSamples() }
            }
            client.messages.collect { message ->
                when (message) {
                    is WsMessage.Status -> {
                        // A slow status read may complete after a newer frame. With
                        // protocol v2 only the independent frame stream owns live FPS.
                        _status.value = if (separateFrames) {
                            message.status.copy(fps = _status.value?.fps)
                        } else message.status
                        awaitSensors()
                        if (message.status.available) {
                            _lastError.value = null
                            val now = message.status.timestamp
                            val firstRecord = lastRecordedAt == Long.MIN_VALUE
                            if (firstRecord || now - lastRecordedAt >= recordIntervalMs) {
                                try {
                                    history.record(message.status, pcId)
                                    lastRecordedAt = now
                                } catch (e: Exception) {
                                    _lastError.value = AppError.HistoryWriteFailed
                                }
                            }
                        } else {
                            _lastError.value = message.status.error?.let { AppError.ServerMessage(it) } ?: AppError.DataUnavailable
                        }
                    }
                    is WsMessage.Frame -> {
                        val current = _status.value
                        _status.value = (current ?: SystemStatus(
                            timestamp = message.timestampMs,
                            available = true,
                        )).copy(
                            timestamp = maxOf(current?.timestamp ?: 0L, message.timestampMs),
                            fps = message.fps,
                        )
                        if (separateFrames) {
                            frameExpiry?.cancel()
                            frameExpiry = scope.launch {
                                delay(1_100)
                                _status.value = _status.value?.copy(fps = null)
                            }
                        }
                    }
                    is WsMessage.Welcome -> {
                        clearSamples()
                        _lastError.value = null
                        separateFrames = message.info.protocolVersion >= 2
                        sensorTimeout = (message.info.intervalMs * 3L).coerceIn(3_500L, 120_000L)
                        awaitSensors()
                    }
                    is WsMessage.Pong -> Unit
                    is WsMessage.ParseFailure -> _lastError.value = message.error ?: AppError.ServerMessage(message.reason)
                    is WsMessage.CertUntrusted -> _certHash.value = message.certHash
                }
            }
        }
    }

    fun connect(ip: String, port: Int, token: String? = null, useTls: Boolean = false, hostname: String? = null) {
        // If hostname is set (e.g. Cloudflare tunnel), use it directly
        val target = if (!hostname.isNullOrBlank()) {
            hostname.trim()
        } else {
            if (!isAllowedHost(ip)) {
                _lastError.value = AppError.AddressInvalid
                return
            }
            ip
        }
        val scheme = if (useTls) "wss" else "ws"
        val url = if (!hostname.isNullOrBlank()) {
            "$scheme://$target/ws"
        } else {
            "$scheme://$target:$port/ws"
        }
        if (url == currentUrl && token == currentToken) return
        currentUrl = url
        currentToken = token
        client.disconnect()
        client.connect(url, token)
    }

    fun disconnect() {
        clearSamples()
        currentUrl = null
        currentToken = null
        client.disconnect()
    }

    fun dispose() {
        startJob?.cancel()
        disconnect()
    }

    companion object {
        private fun isAllowedHost(host: String): Boolean {
            // Allow known hostnames (Cloudflare tunnels, localhost, etc.)
            val lower = host.lowercase()
            if (lower == "localhost" || lower.endsWith(".trycloudflare.com") ||
                lower.endsWith(".ts.net") || lower.endsWith(".netbird.cloud")
            ) return true
            // Allow private IPs
            val parts = host.split('.').map { it.toIntOrNull() ?: return false }
            if (parts.size != 4 || parts.any { it !in 0..255 }) return false
            val a = parts[0]
            val b = parts[1]
            return a == 10 || (a == 172 && b in 16..31) || (a == 192 && b == 168) || a == 127 ||
                (a == 100 && b in 64..127)
        }
    }

    suspend fun historySamples(start: Long) = history.history(start, pcId)
}
