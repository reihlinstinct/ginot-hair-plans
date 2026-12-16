"""Test redacted local diagnostics without a browser, VPN or network."""

import importlib.util
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/vpn/mavat_check.py"
SPEC = importlib.util.spec_from_file_location("mavat_telemetry_under_test", SCRIPT)
mc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mc)

URL = "https://private.example.test/sentinel"
STATE = {"ppp_present": True, "ppp_ipv4": True, "ppp_split_routes": True}


@pytest.fixture(autouse=True)
def no_commands(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected real subprocess in a passive diagnostics test")

    monkeypatch.setattr(mc.subprocess, "Popen", forbidden)
    monkeypatch.setattr(mc.subprocess, "run", forbidden)


@pytest.mark.parametrize(
    "addresses, upper_dev, expected",
    [
        (
            [
                {
                    "ifname": "ppp43",
                    "addr_info": [{"family": "inet", "local": "192.0.2.3"}],
                }
            ],
            "ppp43",
            STATE,
        ),
        (
            [
                {
                    "ifname": "ppp43",
                    "addr_info": [{"family": "inet6", "local": "fe80::1"}],
                }
            ],
            "eth0",
            {"ppp_present": True, "ppp_ipv4": False, "ppp_split_routes": False},
        ),
        (
            [{"ifname": "ppp43", "addr_info": [None]}],
            "eth0",
            {"ppp_present": True, "ppp_ipv4": None, "ppp_split_routes": False},
        ),
        (
            [{"ifname": "ppp43", "addr_info": []}],
            "eth0",
            {"ppp_present": True, "ppp_ipv4": False, "ppp_split_routes": False},
        ),
        (
            [
                {
                    "ifname": "eth0",
                    "addr_info": [{"family": "inet", "local": "192.0.2.3"}],
                }
            ],
            "eth0",
            {"ppp_present": False, "ppp_ipv4": False, "ppp_split_routes": False},
        ),
    ],
)
def test_local_state_uses_two_bounded_local_reads(
    monkeypatch, addresses, upper_dev, expected
):
    routes = [
        {"dst": "0.0.0.0/1", "dev": "ppp43"},
        {"dst": "128.0.0.0/1", "dev": upper_dev},
    ]
    read = Mock(
        side_effect=[SimpleNamespace(stdout=json.dumps(r)) for r in [addresses, routes]]
    )
    monkeypatch.setattr(mc.subprocess, "run", read)
    assert mc._local_ppp_state() == expected
    assert [c.args[0] for c in read.call_args_list] == [
        ["ip", "-j", "address", "show"],
        ["ip", "-j", "-4", "route", "show", "table", "main"],
    ]
    assert all(
        c.kwargs
        == {"capture_output": True, "text": True, "timeout": 0.5, "check": True}
        for c in read.call_args_list
    )


def test_local_timeout_and_malformed_output_are_unknown(monkeypatch):
    read = Mock(
        side_effect=[
            subprocess.TimeoutExpired("ip", 0.5),
            SimpleNamespace(stdout="private log"),
        ]
    )
    monkeypatch.setattr(mc.subprocess, "run", read)
    assert mc._local_ppp_state() == dict.fromkeys(STATE)


@pytest.mark.parametrize(
    "message, outcome",
    [
        ("net::ERR_CONNECTION_REFUSED", "connection_refused"),
        ("net::ERR_CONNECTION_TIMED_OUT", "timeout"),
        ("net::ERR_NAME_NOT_RESOLVED", "name_resolution"),
        ("net::ERR_CERT_AUTHORITY_INVALID", "tls"),
        ("net::ERR_UNEXPECTED_CASE", "other"),
        ("unstructured", "other"),
    ],
)
def test_each_error_is_allowlisted_and_original_is_reraised(
    monkeypatch, capsys, message, outcome
):
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: STATE)
    error = RuntimeError(f"{message} at {URL}")
    page = SimpleNamespace(goto=Mock(side_effect=error))
    with pytest.raises(RuntimeError) as result:
        mc._navigate_plan(page, URL)
    assert result.value is error
    page.goto.assert_called_once_with(URL, wait_until="domcontentloaded", timeout=60000)
    rendered = capsys.readouterr().out
    assert "private.example.test" not in rendered
    assert json.loads(rendered) == {
        "mavat_diagnostic": "navigation",
        "outcome": outcome,
        "http_status": None,
        **STATE,
    }


def test_diagnostic_output_failure_cannot_mask_navigation_error(monkeypatch):
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: STATE)
    monkeypatch.setattr(mc, "print", Mock(side_effect=BrokenPipeError), raising=False)
    error = RuntimeError("unchanged")
    with pytest.raises(RuntimeError) as caught:
        mc._navigate_plan(SimpleNamespace(goto=Mock(side_effect=error)), URL)
    assert caught.value is error


