import asyncio
import atexit
import hmac
import json
import logging
import platform
import sys
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from adapters.fps import PresentMonFps
from adapters.lhm import LhmAdapter
from adapters.lhm_lib import LhmLibAdapter
from adapters.simulator import Simulator
from adapters.system import SystemAdapter
from discovery import start_broadcast, stop_broadcast
from hub import Hub
from schema import StatusMessage, WelcomeMessage

logger = logging.getLogger("pchw.app")


class _LockedSocket:
    """Serialize hub broadcasts and application-level pong replies on one socket."""

    def __init__(self, ws: WebSocket):
        self._ws = ws
        self._lock = asyncio.Lock()

    async def send_text(self, payload: str) -> None:
        async with self._lock:
            await self._ws.send_text(payload)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        async with self._lock:
            await self._ws.close(code=code, reason=reason)


def _unavailable_sample() -> StatusMessage:
    return StatusMessage(timestamp=int(time.time()), available=False, error="LibreHardwareMonitorLib.dll not found")


def _lib_available() -> LhmLibAdapter | None:
    try:
        adapter = LhmLibAdapter()
        return adapter
    except Exception:
        return None


def _presentmon_path() -> str:
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).resolve().parent
    candidate = base / "PresentMon64.exe"
    if not candidate.exists():
        candidate = base / "presentmon" / "PresentMon64.exe"
    return str(candidate)


def build_app(
    *,
    simulate: bool = False,
    lhm_url: str = "http://127.0.0.1:8085/data.json",
    interval_ms: int = 1000,
    frame_interval_ms: int = 100,
    fps_window_s: float = 30.0,
    source: str = "auto",
    fps_process: str | None = None,
    token: str | None = None,
    auth_timeout: float = 5.0,
) -> FastAPI:
    if simulate:
        sim = Simulator()
        sample = sim.sample
        frame_sample = sim.sample_frame
        source_name = "simulator"
        pc_name = platform.node() or "SIM-PC"
    else:
        chosen = source
        lib_adapter = None
        if chosen == "auto":
            lib_adapter = _lib_available()
            chosen = "lib" if lib_adapter is not None else "http"
        if chosen == "lib":
            adapter = lib_adapter if lib_adapter is not None else _lib_available()
            if adapter is not None:
                sample = adapter.fetch
                source_name = "lhm-lib"
                atexit.register(adapter.close)
            else:
                sample = _unavailable_sample
                source_name = "lhm-lib"
                logger.warning("lhm-lib init failed; reporting unavailable")
        else:
            adapter = LhmAdapter(lhm_url=lhm_url)
            sample = adapter.fetch
            source_name = "librehardwaremonitor"
        pc_name = platform.node()

    if simulate:
        system_adapter = None
        fps_adapter = None
        base_sample = sample
    else:
        system_adapter = SystemAdapter()
        exe_path = _presentmon_path()
        fps_adapter = PresentMonFps(
            exe_path=exe_path,
            process_name=fps_process or None,
            window_s=fps_window_s,
            sample_interval_s=frame_interval_ms / 1000.0,
        )
        if not fps_adapter.start():
            fps_adapter = None
            frame_sample = None
            logger.warning("PresentMon unavailable; FPS disabled")
        else:
            frame_sample = fps_adapter.sample
            # Safety net: if the process crashes or is killed outright, the
            # PresentMon child (and its ETW session) must not outlive us.
            atexit.register(fps_adapter.stop)
        base_sample = sample

    def composite() -> StatusMessage:
        message = base_sample()
        if system_adapter is not None:
            disk, net = system_adapter.sample()
            message.disk = disk if message.disk is None else message.disk
            message.net = net if message.net is None else message.net
        if fps_adapter is not None:
            # peek() keeps the fast frame-sampling cursor under the hub's
            # control; slow status messages still carry a fresh snapshot for
            # compatibility with older clients.
            message.fps = fps_adapter.peek()
        return message

    hub = Hub(
        sample=composite,
        interval_ms=interval_ms,
        frame_sample=frame_sample,
        frame_interval_ms=frame_interval_ms,
    )
    app = FastAPI(title="PC HW Monitor bridge")
    app.state.hub = hub
    app.state.fps_process = fps_process
    app.state.fps_adapter = fps_adapter
    app.state.fps_active = fps_adapter is not None
    app.state.welcome = WelcomeMessage(
        intervalMs=interval_ms,
        frameIntervalMs=frame_interval_ms,
        protocolVersion=2,
        serverName=pc_name,
        source=source_name,
        pcName=pc_name,
    )
    app.state.simulate = simulate
    app.state.usb_supervisor = None
    app.state.bind_host = "127.0.0.1"
    app.state.wifi_fallback = False
    app.state.token = token
    app.state.auth_timeout = auth_timeout
    # Rate limiting: {ip: [timestamp, ...]} — max 10 connections per 60s
    app.state._conn_attempts: dict[str, list[float]] = {}
    app.state._MAX_CONNS_PER_MIN = 10
    app.state._RATE_WINDOW = 60.0

    @app.get("/health")
    async def health():
        supervisor = app.state.usb_supervisor
        return {
            "ok": True,
            "source": source_name,
            "clients": hub.client_count,
            "token_required": token is not None,
            "protocolVersion": 2,
            "frameIntervalMs": frame_interval_ms,
            "sensorIntervalMs": interval_ms,
            "bindHost": app.state.bind_host,
            "wifiFallback": app.state.wifi_fallback,
            "usb": supervisor.snapshot() if supervisor is not None else None,
        }

    async def _authenticated(ws: WebSocket) -> bool:
        try:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=app.state.auth_timeout)
        except (asyncio.TimeoutError, WebSocketDisconnect):
            return False
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return False
        return payload.get("type") == "auth" and hmac.compare_digest(
            str(payload.get("token", "")), str(app.state.token)
        )

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        if ws.headers.get("origin"):
            # Browser-based clients always send an Origin header; the Android
            # app and CLI tools do not. Reject browser origins to block CSWSH.
            await ws.close(code=1008)
            return
        # Rate limiting per client IP
        client_ip = ws.client.host if ws.client else "unknown"
        now = time.time()
        attempts = app.state._conn_attempts.setdefault(client_ip, [])
        # Prune old entries
        cutoff = now - app.state._RATE_WINDOW
        attempts[:] = [t for t in attempts if t > cutoff]
        if not attempts:
            app.state._conn_attempts.pop(client_ip, None)
        is_loopback = client_ip in ("127.0.0.1", "::1")
        if not is_loopback and len(attempts) >= app.state._MAX_CONNS_PER_MIN:
            logger.warning("rate limit: rejected connection from %s (%d in last %ds)",
                           client_ip, len(attempts), int(app.state._RATE_WINDOW))
            await ws.close(code=1008)
            return
        if not is_loopback:
            attempts.append(now)
        await ws.accept()
        if app.state.token is not None and not await _authenticated(ws):
            logger.warning("client rejected: missing or invalid auth token")
            await ws.close(code=1008)
            return
        socket = _LockedSocket(ws)
        await socket.send_text(app.state.welcome.model_dump_json())
        hub.register(socket)
        logger.info("client connected (%d total)", hub.client_count)
        try:
            while True:
                try:
                    raw = await ws.receive_text()
                except Exception:
                    break
                try:
                    payload = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    continue
                if isinstance(payload, dict) and payload.get("type") == "ping":
                    pong = json.dumps({"type": "pong", "id": payload.get("id")}, separators=(",", ":"))
                    try:
                        await socket.send_text(pong)
                    except Exception:
                        break
        except WebSocketDisconnect:
            pass
        finally:
            hub.unregister(socket)
            logger.info("client disconnected (%d total)", hub.client_count)

    return app


