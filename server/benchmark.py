"""Reproducible server benchmark: upstream vs current, idle and connected.

Example:
    python benchmark.py --baseline-dir ../work/baseline/server --scenario simulation --duration 12 --out ../outputs/benchmarks/simulation.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psutil
import websockets


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(pct / 100.0 * len(ordered)) - 1))
    return ordered[index]


def process_tree(pid: int) -> list[psutil.Process]:
    try:
        root = psutil.Process(pid)
        return [root, *root.children(recursive=True)]
    except psutil.Error:
        return []


def snapshot_resources(pid: int) -> dict[str, float]:
    cpu = 0.0
    rss = 0.0
    for process in process_tree(pid):
        try:
            times = process.cpu_times()
            cpu += times.user + times.system
            rss += process.memory_info().rss
        except psutil.Error:
            continue
    return {"cpuSeconds": cpu, "rssMb": rss / (1024.0 * 1024.0)}


def wait_healthy(port: int, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if payload.get("ok"):
                    return payload
        except Exception as exc:
            last_error = exc
        time.sleep(0.15)
    raise RuntimeError(f"server on port {port} did not become healthy: {last_error}")


async def drive_client(port: int, token: str, duration: float, measure_ping: bool) -> dict:
    uri = f"ws://127.0.0.1:{port}/ws"
    counts: dict[str, int] = {}
    frame_arrivals: list[float] = []
    latency_ms: list[float] = []
    total_bytes = 0
    first_payload = None
    started = time.perf_counter()
    deadline = started + duration
    async with websockets.connect(uri, max_size=2**20) as ws:
        await ws.send(json.dumps({"type": "auth", "token": token}))
        next_ping = started + 0.2 if measure_ping else float("inf")
        pending_ping: float | None = None
        while True:
            now = time.perf_counter()
            if now >= deadline:
                break
            if measure_ping and pending_ping is None and now >= next_ping:
                pending_ping = time.perf_counter()
                await ws.send(json.dumps({"type": "ping", "id": int(pending_ping * 1000)}))
                next_ping = now + 0.5
            timeout = max(0.01, min(deadline - time.perf_counter(), 0.25))
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
            except asyncio.TimeoutError:
                continue
            received = time.perf_counter()
            total_bytes += len(raw.encode("utf-8"))
            message = json.loads(raw)
            kind = message.get("type", "unknown")
            counts[kind] = counts.get(kind, 0) + 1
            if kind == "pong":
                if pending_ping is not None:
                    latency_ms.append((received - pending_ping) * 1000.0)
                    pending_ping = None
            elif kind == "frame":
                frame_arrivals.append(received)
                if first_payload is None:
                    first_payload = {"type": "frame", "fps": {key: message.get("fps", {}).get(key) for key in ("name", "current", "avg", "onePercentLow", "pointOnePercentLow", "frameTimeP999Ms", "displayedFps")}}
            elif kind == "status" and first_payload is None:
                first_payload = {"type": "status", "source": message.get("pc", {}).get("source") if message.get("pc") else None}
    elapsed = time.perf_counter() - started
    intervals_ms = [(b - a) * 1000.0 for a, b in zip(frame_arrivals, frame_arrivals[1:])]
    return {
        "durationSeconds": round(elapsed, 3),
        "messageCounts": counts,
        "bytes": total_bytes,
        "bytesPerSecond": round(total_bytes / elapsed, 1),
        "frameIntervals": {
            "count": len(intervals_ms),
            "meanMs": round(statistics.fmean(intervals_ms), 2) if intervals_ms else None,
            "p95Ms": round(percentile(intervals_ms, 95), 2) if intervals_ms else None,
            "maxMs": round(max(intervals_ms), 2) if intervals_ms else None,
        },
        "pingRtt": {
            "samples": len(latency_ms),
            "p50Ms": round(percentile(latency_ms, 50), 3) if latency_ms else None,
            "p95Ms": round(percentile(latency_ms, 95), 3) if latency_ms else None,
            "maxMs": round(max(latency_ms), 3) if latency_ms else None,
        },
        "samplePayload": first_payload,
    }


def kill_tree(pid: int) -> None:
    processes = process_tree(pid)
    for process in reversed(processes):
        try:
            process.terminate()
        except psutil.Error:
            pass
    gone, alive = psutil.wait_procs(processes, timeout=3.0)
    for process in alive:
        try:
            process.kill()
        except psutil.Error:
            pass


def run_one(
    *,
    label: str,
    server_dir: Path,
    port: int,
    scenario: str,
    duration: float,
    idle_duration: float,
    token: str,
    presentmon: Path | None,
    hardware_lhm_dir: Path,
) -> dict:
    candidate = label == "candidate"
    args = [sys.executable, str(server_dir / "cli.py"), "--port", str(port), "--token", token]
    if scenario == "simulation":
        args.append("--simulate")
    if candidate:
        args += ["--no-usb", "--interval", "1000", "--frame-interval", "100"]

    env = os.environ.copy()
    if scenario == "hardware":
        lhm_dir = hardware_lhm_dir
        env["LHMDIR"] = str(lhm_dir)
        env["PATH"] = str(lhm_dir / "runtimes" / "win-x64" / "native") + os.pathsep + env.get("PATH", "")
        if not candidate and presentmon is not None:
            target = server_dir / "presentmon" / "PresentMon64.exe"
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(presentmon, target)

    log_dir = Path(__file__).resolve().parent.parent / "work" / "benchmark-logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{scenario}-{label}.log"
    log_handle = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(args, cwd=server_dir, env=env, stdout=log_handle, stderr=subprocess.STDOUT)
    try:
        health = wait_healthy(port)
        time.sleep(2.0)
        idle_start = snapshot_resources(proc.pid)
        idle_t0 = time.monotonic()
        time.sleep(idle_duration)
        idle_end = snapshot_resources(proc.pid)
        idle_elapsed = time.monotonic() - idle_t0

        connected_start = snapshot_resources(proc.pid)
        client_t0 = time.monotonic()
        client = asyncio.run(drive_client(port, token, duration, measure_ping=candidate))
        connected_elapsed = time.monotonic() - client_t0
        connected_end = snapshot_resources(proc.pid)

        return {
            "label": label,
            "scenario": scenario,
            "health": health,
            "idle": {
                "durationSeconds": round(idle_elapsed, 3),
                "cpuPercentOneCore": round((idle_end["cpuSeconds"] - idle_start["cpuSeconds"]) / idle_elapsed * 100.0, 3),
                "rssMb": round(idle_end["rssMb"], 2),
            },
            "connected": {
                **client,
                "cpuPercentOneCore": round((connected_end["cpuSeconds"] - connected_start["cpuSeconds"]) / connected_elapsed * 100.0, 3),
                "rssMb": round(connected_end["rssMb"], 2),
            },
            "log": str(log_path),
        }
    finally:
        kill_tree(proc.pid)
        try:
            proc.wait(timeout=3)
        except Exception:
            pass
        if scenario == "hardware" and presentmon is not None:
            exe = (server_dir / "presentmon" / "PresentMon64.exe") if candidate else presentmon
            session_name = f"TetherHUDTelemetry-{port}" if candidate else "PresentMon"
            try:
                subprocess.run(
                    [str(exe), "--session_name", session_name, "--terminate_existing_session"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=4.0,
                )
            except Exception:
                pass
        log_handle.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--candidate-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--scenario", choices=("simulation", "hardware"), default="simulation")
    parser.add_argument("--duration", type=float, default=12.0)
    parser.add_argument("--idle-duration", type=float, default=8.0)
    parser.add_argument("--port-base", type=int, default=8770)
    parser.add_argument("--token", default="benchmark-token")
    parser.add_argument("--presentmon", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    baseline_dir = args.baseline_dir.resolve()
    candidate_dir = args.candidate_dir.resolve()
    token = args.token
    results = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "scenario": args.scenario,
        "durationSeconds": args.duration,
        "notes": [
            "CPU percentages are percent of one logical CPU, summed over the Python process and its children.",
            "Baseline is unmodified origin/main 7d2e6c3; runs are sequential.",
            "RSS includes PresentMon child when active; shared OS pages may be counted per process.",
        ],
        "runs": [],
    }
    for offset, (label, directory) in enumerate((("baseline", baseline_dir), ("candidate", candidate_dir))):
        result = run_one(
            label=label,
            server_dir=directory,
            port=args.port_base + offset,
            scenario=args.scenario,
            duration=args.duration,
            idle_duration=args.idle_duration,
            token=token,
            presentmon=args.presentmon,
            hardware_lhm_dir=candidate_dir / "vendor" / "lhm-0.9.6",
        )
        results["runs"].append(result)
        print(json.dumps(result, ensure_ascii=False))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
