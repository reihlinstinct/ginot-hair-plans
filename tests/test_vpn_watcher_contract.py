"""Offline contracts for shared VPN setup and its watcher clients.

These tests do not establish a real tunnel or prove that a source is reachable.
The workflow checks only order named steps; the transport guards and no-request
assertions exercise mocked helpers, not hosted execution or live traffic.
"""

import builtins
import importlib.util
import io
import json
import socket
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
VPN_IP = "192.0.2.10"
MAVAT_IPS = ("198.51.100.21", "203.0.113.22")
IKE = "  mavat-l2tp[1]: ESTABLISHED\n"
CHILD_SA = "  mavat-l2tp{1}: INSTALLED, TRANSPORT\n"
ENV = {
    "VPN_L2TP_SERVER": "vpn.example.test",
    "VPN_L2TP_PSK": "synthetic-psk",
    "VPN_L2TP_USERNAME": "synthetic-user",
    "VPN_L2TP_PASSWORD": "synthetic-password",
}


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/vpn" / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def forbidden(*args, **kwargs):
    pytest.fail("unexpected effect in offline VPN test")


@pytest.fixture(autouse=True)
def no_network_or_commands(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket.socket, "sendto", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)


class FakeTunnel:
    def __init__(self):
        self.commands = []
        self.dns = []
        self.sa = IKE + CHILD_SA
        self.ppp = "inet"
        self.non_ppp = None

    def resolve(self, host, port, family, kind):
        self.dns.append((host, port, family, kind))
        if host == ENV["VPN_L2TP_SERVER"]:
            ips = (VPN_IP,)
        else:
            assert host == "mavat.iplan.gov.il"
            ips = (*MAVAT_IPS, MAVAT_IPS[0])
        return [(family, kind, 0, "", (ip, port or 0)) for ip in ips]

    def run(self, *args, check=True):
        self.commands.append(args)
        if args[:4] == ("ip", "-json", "route", "get"):
            if args[-1] == VPN_IP:
                return '[{"dev": "eth0", "gateway": "192.0.2.1"}]'
            assert args[-1] in MAVAT_IPS
            dev = "eth0" if args[-1] == self.non_ppp else "ppp43"
            return json.dumps([{"dev": dev}])
        if args == ("timeout", "3", "ipsec", "statusall"):
            return self.sa
        if args == ("ip", "-json", "address", "show", "dev", "ppp43"):
            return json.dumps([{"addr_info": [{"family": self.ppp}]}])
        static_commands = {
            ("ip", "route", "add", VPN_IP + "/32", "via", "192.0.2.1", "dev", "eth0"),
            ("ip", "route", "del", VPN_IP + "/32"),
            ("iptables", "-A", "MAVATTLS", "-o", "ppp43", "-j", "RETURN"),
            ("ipsec", "restart"),
            ("timeout", "55", "ipsec", "up", "mavat-l2tp"),
            ("systemctl", "restart", "xl2tpd"),
            ("ipsec", "down", "mavat-l2tp"),
            ("systemctl", "stop", "xl2tpd"),
            ("ipsec", "stop"),
        }
        split_routes = {
            ("ip", "route", action, network, "dev", "ppp43")
            for action in ("add", "del")
            for network in ("0.0.0.0/1", "128.0.0.0/1")
        }
        chains = {
            (family, action, "MAVATTLS")
            for family in ("iptables", "ip6tables")
            for action in ("-N", "-F", "-X")
        }
        hooks = {
            (family, *prefix, "-p", "tcp", "--dport", "443", "-j", "MAVATTLS")
            for family in ("iptables", "ip6tables")
            for prefix in (("-I", "OUTPUT", "1"), ("-D", "OUTPUT"))
        }
        rejects = {
            (family, "-A", "MAVATTLS", "-j", "REJECT")
            for family in ("iptables", "ip6tables")
        }
        if args not in static_commands | split_routes | chains | hooks | rejects:
            pytest.fail(f"unexpected tunnel command in offline fixture: {args!r}")
        return ""


