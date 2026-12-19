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
import kotlinx.serialization.json.JsonPrimitive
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
    @Volatile private var ws: WebSocket? = null
    private var generation = 0L
    private var pingJob: Job? = null
    private val pingSentId = AtomicLong(0L)

    @Synchronized
    override fun connect(url: String, token: String?) {
        if (job?.isActive == true) return
        val attempt = ++generation
        job = scope.launch { connectLoop(url, token, attempt) }
    }

    @Synchronized
    override fun disconnect() {
        generation++
        job?.cancel()
        job = null
        val old = ws
        reset()
        old?.cancel()
    }

    private fun reset() {
        ws = null
        pingJob?.cancel()
        pingJob = null
        pingSentId.set(0L)
        _latencyMs.value = null
        _connectionState.value = ConnectionState.DISCONNECTED
    }

    private suspend fun connectLoop(url: String, token: String?, attempt: Long) {
        val loopback = url.startsWith("ws://127.0.0.1:") || url.startsWith("ws://localhost:")
        val initial = if (loopback) 350L else 1000L
        val maximum = if (loopback) 2_000L else 30_000L
        var backoff = initial
        val request = try {
            Request.Builder().url(url).build()
        } catch (_: IllegalArgumentException) {
            _messages.tryEmit(WsMessage.ParseFailure("socket", "Invalid address", error = AppError.AddressInvalid))
            return
        }
        while (true) {
            val ended = CompletableDeferred<Boolean>()
            synchronized(this) {
                if (attempt != generation) return
                _connectionState.value = ConnectionState.CONNECTING
                try {
                    ws = (_trustedClient ?: okHttp).newWebSocket(request, listener(token, ended))
                } catch (_: Exception) {
                    reset()
                    _messages.tryEmit(WsMessage.ParseFailure("socket", "Connect failed", error = AppError.ConnectFailed))
                    ended.complete(false)
                }
            }
            // Only a successful protocol handshake resets the retry delay.
            if (ended.await()) backoff = initial
            delay(backoff)
            backoff = (backoff * 2).coerceAtMost(maximum)
        }
    }

    private fun listener(token: String?, ended: CompletableDeferred<Boolean>) = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            synchronized(this@WebSocketClient) {
                if (ws !== webSocket) return
                if (!token.isNullOrBlank()) {
                    webSocket.send("""{"type":"auth","token":${JsonPrimitive(token)}}""")
                }
                pingJob = scope.launch {
                    // A socket that upgrades but never sends telemetry must be retried.
                    delay(7_000L)
                    if (ws === webSocket && _connectionState.value == ConnectionState.CONNECTING) webSocket.cancel()
                }
            }
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            val message = parser.parse(text)
            synchronized(this@WebSocketClient) {
                if (ws !== webSocket) return
                if (message is WsMessage.Welcome || message is WsMessage.Status) {
                    if (_connectionState.value != ConnectionState.CONNECTED) {
                        _connectionState.value = ConnectionState.CONNECTED
                        startPing(webSocket)
                    }
                }
                if (message is WsMessage.Pong) {
                    val sent = pingSentId.get()
                    if (sent == message.id) _latencyMs.value = (SystemClock.elapsedRealtime() - sent).coerceAtLeast(0L)
                } else {
                    _messages.tryEmit(message)
                }
            }
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            webSocket.close(1000, null)
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            synchronized(this@WebSocketClient) {
                if (ws !== webSocket) return
                if (t is SSLHandshakeException || t is SSLPeerUnverifiedException) {
                    response?.handshake?.peerCertificates?.firstOrNull()?.let {
                        _messages.tryEmit(WsMessage.CertUntrusted(computeSpkiPin(it), null))
                    }
                }
                _messages.tryEmit(WsMessage.ParseFailure("socket", t.message ?: "Socket failure", error = AppError.SocketFailure))
                finish()
            }
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
            synchronized(this@WebSocketClient) {
                if (ws !== webSocket) return
                if (code == 1008) {
                    _messages.tryEmit(WsMessage.ParseFailure("auth", "Check the server token", error = AppError.TokenRequired))
                }
                finish()
            }
        }

        private fun finish() {
            val authenticated = _connectionState.value == ConnectionState.CONNECTED
            reset()
            ended.complete(authenticated)
        }
    }

    private fun startPing(webSocket: WebSocket) {
        pingJob?.cancel()
        pingJob = scope.launch {
            delay(150L)
            while (ws === webSocket) {
                val id = SystemClock.elapsedRealtime()
                pingSentId.set(id)
                if (!webSocket.send("""{"type":"ping","id":$id}""")) break
                delay(2_000L)
            }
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
            .followRedirects(false)
            .followSslRedirects(false)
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
                    serverCert.checkValidity()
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
