import asyncio
import json
import sys

import websockets


async def main() -> None:
    uri = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8765/ws"
    token = sys.argv[2] if len(sys.argv) > 2 else None
    async with websockets.connect(uri) as ws:
        if token:
            await ws.send(json.dumps({"type": "auth", "token": token}))
        welcome = json.loads(await ws.recv())
        assert welcome["type"] == "welcome", f"expected welcome, got {welcome}"
        assert welcome["intervalMs"] > 0
        print(f"welcome: server={welcome['serverName']} source={welcome['source']}")

        await ws.send(json.dumps({"type": "ping", "id": 4242}))
        got = []
        frames = []
        pong = False
        while len(got) < 3:
            msg = json.loads(await ws.recv())
            if msg["type"] == "pong":
                pong = msg.get("id") == 4242
                continue
            if msg["type"] == "frame":
                frames.append(msg)
                fps = msg["fps"]
                assert fps["current"] is not None and fps["onePercentLow"] is not None
                assert fps["pointOnePercentLow"] is not None and fps["graphPeakMs"] is not None
                continue
            assert msg["type"] == "status", f"expected status, got {msg['type']}"
            assert msg["available"] is True
            for section in ("cpu", "gpu", "ram", "pc"):
                assert section in msg, f"missing {section}"
            got.append(msg)
        assert pong, "application ping/pong did not complete"
        if welcome.get("source") == "simulator" or "--require-frames" in sys.argv:
            assert frames, "server did not emit independent frame messages"
        print(
            f"status x{len(got)} ok: cpu.tempC={got[-1]['cpu']['tempC']} "
            f"gpu.hotspotC={got[-1]['gpu']['hotspotC']} ram.usagePct={got[-1]['ram']['usagePct']}"
        )
        if frames:
            print(f"frame messages x{len(frames)} ok: current={frames[-1]['fps']['current']} display={frames[-1]['fps']['displayedFps']} p99.9={frames[-1]['fps']['frameTimeP999Ms']} ms")
        else:
            print("frame stream idle: no presenting application matched (FPS correctly reported unavailable)")
        print("SMOKE TEST PASSED")


asyncio.run(main())