def test_tunnel_fixture_rejects_an_unmodelled_command():
    with pytest.raises(pytest.fail.Exception, match="unexpected tunnel command"):
        FakeTunnel().run("ip", "route", "show", "table", "unmodelled")


@pytest.fixture
def tunnel(monkeypatch, tmp_path):
    module = load_script("l2tp.py")
    fake = FakeTunnel()

    def local_path(value):
        return tmp_path / value.lstrip("/") if value.startswith("/") else Path(value)

    control = local_path("/var/run/xl2tpd/l2tp-control")
    control.parent.mkdir(parents=True)
    control.touch()
    monkeypatch.setattr(module, "Path", local_path)
    monkeypatch.setattr(module, "ROOT", tmp_path / "state")
    monkeypatch.setattr(module, "run", fake.run)
    monkeypatch.setattr(module, "wait_ready", lambda: None)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(module.os, "umask", lambda _mask: None)
    monkeypatch.setattr(module.socket, "getaddrinfo", fake.resolve)
    return module, fake, control


def test_tunnel_requires_ipsec_then_ppp_and_checks_every_mavat_answer(tunnel, capsys):
    vpn, fake, control = tunnel
    vpn.connect_bounded(ENV, attempts=1)
    commands = fake.commands
    assert control.read_text() == "c mavat\n"
    assert (
        commands.index(("timeout", "55", "ipsec", "up", "mavat-l2tp"))
        < commands.index(("timeout", "3", "ipsec", "statusall"))
        < commands.index(("systemctl", "restart", "xl2tpd"))
        < commands.index(("ip", "-json", "address", "show", "dev", "ppp43"))
    )
    assert commands[1] == (
        "ip",
        "route",
        "add",
        VPN_IP + "/32",
        "via",
        "192.0.2.1",
        "dev",
        "eth0",
    )
    assert commands[-4:-2] == [
        ("ip", "route", "add", "0.0.0.0/1", "dev", "ppp43"),
        ("ip", "route", "add", "128.0.0.0/1", "dev", "ppp43"),
    ]
    assert sorted(commands[-2:]) == [
        ("ip", "-json", "route", "get", ip) for ip in sorted(MAVAT_IPS)
    ]
    assert fake.dns == [
        (ENV["VPN_L2TP_SERVER"], None, socket.AF_INET, socket.SOCK_DGRAM),
        ("mavat.iplan.gov.il", 443, socket.AF_INET, socket.SOCK_STREAM),
    ]
    signals = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert signals[-1] == {"status": "vpn_connected", "attempt": 1, "mavat_requests": 0}
    assert all(signal["mavat_requests"] == 0 for signal in signals)


def test_https_kill_switch_is_destination_independent_and_precedes_negotiation(tunnel):
    vpn, fake, _ = tunnel
    vpn.up(ENV)
    rules = [c for c in fake.commands if c[0] in {"iptables", "ip6tables"}]
    ipv4 = "iptables"
    ipv6 = "ip6tables"
    chain = "MAVATTLS"
    assert rules == [
        (ipv4, "-N", chain),
        (ipv4, "-A", chain, "-o", "ppp43", "-j", "RETURN"),
        (ipv4, "-A", chain, "-j", "REJECT"),
        (ipv4, "-I", "OUTPUT", "1", "-p", "tcp", "--dport", "443", "-j", chain),
        (ipv6, "-N", chain),
        (ipv6, "-A", chain, "-j", "REJECT"),
        (ipv6, "-I", "OUTPUT", "1", "-p", "tcp", "--dport", "443", "-j", chain),
    ]
    assert fake.commands.index(rules[-1]) < fake.commands.index(("ipsec", "restart"))


@pytest.mark.parametrize("status", [IKE, CHILD_SA])
def test_incomplete_ipsec_never_starts_l2tp(tunnel, status):
    vpn, fake, control = tunnel
    fake.sa = status
    with pytest.raises(vpn.TunnelError, match="IPsec SA not established"):
        vpn.up(ENV)
    assert ("systemctl", "restart", "xl2tpd") not in fake.commands
    assert control.read_text() == ""
    assert len(fake.dns) == 1