async def _run_forever(
    app: FastAPI,
    port: int,
    stop_event: threading.Event | None = None,
    ssl_cert: str | None = None,
    ssl_key: str | None = None,
    *,
    host: str = "127.0.0.1",
    wifi_fallback: bool = False,
    usb_supervisor=None,
) -> None:
    app.state.bind_host = host
    app.state.wifi_fallback = wifi_fallback
    app.state.usb_supervisor = usb_supervisor
    task = asyncio.create_task(app.state.hub.tick_forever())
    if usb_supervisor is not None:
        usb_supervisor.start()
    # LAN discovery is opt-in with the Wi-Fi fallback; USB-only mode stays
    # bound to loopback and sends no multicast/UDP packets.
    broadcast_thread = start_broadcast(port, app.state.welcome.serverName) if wifi_fallback else None
    monitor = None
    try:
        config = uvicorn.Config(
            app, host=host, port=port,
            log_level="info", log_config=None, access_log=False,
            ssl_keyfile=ssl_key, ssl_certfile=ssl_cert,
        )
        server = uvicorn.Server(config)
        if stop_event is not None:
            monitor = asyncio.create_task(_wait_for_stop(server, stop_event))
        await server.serve()
    finally:
        if monitor is not None:
            monitor.cancel()
        task.cancel()
        if broadcast_thread is not None:
            stop_broadcast(broadcast_thread)
        if usb_supervisor is not None:
            usb_supervisor.stop()
        if app.state.fps_adapter is not None:
            app.state.fps_adapter.stop()


async def _wait_for_stop(server: uvicorn.Server, stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        await asyncio.sleep(0.2)
    server.should_exit = True
