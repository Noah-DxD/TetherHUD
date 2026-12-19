import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as app_module  # noqa: E402
from app import build_app  # noqa: E402


@pytest.fixture(autouse=True)
def no_presentmon_binary(monkeypatch):
    monkeypatch.setattr(app_module, "_presentmon_path", lambda: "/nonexistent/PresentMon64.exe")


def test_build_app_http_source_uses_http_adapter():
    app = build_app(source="http")
    assert app.state.welcome.source == "librehardwaremonitor"


def test_build_app_auto_falls_back_to_http_without_dll():
    app = build_app(source="auto")
    assert app.state.welcome.source in ("lhm-lib", "librehardwaremonitor")


def test_build_app_lib_source_requests_dll():
    app = build_app(source="lib")
    assert app.state.welcome.source == "lhm-lib"


def test_build_app_simulate_uses_simulator():
    app = build_app(simulate=True)
    assert app.state.welcome.source == "simulator"


def test_build_app_accepts_fps_process_arg():
    app = build_app(simulate=True, fps_process="game.exe")
    assert app.state.fps_process == "game.exe"


def test_ws_accepts_clients_without_origin():
    app = build_app(simulate=True)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            welcome = ws.receive_json()
            assert welcome["type"] == "welcome"


def test_ws_rejects_browser_origin():
    app = build_app(simulate=True)
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as excinfo:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
                pass
        assert excinfo.value.code == 1008


def test_ws_with_token_accepts_correct_token():
    app = build_app(simulate=True, token="sekret")
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "auth", "token": "sekret"})
            welcome = ws.receive_json()
            assert welcome["type"] == "welcome"


def test_ws_with_token_rejects_wrong_token():
    app = build_app(simulate=True, token="sekret")
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as excinfo:
            with client.websocket_connect("/ws") as ws:
                ws.send_json({"type": "auth", "token": "wrong"})
                ws.receive_json()
        assert excinfo.value.code == 1008


def test_ws_with_token_times_out_without_auth():
    app = build_app(simulate=True, token="sekret", auth_timeout=0.1)
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as excinfo:
            with client.websocket_connect("/ws") as ws:
                ws.receive_json()
        assert excinfo.value.code == 1008


def test_ws_protocol_v2_advertises_frame_stream_and_answers_ping():
    app = build_app(simulate=True, interval_ms=1000, frame_interval_ms=100)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            welcome = ws.receive_json()
            assert welcome["type"] == "welcome"
            assert welcome["protocolVersion"] == 2
            assert welcome["frameIntervalMs"] == 100
            assert welcome["intervalMs"] == 1000
            ws.send_json({"type": "ping", "id": 987654321})
            assert ws.receive_json() == {"type": "pong", "id": 987654321}


def test_health_reports_usb_first_binding_metadata():
    app = build_app(simulate=True)
    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["protocolVersion"] == 2
        assert health["bindHost"] == "127.0.0.1"
        assert health["wifiFallback"] is False


@pytest.mark.parametrize("payload", [[], None, {"type": "auth", "token": 7}, {"type": "auth", "token": "ä"}])
def test_bad_auth_is_closed_without_server_exception(payload):
    with TestClient(build_app(simulate=True, token="7")) as client:
        with pytest.raises(WebSocketDisconnect) as error:
            with client.websocket_connect("/ws") as ws:
                ws.send_json(payload)
                ws.receive_json()
        assert error.value.code == 1008


def test_remote_rate_limit_retains_first_attempt():
    app = build_app(simulate=True)
    with TestClient(app) as client:
        for _ in range(10):
            with client.websocket_connect("/ws") as ws:
                assert ws.receive_json()["type"] == "welcome"
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pytest.fail("eleventh connection must be rejected")


def test_public_health_redacts_usb_identity_paths_and_errors():
    from adb_reverse import AdbReverseSupervisor, AdbDevice

    app = build_app(simulate=True, token="test-token")
    supervisor = AdbReverseSupervisor(adb_path="private-adb-path", target_serials=["example-serial"])
    supervisor._seen = [AdbDevice("example-serial", "unauthorized")]
    supervisor._last_scan_error = "private-error-text"
    app.state.usb_supervisor = supervisor
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.json()["usb"]["devices"][0]["state"] == "unauthorized"
        for raw in ("test-token", "private-adb-path", "example-serial", "private-error-text"):
            assert raw not in response.text


def test_conflicting_server_cannot_change_existing_device_mapping():
    import asyncio
    import socket
    from unittest.mock import Mock

    supervisor = Mock()
    with socket.create_server(("127.0.0.1", 0)) as owner:
        with pytest.raises(OSError):
            asyncio.run(app_module._run_forever(
                build_app(simulate=True), owner.getsockname()[1], usb_supervisor=supervisor
            ))
    supervisor.start.assert_not_called()
    supervisor.stop.assert_not_called()
