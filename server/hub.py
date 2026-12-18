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
    ):
        self._sample = sample
        self._interval = max(0.05, interval_ms / 1000.0)
        self._frame_sample = frame_sample
        self._frame_interval = max(0.05, frame_interval_ms / 1000.0)
        self._send_timeout = send_timeout
        self._clients: set[WebSocket] = set()
        self._sending: set[WebSocket] = set()
        self._last_error_at = 0.0
        self._wake = asyncio.Event()

    def register(self, ws: WebSocket) -> None:
        self._clients.add(ws)
        self._wake.set()

    def unregister(self, ws: WebSocket) -> None:
        self._clients.discard(ws)
        self._sending.discard(ws)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def tick_forever(self) -> None:
        next_slow = 0.0
        next_fast = 0.0
        while True:
            if not self._clients:
                next_slow = 0.0
                next_fast = 0.0
                self._wake.clear()
                if self._clients:
                    continue
                await self._wake.wait()
                continue

            now = time.monotonic()
            due: list[float] = []
            if next_slow == 0.0 or now >= next_slow:
                await self._broadcast_current()
                next_slow = time.monotonic() + self._interval
                due.append(next_slow)
            if self._frame_sample is not None and (next_fast == 0.0 or now >= next_fast):
                await self._broadcast_frame()
                next_fast = time.monotonic() + self._frame_interval
                due.append(next_fast)
            if not due:
                due.extend((next_slow, next_fast if self._frame_sample is not None else next_slow))

            delay = max(0.005, min(due) - time.monotonic())
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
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
        # Snapshot clients; skip any currently mid-send to avoid concurrent writes.
        clients = [ws for ws in list(self._clients) if ws not in self._sending]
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
        self._sending.add(ws)
        try:
            await asyncio.wait_for(ws.send_text(payload), timeout=self._send_timeout)
            return True
        except asyncio.TimeoutError:
            logger.warning("slow client timed out, disconnecting")
            try:
                await ws.close(code=1008, reason="slow client")
            except Exception:
                pass
            return False
        except Exception as exc:
            logger.debug("send failed, dropping client: %s", exc)
            return False
        finally:
            self._sending.discard(ws)