def test_ppp_without_ipv4_never_installs_routes_or_resolves_mavat(tunnel):
    vpn, fake, _ = tunnel
    fake.ppp = "inet6"
    with pytest.raises(vpn.TunnelError, match="VPN PPP did not become ready"):
        vpn.up(ENV)
    # Pinning the VPN peer on the runner's original route is expected. No
    # tunnel/default route may be added before a usable PPP IPv4 address.
    route_adds = [c for c in fake.commands if c[:3] == ("ip", "route", "add")]
    assert route_adds == [
        ("ip", "route", "add", VPN_IP + "/32", "via", "192.0.2.1", "dev", "eth0")
    ]
    assert len(fake.dns) == 1


def test_offline_teardown_targets_owned_rules_and_keeps_unrelated_files(tunnel):
    vpn, fake, control = tunnel
    vpn.up(ENV)
    generated = [vpn.Path(path) for path in vpn.SECRET_CONFIG_PATHS]
    assert generated and all(path.exists() for path in generated)
    unrelated = control.parent / "unrelated-synthetic-file"
    unrelated.write_text("leave in place")
    start = len(fake.commands)
    vpn.down()
    cleanup = fake.commands[start:]
    teardown_rules = [c for c in cleanup if c[0] in {"iptables", "ip6tables"}]
    assert teardown_rules == [
        operation
        for family in ("iptables", "ip6tables")
        for operation in (
            (family, "-D", "OUTPUT", "-p", "tcp", "--dport", "443", "-j", "MAVATTLS"),
            (family, "-F", "MAVATTLS"),
            (family, "-X", "MAVATTLS"),
        )
    ]
    assert ("ip", "route", "del", VPN_IP + "/32") in cleanup
    assert ("ip", "route", "del", "0.0.0.0/1", "dev", "ppp43") in cleanup
    assert ("ip", "route", "del", "128.0.0.0/1", "dev", "ppp43") in cleanup
    assert not vpn.ROOT.exists() and all(not path.exists() for path in generated)
    assert unrelated.read_text() == "leave in place"
    # Without owned state there should be no second cleanup attempt.
    stop = len(fake.commands)
    vpn.down()
    assert len(fake.commands) == stop


@pytest.mark.parametrize("outside", MAVAT_IPS)
def test_any_non_ppp_route_stops_setup_without_a_source_request(
    tunnel, outside, capsys
):
    vpn, fake, _ = tunnel
    fake.non_ppp = outside
    with pytest.raises(vpn.TunnelError, match="no municipal action permitted"):
        vpn.connect_bounded(ENV, attempts=1)
    signals = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert not any(s["status"] == "vpn_connected" for s in signals)
    assert signals[-1]["stage"] == "verify_mavat_routes_without_request"
    assert signals[-1]["mavat_requests"] == 0


@pytest.mark.parametrize(
    "workflow, job, client",
    [
        ("mavat-watch", "mavat-watch", "mavat_check.py"),
        ("rishui-publish-watch", "rishui-publish-watch", "rishui_publish.py fetch"),
        ("permit-feed", "permit-feed", "permit_feed.py"),
    ],
)
def test_named_workflow_steps_place_shared_vpn_before_the_source_client(
    workflow, job, client
):
    config = yaml.safe_load(
        (ROOT / ".github/workflows" / f"{workflow}.yml").read_text()
    )
    steps = config["jobs"][job]["steps"]
    index, bringup = next(
        (i, step) for i, step in enumerate(steps) if "l2tp.py up" in step.get("run", "")
    )
    # This is a static step-order check, not a claim that arbitrary earlier
    # shell steps cannot issue requests in a real workflow run.
    clients = [i for i, step in enumerate(steps) if client in step.get("run", "")]
    assert clients and all(i > index for i in clients)
    assert not bringup.get("continue-on-error")
    for i in clients:
        assert not any(
            word in steps[i].get("if", "")
            for word in ("always(", "failure(", "cancelled(")
        )


