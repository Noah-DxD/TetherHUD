import asyncio
import logging
import time

from fastapi import WebSocket

from schema import FrameMessage

logger = logging.getLogger("pchw.hub")


class Hub:
    """Own the client set and decouple slow sensors from high-rate frame data.

    When ``frame_sample`` is supplied, full ``status`` messages are emitted at
    ``interval_ms`` while compact ``frame`` messages are emitted independently
    at ``frame_interval_ms``.  No sampling happens while there are zero clients.
    """

    def __init__(
        self,
        sample,
        interval_ms: int = 1000,
        send_timeout: float = 2.0,
        *,
        frame_sample=None,
        frame_interval_ms: int = 100,
        on_idle=None,
    ):
        self._sample = sample
        self._interval = max(0.05, interval_ms / 1000.0)
        self._frame_sample = frame_sample
        self._frame_interval = max(0.05, frame_interval_ms / 1000.0)
        self._send_timeout = send_timeout
        self._clients: set[WebSocket] = set()
        self._idle = on_idle
        self._last_error_at = 0.0
        self._wake = asyncio.Event()
        self._empty = asyncio.Event()

    def register(self, ws: WebSocket) -> None:
        self._clients.add(ws)
        self._empty.clear()
        self._wake.set()

    def unregister(self, ws: WebSocket) -> None:
        self._clients.discard(ws)
        if not self._clients:
            self._wake.clear()
            self._empty.set()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def tick_forever(self) -> None:
        # A slow sensor, failed request or retry must not move the frame deadline.
        async with asyncio.TaskGroup() as group:
            group.create_task(self._periodic(self._broadcast_current, self._interval))
            if self._frame_sample is not None:
                group.create_task(self._periodic(self._broadcast_frame, self._frame_interval, self._idle))

    async def _periodic(self, send, interval, on_idle=None):
        deadline = 0.0
        while True:
            if not self._clients:
                if deadline and on_idle:
                    try:
                        await asyncio.wait_for(self._wake.wait(), timeout=3.0)
                    except asyncio.TimeoutError:
                        if not self._clients:
                            await asyncio.to_thread(on_idle)
                deadline = 0.0
                await self._wake.wait()
                continue
            now = time.monotonic()
            deadline = deadline or now
            try:
                await send()
            except Exception:
                logger.exception("telemetry update failed")
            deadline += interval
            now = time.monotonic()
            if deadline <= now:
                deadline = now + interval  # skip missed ticks, never catch up in a burst
            try:
                await asyncio.wait_for(self._empty.wait(), timeout=deadline - now)
            except asyncio.TimeoutError:
                pass

    async def _broadcast_current(self) -> None:
        if not self._clients:
            return
        message = await asyncio.to_thread(self._sample)
        if not message.available and time.monotonic() - self._last_error_at < 5.0:
            return
        if not message.available:
            self._last_error_at = time.monotonic()
            logger.warning("data source unavailable: %s", message.error)
        payload = message.model_dump_json()
        await self._broadcast_payload(payload)

    async def _broadcast_frame(self) -> None:
        if not self._clients or self._frame_sample is None:
            return
        fps = await asyncio.to_thread(self._frame_sample)
        if fps is None:
            return
        payload = FrameMessage(timestamp=int(time.time()), fps=fps).model_dump_json()
        await self._broadcast_payload(payload)

    async def _broadcast_payload(self, payload: str) -> None:
        # Production sockets serialize writes in _LockedSocket. Never drop a
        # whole status packet just because the other timer fired simultaneously.
        clients = list(self._clients)
        if not clients:
            return
        results = await asyncio.gather(
            *(self._send_one(ws, payload) for ws in clients),
            return_exceptions=True,
        )
        for ws, result in zip(clients, results):
            if isinstance(result, BaseException):
                logger.debug("client send crashed: %r", result)
                self.unregister(ws)
            elif result is False:
                self.unregister(ws)

    async def _send_one(self, ws: WebSocket, payload: str) -> bool:
        """Deliver one frame; False marks a dead connection."""
        try:
            await asyncio.wait_for(ws.send_text(payload), timeout=self._send_timeout)
            return True
        except asyncio.TimeoutError:
            logger.warning("slow client timed out, disconnecting")
            try:
                await asyncio.wait_for(ws.close(code=1013, reason="slow client"), self._send_timeout)
            except Exception:
                pass
            return False
        except Exception as exc:
            logger.debug("send failed, dropping client: %s", exc)
            return False