@pytest.mark.parametrize("status", [200, 403, None])
def test_existing_navigation_response_is_reported_without_an_extra_request(
    monkeypatch, capsys, status
):
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: dict.fromkeys(STATE))
    page = SimpleNamespace(
        goto=Mock(return_value=SimpleNamespace(status=status) if status else None)
    )
    mc._navigate_plan(page, URL)
    page.goto.assert_called_once()
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"] == ("http_response" if status else "no_response_status")
    assert result["http_status"] == status


def test_http_observation_leaves_page_challenge_and_settle_unchanged(
    monkeypatch, capsys
):
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: STATE)
    wait = Mock()
    monkeypatch.setattr(mc.time, "sleep", wait)
    page = SimpleNamespace(
        on=Mock(),
        goto=Mock(return_value=SimpleNamespace(status=403)),
        wait_for_load_state=Mock(),
        inner_text=Mock(return_value="Access denied"),
        query_selector=Mock(return_value=True),
    )
    with pytest.raises(RuntimeError, match="^hard_challenge$"):
        mc.scrape_plan(page, 1, "synthetic-plan")
    page.goto.assert_called_once()
    page.wait_for_load_state.assert_called_once_with("networkidle", timeout=20000)
    wait.assert_called_once_with(2)
    assert json.loads(capsys.readouterr().out)["http_status"] == 403


@pytest.mark.parametrize(
    "channel, version, expected_channel, expected_version",
    [
        (None, "136.0.7103.25", "playwright_default", "136.0.7103.25"),
        ("chrome", "143.0.7499.40", "runner_chrome", "143.0.7499.40"),
        ("private profile", "143.0 on private host", "other", None),
    ],
)
def test_browser_identity_is_allowlisted(
    capsys, channel, version, expected_channel, expected_version
):
    mc._log_browser(SimpleNamespace(version=version), channel)
    assert json.loads(capsys.readouterr().out) == {
        "mavat_diagnostic": "browser",
        "channel": expected_channel,
        "version": expected_version,
    }


@pytest.mark.parametrize("key", list(STATE))
def test_explicitly_absent_tunnel_stops_before_any_navigation(monkeypatch, capsys, key):
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: {**STATE, key: False})
    page = SimpleNamespace(goto=Mock())
    with pytest.raises(mc.TunnelDown):
        mc._navigate_plan(page, URL)
    page.goto.assert_not_called()
    rendered = capsys.readouterr().out
    assert "private.example.test" not in rendered
    assert json.loads(rendered) == {
        "mavat_diagnostic": "navigation",
        "outcome": "tunnel_down",
        "http_status": None,
        **STATE,
        key: False,
    }


def test_unknown_local_state_never_blocks_navigation(monkeypatch):
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: dict.fromkeys(STATE))
    page = SimpleNamespace(goto=Mock(return_value=SimpleNamespace(status=200)))
    mc._navigate_plan(page, URL)
    page.goto.assert_called_once()


def test_tunnel_down_aborts_the_run_at_once_without_a_snapshot(
    monkeypatch, tmp_path, capsys
):
    tracked = tmp_path / "tracked.json"
    tracked.write_text(
        json.dumps({"plans": [{"plan_number": f"P{i}", "mp_id": i} for i in range(4)]})
    )
    output = tmp_path / "status.json"
    output.write_text('{"plans": {}}')
    closed, attempts = [], []
    page = SimpleNamespace(on=lambda *a: None, goto=lambda *a, **k: attempts.append(a))
    ctx = SimpleNamespace(new_page=lambda: page)
    browser = SimpleNamespace(
        new_context=lambda **kw: ctx, close=lambda: closed.append(True)
    )
    chromium = SimpleNamespace(launch=lambda **kw: browser)
    from contextlib import nullcontext

    sync_api = SimpleNamespace(
        sync_playwright=lambda: nullcontext(SimpleNamespace(chromium=chromium))
    )
    monkeypatch.setitem(__import__("sys").modules, "playwright.sync_api", sync_api)
    monkeypatch.setattr(mc, "TRACKED", tracked)
    monkeypatch.setattr(mc, "OUT", output)
    gone = {"ppp_present": False, "ppp_ipv4": False, "ppp_split_routes": False}
    monkeypatch.setattr(mc, "_local_ppp_state", lambda: gone)
    monkeypatch.setattr(mc.time, "sleep", lambda _s: None)
    assert mc.main() == 1
    assert attempts == []  # no navigation at all, so no request
    assert closed == [True]
    assert output.read_text() == '{"plans": {}}'
    logged = capsys.readouterr().out
    assert logged.count("tunnel_down") == 2  # diagnostic line plus stop line
    assert "ERR_CONNECTION_REFUSED" not in logged
    assert "aborting: repeated failures" not in logged
