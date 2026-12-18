"""Download and verify the official Windows telemetry runtime components.

The binaries are deliberately not committed to git.  The USB launcher invokes
this module on first run so a source checkout is usable without a manual hunt
for LibreHardwareMonitor and PresentMon releases.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent

PRESENTMON = {
    "url": "https://github.com/GameTechDev/PresentMon/releases/download/v2.6.1/PresentMon-2.6.1-x64.exe",
    "sha256": "809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a",
    "size": 980320,
}

LHM = {
    "url": "https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip",
    "sha256": "086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download_verified(url: str, expected_sha: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "PcTelemetryBootstrap/1.0"})
    with tempfile.NamedTemporaryFile(prefix=destination.name + ".", suffix=".part", dir=destination.parent, delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        with urllib.request.urlopen(request, timeout=45) as response, temp_path.open("wb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        actual = _sha256(temp_path)
        if actual.lower() != expected_sha.lower():
            raise RuntimeError(f"SHA-256 mismatch for {url}: expected {expected_sha}, got {actual}")
        os.replace(temp_path, destination)
    finally:
        temp_path.unlink(missing_ok=True)


def ensure_presentmon(*, force: bool = False, target_dir: Path | None = None) -> Path:
    target = (target_dir or (SERVER_DIR / "presentmon")) / "PresentMon64.exe"
    if target.exists() and not force:
        if _sha256(target).lower() == PRESENTMON["sha256"]:
            print(f"[ok] PresentMon v2.6.1 already verified at {target}")
            return target
        raise RuntimeError(f"Existing {target} does not match the pinned PresentMon v2.6.1 hash; use --force to replace it")
    print(f"Downloading PresentMon v2.6.1 from {PRESENTMON['url']} ...")
    _download_verified(PRESENTMON["url"], PRESENTMON["sha256"], target)
    print(f"[ok] PresentMon v2.6.1 verified at {target}")
    return target


def ensure_lhm(*, force: bool = False, target_dir: Path | None = None) -> Path:
    vendor = target_dir or (SERVER_DIR / "vendor" / "lhm-0.9.6")
    expected = {}
    for line in (SERVER_DIR / "lhm-sha256.txt").read_text().splitlines():
        digest, name = line.split()
        expected[name] = digest
    marker = vendor / "LibreHardwareMonitorLib.dll"
    if vendor.exists() and any(p.name not in expected for p in vendor.iterdir()):
        raise RuntimeError("Unexpected files in the LHM runtime directory. Use a clean directory.")
    if not force and all((vendor / name).is_file() and _sha256(vendor / name) == digest
                         for name, digest in expected.items()):
        print("[ok] Verified LibreHardwareMonitor 0.9.6 runtime")
        return marker
    vendor.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="lhm.", suffix=".zip", delete=False) as tmp:
        archive = Path(tmp.name)
    try:
        print(f"Downloading LibreHardwareMonitor v0.9.6 from {LHM['url']} ...")
        _download_verified(LHM["url"], LHM["sha256"], archive)
        with zipfile.ZipFile(archive) as zipped:
            for name, digest in expected.items():
                data = zipped.read(name)
                if hashlib.sha256(data).hexdigest() != digest:
                    raise RuntimeError(f"Runtime hash mismatch: {name}")
                (vendor / name).write_bytes(data)
    finally:
        archive.unlink(missing_ok=True)
    if not marker.exists():
        raise RuntimeError("LibreHardwareMonitor archive did not contain LibreHardwareMonitorLib.dll")
    print("[ok] Verified and extracted LibreHardwareMonitor 0.9.6")
    return marker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="replace existing runtime binaries")
    parser.add_argument("--skip-lhm", action="store_true")
    parser.add_argument("--skip-presentmon", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not args.skip_lhm:
            ensure_lhm(force=args.force)
        if not args.skip_presentmon:
            ensure_presentmon(force=args.force)
    except Exception as exc:
        print(f"[error] runtime bootstrap failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
