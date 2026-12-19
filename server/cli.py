import argparse
import asyncio
import atexit
import logging
from logging.handlers import RotatingFileHandler
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from app import _run_forever, build_app
from tray import _run_with_tray
from tunnel import TunnelManager
from adb_reverse import AdbReverseSupervisor, find_adb

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("pchw.cli")


def _redirect_noconsole_streams() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if getattr(sys, "frozen", False):
        try:
            logs = Path(os.environ["LOCALAPPDATA"]) / "TetherHUD"
            logs.mkdir(exist_ok=True)
            handler = RotatingFileHandler(logs / "server.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
            logging.getLogger().addHandler(handler)
        except Exception:
            pass


def _cleanup_cert(cert_path, key_path):
    """Remove temporary cert files on exit."""
    try:
        Path(cert_path).unlink(missing_ok=True)
    except Exception:
        pass
    try:
        Path(key_path).unlink(missing_ok=True)
    except Exception:
        pass


def main() -> None:
    _redirect_noconsole_streams()
    parser = argparse.ArgumentParser(description="TetherHUD bridge server")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default=None, help="bind address (default: 127.0.0.1 for USB-only mode)")
    parser.add_argument("--wifi-fallback", action="store_true", help="opt in to LAN/Wi-Fi access on 0.0.0.0 and discovery broadcasts")
    parser.add_argument("--usb", dest="usb", action="store_true", default=True, help="supervise ADB reverse mappings (default)")
    parser.add_argument("--no-usb", dest="usb", action="store_false", help="disable the ADB reverse supervisor")
    parser.add_argument("--no-launch", action="store_true", help="keep ADB reverse active but do not launch the Android app")
    parser.add_argument("--adb", default=None, help="explicit path to adb(.exe)")
    default_adb_port = 5037
    try:
        env_adb_port = int(os.environ.get("ANDROID_ADB_SERVER_PORT", "5037"))
        if 1 <= env_adb_port <= 65535:
            default_adb_port = env_adb_port
    except ValueError:
        pass
    parser.add_argument("--adb-port", type=int, default=default_adb_port, help="existing ADB server TCP port (default: ANDROID_ADB_SERVER_PORT or 5037)")
    parser.add_argument(
        "--adb-serial",
        "--target-serial",
        dest="adb_serials",
        action="append",
        default=[],
        help="restrict USB supervision to this device serial; repeat for multiple devices",
    )
    parser.add_argument("--reverse-refresh", type=float, default=15.0, help="seconds between mapping health refreshes; 0 disables refresh")
    parser.add_argument("--poll-interval", type=float, default=1.0, help="tracker retry check interval in seconds")
    parser.add_argument("--simulate", action="store_true", help="generate fake data instead of reading hardware")
    parser.add_argument("--source", choices=["auto", "http", "lib"], default="auto", help="data source: auto | http (LibreHardwareMonitor remote web server) | lib (embedded LibreHardwareMonitorLib)")
    parser.add_argument("--lhm-url", default="http://127.0.0.1:8085/data.json")
    parser.add_argument("--interval", type=int, default=1000, help="broadcast interval in ms")
    parser.add_argument("--frame-interval", type=int, default=100, help="FPS/frame telemetry interval in ms (50-200 recommended)")
    parser.add_argument("--fps-window", type=float, default=30.0, help="rolling FPS statistics window in seconds")
    parser.add_argument("--fps-process", default=None, help="process name to measure FPS for (empty = auto)")
    parser.add_argument("--token", default=None, help="require clients to authenticate with this token")
    parser.add_argument("--ssl-cert", default=None, help="path to PEM certificate file for WSS, or 'auto' for self-signed")
    parser.add_argument("--ssl-key", default=None, help="path to PEM private key file for WSS")
    parser.add_argument("--tunnel", default=None, nargs="?", const="quick",
                        help="start a Cloudflare Tunnel. Use 'quick' for temporary URL, or provide a tunnel name for persistent URL")
    parser.add_argument("--tunnel-hostname", default=None, help="public hostname for a named tunnel (falls back to saved tunnel config)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.usb and args.port == args.adb_port:
        parser.error("--port and --adb-port must be distinct")
    if args.usb and args.ssl_cert and not args.no_launch:
        parser.error("USB auto-launch uses loopback ws. Use --no-launch for a manual TLS profile.")
    if args.ssl_cert != "auto" and bool(args.ssl_cert) != bool(args.ssl_key):
        parser.error("Supply both --ssl-cert and --ssl-key")
    if not 1 <= args.adb_port <= 65535:
        parser.error("--adb-port must be between 1 and 65535")

    # Always require auth: auto-generate if not provided
    token = args.token if args.token else secrets.token_urlsafe(16)

    # SSL setup
    ssl_cert = args.ssl_cert
    ssl_key = args.ssl_key
    if ssl_cert == "auto":
        import platform
        import socket
        import subprocess
        import tempfile
        cert_fd, cert_path = tempfile.mkstemp(suffix=".pem")
        key_fd, key_path = tempfile.mkstemp(suffix=".pem")
        os.close(cert_fd)
        os.close(key_fd)
        hostname = platform.node()
        # Resolve local IP for SAN
        try:
            local_ip = socket.gethostbyname(hostname)
        except Exception:
            local_ip = "127.0.0.1"
        # Create openssl config with SAN (IP + DNS)
        cfg_fd, cfg_path = tempfile.mkstemp(suffix=".cnf")
        os.close(cfg_fd)
        with open(cfg_path, "w") as f:
            f.write(f"[req]\ndistinguished_name = req_dn\nx509_extensions = v3_req\nprompt = no\n\n")
            f.write(f"[req_dn]\nCN = {hostname}\n\n")
            f.write(f"[v3_req]\nsubjectAltName = @alt_names\n\n")
            f.write(f"[alt_names]\nDNS.1 = {hostname}\nDNS.2 = localhost\nIP.1 = {local_ip}\nIP.2 = 127.0.0.1\n")
        try:
            subprocess.run([
                "openssl", "req", "-x509", "-newkey", "rsa:2048",
                "-keyout", key_path, "-out", cert_path,
                "-days", "365", "-nodes",
                "-config", cfg_path,
            ], check=True)
        finally:
            try:
                os.unlink(cfg_path)
            except Exception:
                pass
        ssl_cert = cert_path
        ssl_key = key_path
        # Compute SPKI hash (what OkHttp CertificatePinner expects)
        try:
            result = subprocess.run([
                "openssl", "x509", "-in", cert_path, "-noout",
                "-pubkey", "-outform", "DER",
            ], capture_output=True, check=True)
            spki_der = subprocess.run(
                ["openssl", "pkey", "-pubin", "-outform", "DER"],
                input=result.stdout, capture_output=True, check=True,
            ).stdout
            import hashlib
            spki_sha256 = hashlib.sha256(spki_der).digest()
            import base64
            spki_b64 = base64.b64encode(spki_sha256).decode()
            logger.info("auto-generated self-signed cert: %s", ssl_cert)
            logger.info("cert SPKI pin (sha256/%s) — add this to the Android app", spki_b64)
            print(f"\n  CERT PIN: sha256/{spki_b64}")
            print(f"  Add this to the Android app when prompted to trust the certificate\n")
        except Exception as e:
            logger.warning("could not compute SPKI pin: %s", e)
        atexit.register(lambda: _cleanup_cert(ssl_cert, ssl_key))

    interval_ms = max(250, int(args.interval))
    frame_interval_ms = min(500, max(50, int(args.frame_interval)))
    bind_host = args.host or ("0.0.0.0" if args.wifi_fallback else "127.0.0.1")
    wifi_fallback = args.wifi_fallback or bind_host not in ("127.0.0.1", "localhost", "::1")
    app = build_app(
        simulate=args.simulate,
        lhm_url=args.lhm_url,
        interval_ms=interval_ms,
        frame_interval_ms=frame_interval_ms,
        fps_window_s=max(5.0, float(args.fps_window)),
        source=args.source,
        fps_process=args.fps_process,
        token=token,
    )
    usb_supervisor = None
    if args.usb:
        resolved_adb = find_adb(args.adb)
        usb_supervisor = AdbReverseSupervisor(
            args.port,
            token=token,
            adb_path=resolved_adb,
            adb_port=args.adb_port,
            target_serials=tuple(args.adb_serials or ()),
            poll_interval_s=args.poll_interval,
            reverse_refresh_s=args.reverse_refresh,
            launch_app=not args.no_launch,
        )
        atexit.register(usb_supervisor.stop)
        if resolved_adb is None:
            logger.warning("adb not found; USB-only server will listen on %s:%d without automatic forwarding", bind_host, args.port)
        else:
            targets = ", ".join(args.adb_serials or ()) or "authorized USB devices"
            logger.info(
                "USB supervisor enabled with %s on ADB server port %d (targets: %s; app launch=%s)",
                resolved_adb,
                args.adb_port,
                targets,
                not args.no_launch,
            )
    if args.simulate:
        logger.info("running in SIMULATION mode on %s:%d", bind_host, args.port)
    else:
        logger.info("running with source=%s on %s:%d (auth required)", args.source, bind_host, args.port)
    if wifi_fallback:
        logger.info("Wi-Fi fallback enabled: LAN binding and discovery broadcasts are active")
    else:
        logger.info("USB-only binding: localhost only, no LAN discovery broadcasts")

    # Cloudflare Tunnel — one shared manager (also handed to the tray)
    manager = TunnelManager(
        on_state=lambda s: logger.info("tunnel state: %s", s.value),
        on_url=lambda u: print(f"  TUNNEL: {u}"),
    )
    if args.tunnel == "quick":
        ok = manager.start_quick(args.port)
    elif args.tunnel is not None:
        hostname = args.tunnel_hostname or manager.get_config().hostname
        if not hostname:
            logger.error("named tunnel needs a hostname (--tunnel-hostname or saved config)")
            sys.exit(1)
        ok = manager.start_named(args.tunnel, hostname, args.port)
    else:
        ok = True
    if not ok:
        logger.error("tunnel failed: %s", manager.last_error)
        sys.exit(1)

    if getattr(sys, "frozen", False) and not args.simulate:
        _run_with_tray(
            app,
            args.port,
            ssl_cert=ssl_cert,
            ssl_key=ssl_key,
            tunnel_manager=manager,
            host=bind_host,
            wifi_fallback=wifi_fallback,
            usb_supervisor=usb_supervisor,
        )
    else:
        scheme = "wss" if ssl_cert else "ws"
        print(f"\n{'='*50}")
        print(f"  ACCESS TOKEN: {token}")
        print(f"  Enter this in the Android app's Access Key field")
        print(f"  USB: ws://127.0.0.1:{args.port}/ws (ADB reverse prepared automatically)")
        if wifi_fallback:
            print(f"  WI-FI FALLBACK: enabled on {bind_host}:{args.port}")
        if ssl_cert:
            print(f"  SSL: enabled ({scheme}://)")
        if manager.url:
            print(f"  TUNNEL: {manager.url}")
        elif args.tunnel is not None:
            print(f"  TUNNEL: starting... check tray icon or logs")
        print(f"{'='*50}\n")
        asyncio.run(
            _run_forever(
                app,
                args.port,
                ssl_cert=ssl_cert,
                ssl_key=ssl_key,
                host=bind_host,
                wifi_fallback=wifi_fallback,
                usb_supervisor=usb_supervisor,
            )
        )

    manager.stop()


if __name__ == "__main__":
    main()
