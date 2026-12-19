package com.Obscrum.pchwmonitor.data.network

import com.Obscrum.pchwmonitor.data.AppError
import com.Obscrum.pchwmonitor.domain.model.FrameMessage
import com.Obscrum.pchwmonitor.domain.model.SystemStatus
import com.Obscrum.pchwmonitor.domain.model.WelcomeInfo
import com.Obscrum.pchwmonitor.domain.model.WsMessage
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

object StatusParser {
    private val json = Json { ignoreUnknownKeys = true }

    fun parse(raw: String): WsMessage {
        return try {
            val payload = json.parseToJsonElement(raw).jsonObject
            val type = payload["type"]?.jsonPrimitive?.contentOrNull
            when (type) {
                "welcome" -> WsMessage.Welcome(json.decodeFromJsonElement(WelcomeInfo.serializer(), payload))
                "status" -> {
                    val status = json.decodeFromJsonElement(SystemStatus.serializer(), payload)
                    WsMessage.Status(status.copy(timestamp = status.timestamp * 1000L))
                }
                "frame" -> {
                    val frame = json.decodeFromJsonElement(FrameMessage.serializer(), payload)
                    WsMessage.Frame(
                        timestampMs = frame.timestamp * 1000L,
                        fps = frame.fps,
                    )
                }
                "pong" -> {
                    val id = payload["id"]?.jsonPrimitive?.contentOrNull?.toLongOrNull()
                        ?: return WsMessage.ParseFailure(raw, "pong missing id")
                    WsMessage.Pong(id)
                }
                else -> WsMessage.ParseFailure(
                    raw,
                    "unknown message type: $type",
                    error = type?.let { AppError.UnknownMessageType(it) },
                )
            }
        } catch (e: Exception) {
            WsMessage.ParseFailure(raw, e.message ?: e.javaClass.simpleName)
        }
    }
}
