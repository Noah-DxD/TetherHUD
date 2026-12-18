package com.Obscrum.pchwmonitor.data.network

import android.os.SystemClock
import com.Obscrum.pchwmonitor.data.AppError
import com.Obscrum.pchwmonitor.domain.model.WsMessage
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.security.MessageDigest
import java.security.cert.X509Certificate
import android.util.Base64
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

enum class ConnectionState { DISCONNECTED, CONNECTING, CONNECTED }

class WebSocketClient(
    private val parser: StatusParser = StatusParser,
    private val okHttp: OkHttpClient = defaultClient(),
    private val trustedCertHash: String? = null,
) : WsClient {
    private val _messages = MutableSharedFlow<WsMessage>(extraBufferCapacity = 64)
    override val messages: SharedFlow<WsMessage> = _messages.asSharedFlow()

    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    override val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private val _latencyMs = MutableStateFlow<Long?>(null)
    override val latencyMs: StateFlow<Long?> = _latencyMs.asStateFlow()

    private val _trustedClient: OkHttpClient? = if (trustedCertHash != null) buildTrustedClient(trustedCertHash) else null

    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private var job: Job? = null
    private var ws: WebSocket? = null
    private var closed = false
    private var pendingToken: String? = null
    private var pingJob: Job? = null
    private val pingSentId = AtomicLong(0L)

    override fun connect(url: String, token: String?) {
        if (job?.isActive == true) return
        pendingToken = token
        closed = false
        job = scope.launch { connectLoop(url) }
    }

    override fun disconnect() {
        closed = true
        job?.cancel()
        job = null
        ws?.close(1000, "user disconnect")
        ws = null
        pingJob?.cancel()
        pingJob = null
        _latencyMs.value = null
        _connectionState.value = ConnectionState.DISCONNECTED
    }

    private suspend fun connectLoop(url: String) {
        val loopback = url.contains("://127.0.0.1:") || url.contains("://localhost:")
        val initialBackoff = if (loopback) 350L else 1000L
        val maxBackoff = if (loopback) 2_000L else 30_000L
        var backoffMs = initialBackoff
        while (!closed) {
            _connectionState.value = ConnectionState.CONNECTING
            val opened = tryOpen(url)
            if (opened == null) {
                delay(backoffMs)
                backoffMs = (backoffMs * 2).coerceAtMost(maxBackoff)
                continue
            }
            val (socket, closedSignal) = opened
            ws = socket
            backoffMs = initialBackoff
            // Each socket owns its terminal signal. A late callback from a
            // previously closed socket can therefore never tear down the new
            // connection or cause a duplicate socket to be opened.
            closedSignal.await()
            ws = null
            // Apply backoff after any disconnection to avoid tight retry loops
            // (e.g. auth failure → connect → fail → connect → fail …)
            delay(backoffMs)
            backoffMs = (backoffMs * 2).coerceAtMost(maxBackoff)
        }
    }

    private fun tryOpen(url: String): Pair<WebSocket, CompletableDeferred<Unit>>? {
        return try {
            val client = _trustedClient ?: okHttp
            val request = Request.Builder().url(url).build()
            val closedSignal = CompletableDeferred<Unit>()
            val socket = client.newWebSocket(request, listener(closedSignal))
            socket to closedSignal
        } catch (e: Exception) {
            _messages.tryEmit(WsMessage.ParseFailure(url, e.message ?: "connect failed", error = AppError.ConnectFailed))
            null
        }
    }

    private fun listener(closedSignal: CompletableDeferred<Unit>) = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            _connectionState.value = ConnectionState.CONNECTED
            _latencyMs.value = null
            pendingToken?.takeIf { it.isNotBlank() }?.let { token ->
                val escaped = token.replace("\\", "\\\\").replace("\"", "\\\"")
                webSocket.send("""{"type":"auth","token":"$escaped"}""")
            }
            startPing(webSocket)
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            when (val message = parser.parse(text)) {
                is WsMessage.Pong -> {
                    val sent = pingSentId.get()
                    if (sent == message.id && ws === webSocket) {
                        _latencyMs.value = (SystemClock.elapsedRealtime() - sent).coerceAtLeast(0L)
                    }
                }
                else -> _messages.tryEmit(message)
            }
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            val peerCert = response?.handshake?.peerCertificates?.firstOrNull()
            when (t) {
                is SSLPeerUnverifiedException -> {
                    if (peerCert != null) {
                        val hash = computeSpkiPin(peerCert)
                        _messages.tryEmit(WsMessage.CertUntrusted(hash, null))
                    }
                }
                is SSLHandshakeException -> {
                    if (peerCert != null) {
                        val hash = computeSpkiPin(peerCert)
                        _messages.tryEmit(WsMessage.CertUntrusted(hash, null))
                    }
                }
            }
            _messages.tryEmit(WsMessage.ParseFailure("socket", t.message ?: "socket failure", error = AppError.SocketFailure))
            markDisconnected(webSocket)
            _connectionState.value = ConnectionState.DISCONNECTED
            closedSignal.complete(Unit)
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
            if (code == 1008) {
                _messages.tryEmit(WsMessage.ParseFailure("auth", "Token required — check server console for token", error = AppError.TokenRequired))
            }
            markDisconnected(webSocket)
            _connectionState.value = ConnectionState.DISCONNECTED
            closedSignal.complete(Unit)
        }
    }

    private fun startPing(webSocket: WebSocket) {
        pingJob?.cancel()
        pingJob = scope.launch {
            delay(150L)
            while (!closed && ws === webSocket) {
                val id = SystemClock.elapsedRealtime()
                pingSentId.set(id)
                if (!webSocket.send("""{"type":"ping","id":$id}""")) break
                delay(2_000L)
            }
        }
    }

    private fun markDisconnected(webSocket: WebSocket) {
        if (ws === webSocket) {
            pingJob?.cancel()
            pingJob = null
            pingSentId.set(0L)
            _latencyMs.value = null
        }
    }

    companion object {
        /**
         * Compute SPKI pin in the format OkHttp expects: sha256/<Base64-of-SPKI-SHA256>
         */
        fun computeSpkiPin(cert: java.security.cert.Certificate): String {
            val x509 = cert as X509Certificate
            val subjectPublicKeyInfo = x509.publicKey.encoded
            val spkiSha256 = MessageDigest.getInstance("SHA-256").digest(subjectPublicKeyInfo)
            return "sha256/" + Base64.encodeToString(spkiSha256, Base64.NO_WRAP)
        }

        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .pingInterval(15, TimeUnit.SECONDS)
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.MILLISECONDS)
            .build()

        /**
         * Build a client that trusts only a specific certificate identified by its
         * SPKI pin (sha256/<Base64>). Uses a custom TrustManager that validates
         * the server cert matches the pinned hash, instead of CertificatePinner
         * which doesn't work with self-signed certificates.
         */
        fun buildTrustedClient(spkiPin: String): OkHttpClient {
            val trustManager = object : X509TrustManager {
                override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                    // Not a server — not needed
                }

                override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                    if (chain == null || chain.isEmpty()) {
                        throw SSLPeerUnverifiedException("No server certificate presented")
                    }
                    val serverCert = chain[0]
                    // Verify SPKI pin — this IS the trust decision for self-signed certs
                    val serverPin = computeSpkiPin(serverCert)
                    if (serverPin != spkiPin) {
                        throw SSLPeerUnverifiedException(
                            "Certificate SPKI pin mismatch: expected sha256/$spkiPin, got sha256/$serverPin"
                        )
                    }
                }

                override fun getAcceptedIssuers(): Array<X509Certificate> = arrayOf()
            }

            val sslContext = SSLContext.getInstance("TLS").apply {
                init(null, arrayOf<TrustManager>(trustManager), null)
            }

            return defaultClient().newBuilder()
                .sslSocketFactory(sslContext.socketFactory, trustManager)
                .hostnameVerifier { _, _ -> true } // SPKI pin provides auth; skip hostname check
                .build()
        }
    }
}