@pytest.mark.parametrize(
    "status, code, diagnostic",
    [
        (None, 1, "transport error"),
        (403, 75, "CHALLENGE: HTTP 403"),
        (500, 1, "upstream HTTP 500"),
    ],
)
def test_rishui_distinguishes_refusal_from_http_and_preserves_output(
    status, code, diagnostic, monkeypatch, tmp_path, capsys
):
    module = load_script("rishui_publish.py")
    output = tmp_path / "existing.json"
    output.write_text("unchanged")
    attempts = []

    def open_response(request, timeout):
        attempts.append(request.full_url)
        assert urlsplit(request.full_url).scheme == "https"
        if status is None:
            raise URLError(ConnectionRefusedError())
        raise HTTPError(request.full_url, status, "synthetic", {}, None)

    monkeypatch.setattr(module, "_OPENER", SimpleNamespace(open=open_response))
    assert module.main(["fetch", "--out", str(output)]) == code
    assert attempts == [module.PUBLISH_URL]
    assert diagnostic in capsys.readouterr().err
    assert output.read_text() == "unchanged"


def test_municipal_permit_client_binds_curl_to_ppp(monkeypatch):
    module = load_script("permit_feed.py")
    commands = []

    def fake_open(path, mode):
        assert path == "/tmp/permit_feed_body" and mode == "rb"
        return io.BytesIO(b"[]")

    with monkeypatch.context() as guard:
        guard.setattr(builtins, "open", fake_open)
        guard.setattr(
            module.subprocess, "run", lambda cmd, **kwargs: commands.append(cmd)
        )
        assert module.call(1, {}) == []
    (cmd,) = commands
    assert cmd[0] == "curl"
    assert cmd[cmd.index("--interface") + 1] == "ppp43"
    assert urlsplit(cmd[-1]).scheme == "https"
    assert cmd[-1] == module.URL


def test_mavat_browser_refusal_is_not_a_challenge_or_valid_snapshot(
    monkeypatch, tmp_path, capsys
):
    module = load_script("mavat_check.py")
    tracked = tmp_path / "tracked.json"
    tracked.write_text(
        json.dumps({"plans": [{"plan_number": str(i), "mp_id": i} for i in range(6)]})
    )
    output = tmp_path / "status.json"
    output.write_text('{"plans": {}}')
    attempts = []
    closed = []

    class BrowserConnectionError(Exception):
        pass

    def goto(url, **kwargs):
        attempts.append(url)
        raise BrowserConnectionError("net::ERR_CONNECTION_REFUSED")

    page = SimpleNamespace(on=lambda *args: None, goto=goto)
    ctx = SimpleNamespace(new_page=lambda: page)
    browser = SimpleNamespace(
        new_context=lambda **kwargs: ctx, close=lambda: closed.append(True)
    )
    chromium = SimpleNamespace(launch=lambda **kwargs: browser)
    sync_api = SimpleNamespace(
        sync_playwright=lambda: nullcontext(SimpleNamespace(chromium=chromium))
    )
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    monkeypatch.setattr(module, "TRACKED", tracked)
    monkeypatch.setattr(module, "OUT", output)
    # Keep this contract test offline if passive navigation diagnostics are present.
    # The stub keeps the real three-key shape with unknown values, not an empty dict.
    monkeypatch.setattr(
        module,
        "_local_ppp_state",
        lambda: {"ppp_present": None, "ppp_ipv4": None, "ppp_split_routes": None},
    )
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    assert module.main() == 1
    assert attempts == [module.SV4.format(mp_id=i) for i in range(4)]
    logged = capsys.readouterr().out
    assert logged.count("ERR_CONNECTION_REFUSED") == 4
    assert "aborting: repeated failures" in logged
    assert "hard_challenge" not in logged
    assert closed == [True]
    assert output.read_text() == '{"plans": {}}'
