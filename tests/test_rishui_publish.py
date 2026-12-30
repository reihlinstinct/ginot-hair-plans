"""Unit tests for the Rishui149 active-publications fetch (issue #519).

No network: parsing, normalization, new-publication detection, tracked-area
filtering and the stop-on-challenge contract are tested on fixtures.
"""

import gzip
import importlib.util
import json
import zlib
from pathlib import Path

import brotli
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "rishui_publish_u", ROOT / "scripts/vpn/rishui_publish.py"
)
rishui_publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rishui_publish)

RAW_ROW = {
    "myIndex": 16530017,
    "tik_num": "2026/0439.00",
    "description": None,
    "schn": "קטמון הישנה",
    "teur_makom": None,
    "rehov": "הפלמח",
    "misp_bait": "41",
    "ED700": "2026-09-24T00:00:00",
    "ED800": "2026-10-18T00:00:00",
    "PD900": "2026-11-13T00:00:00",
    "connectedRecID": None,
    "DocId": None,
}


# Section: Source normalization


def test_parse_rows_normalizes_fields():
    rows = rishui_publish.parse_rows(json.dumps([RAW_ROW]))
    row = dict(rows[0])
    diagnostics = row.pop("diagnostics")
    assert row == {
        "myIndex": 16530017,
        "tik_num": "2026/0439.00",
        "street": "הפלמח",
        "house_number": "41",
        "neighborhood": "קטמון הישנה",
        "place_description": None,
        "publication_date": "2026-10-18",
        "objection_deadline": "2026-11-13",
        "ed700": "2026-09-24",
        "connected_rec_id": None,
        "doc_id": None,
    }
    assert diagnostics["fields"]["PD900"] == {
        "present": True,
        "null": False,
        "type": "str",
        "date_like": True,
    }
    assert diagnostics["raw"]["PD900"] == RAW_ROW["PD900"]


def _diag(item):
    return rishui_publish.parse_rows(json.dumps([item]))[0]["diagnostics"]


def test_diagnostics_distinguish_missing_null_and_value():
    missing = _diag({k: v for k, v in RAW_ROW.items() if k != "PD900"})
    assert missing["fields"]["PD900"] == {
        "present": False,
        "null": False,
        "type": "missing",
    }
    assert missing["raw"]["PD900"] is None

    null_row = _diag(dict(RAW_ROW, PD900=None))
    assert null_row["fields"]["PD900"]["present"] is True
    assert null_row["fields"]["PD900"]["null"] is True

    valued = _diag(RAW_ROW)
    assert valued["fields"]["PD900"]["present"] is True
    assert valued["fields"]["PD900"]["null"] is False
    assert valued["raw"]["PD900"] == RAW_ROW["PD900"]


def test_diagnostics_flag_renamed_key():
    # PD900 renamed upstream to PD901: expected key missing AND the new key
    # name surfaces in unexpected_keys, so the rename is detectable instead of
    # looking like a run of null deadlines.
    item = {k: v for k, v in RAW_ROW.items() if k != "PD900"}
    item["PD901"] = "2026-11-13"
    diag = _diag(item)
    assert diag["fields"]["PD900"]["present"] is False
    assert "PD901" in diag["unexpected_keys"]


def test_diagnostics_flag_invalid_date_format():
    diag = _diag(dict(RAW_ROW, PD900="13/11/2026"))
    assert diag["fields"]["PD900"]["date_like"] is False
    assert diag["raw"]["PD900"] == {"omitted": "str"}
    typed = _diag(dict(RAW_ROW, DocId={"id": 5}))
    assert typed["fields"]["DocId"]["type"] == "dict"
    assert typed["raw"]["DocId"] == {"omitted": "dict"}


def test_diagnostics_raw_copy_is_bounded():
    # Containers and oversized values in tracked fields are never copied raw:
    # the drift stays visible via fields[] without storing unreviewed payloads.
    diag = _diag(
        dict(
            RAW_ROW,
            PD900=["2026-11-13"],
            DocId="x" * 500,
            ED800={"d": 1},
            ED700="2026-09-24T10:11:12" + "e" * 100,
        )
    )
    assert diag["raw"]["PD900"] == {"omitted": "list"}
    assert diag["raw"]["DocId"] == {"omitted": "str"}
    assert diag["raw"]["ED800"] == {"omitted": "dict"}
    assert diag["raw"]["ED700"] == "2026-09-24T10:11:12" + "e" * 13
    assert len(diag["raw"]["ED700"]) == 32


def test_diagnostics_unexpected_keys_capped_and_counted():
    item = dict(RAW_ROW)
    for i in range(30):
        item[f"extra_{i:02d}"] = i
    item["k" * 100] = 1
    diag = _diag(item)
    expected_total = len([k for k in item if k not in rishui_publish.KNOWN_KEYS])
    assert diag["unexpected_keys_total"] == expected_total == 32
    assert len(diag["unexpected_keys"]) == 20
    assert all(len(k) <= 64 for k in diag["unexpected_keys"])


def test_parse_rows_handles_missing_dates():
    item = dict(RAW_ROW, PD900=None, ED700=None)
    rows = rishui_publish.parse_rows(json.dumps([item]))
    assert rows[0]["objection_deadline"] is None
    assert rows[0]["ed700"] is None


def test_parse_rows_rejects_non_list():
    with pytest.raises(TypeError):
        rishui_publish.parse_rows('{"rows": []}')


def test_parse_rows_rejects_bad_row_shape():
    with pytest.raises(ValueError):
        rishui_publish.parse_rows('[{"tik_num": "2026/0439.00"}]')


def test_detect_new_by_myindex():
    old = [{"myIndex": 1}, {"myIndex": 2}]
    new = [{"myIndex": 2}, {"myIndex": 3}]
    assert rishui_publish.detect_new(old, new) == [{"myIndex": 3}]


def test_resolve_in_polygon_requires_neighborhood_and_parcel():
    rows = [
        {"tik_num": "a", "neighborhood": "קטמון הישנה"},
        {"tik_num": "b", "neighborhood": "גוננים"},  # in polygon but out of the 7
        {"tik_num": "c", "neighborhood": "רחביה"},  # parcel outside polygon
        {"tik_num": "d", "neighborhood": None},  # unknown tik -> unresolved
    ]
    tik_parcels = {"a": (1, 1), "b": (1, 2), "c": (9, 9)}
    parcel_keys = {(1, 1), (1, 2)}
    rishui_publish.resolve_in_polygon(rows, tik_parcels, parcel_keys)
    assert [r["in_polygon"] for r in rows] == [True, False, False, None]


def test_out_of_scope_label_is_false_even_when_the_case_number_is_unknown():
    # Scope is an AND: a label outside the seven is out of area on its own, so an
    # unresolved case number must not turn it into an UNRESOLVED alert (#1262).
    rows = [
        {"tik_num": "unknown", "neighborhood": "רמות"},
        {"tik_num": "unknown", "neighborhood": "מרכז העיר"},
        {"tik_num": "unknown", "neighborhood": "בית הכרם"},
        {"tik_num": "unknown", "neighborhood": "רחביה"},
        {"tik_num": "unknown", "neighborhood": None},
    ]
    rishui_publish.resolve_in_polygon(rows, {}, set())
    assert [r["in_polygon"] for r in rows] == [False, False, False, None, None]


def test_scope_schn_is_the_seven_council_neighborhoods():
    assert "גבעת מרדכי" not in rishui_publish.SCOPE_SCHN
    assert "ימין משה" not in rishui_publish.SCOPE_SCHN
    assert "גוננים" not in rishui_publish.SCOPE_SCHN
    for name in (
        "קטמון הישנה",
        "רחביה",
        "מושבה גרמנית",
        "המושבה היוונית",
        "קריית שמואל",
        "טלביה",
        "נוה שאנן/ניות",
    ):
        assert name in rishui_publish.SCOPE_SCHN


# Section: Challenge and transport boundaries


def test_challenge_on_status():
    assert rishui_publish.is_challenge(403, "")
    assert rishui_publish.is_challenge(429, "")
    assert rishui_publish.is_challenge(503, "")
    assert not rishui_publish.is_challenge(200, "[]")


def test_challenge_on_body_markers():
    assert rishui_publish.is_challenge(200, "<title>Access Denied</title>")
    assert rishui_publish.is_challenge(200, "akamai bot manager")
    assert not rishui_publish.is_challenge(
        200, json.dumps([RAW_ROW], ensure_ascii=False)
    )


def test_summarize_lists_in_polygon_with_deadline():
    rows = rishui_publish.parse_rows(json.dumps([RAW_ROW]))
    rows[0]["in_polygon"] = True
    text = rishui_publish.summarize(rows)
    assert "active publications: 1" in text
    assert "2026/0439.00" in text
    assert "deadline 2026-11-13" in text


def test_probe_workflow_keeps_stop_on_challenge_contract():
    """The probe must run through the tunnel, make the single fetch, upload the
    artifact, and always tear the tunnel down (issue #519)."""
    workflow = (
        Path(__file__).parent.parent / ".github/workflows/rishui-publish-probe.yml"
    ).read_text()
    assert "workflow_dispatch" in workflow
    assert "scripts/vpn/l2tp.py up" in workflow
    assert "scripts/vpn/rishui_publish.py fetch --out publish-api.json" in workflow
    assert "if: always()" in workflow
    assert "scripts/vpn/l2tp.py down" in workflow


def test_parse_rows_rejects_null_or_container_keys():
    """myIndex is the dedup key and tik_num the permit join key: null or
    container values must be rejected, not silently deduped/printed."""
    for bad in (None, [], {}, True, ""):
        row = dict(RAW_ROW, myIndex=bad)
        with pytest.raises(ValueError):
            rishui_publish.parse_rows(json.dumps([row]))
    for bad in (None, 123, [], ""):
        row = dict(RAW_ROW, tik_num=bad)
        with pytest.raises(ValueError):
            rishui_publish.parse_rows(json.dumps([row]))
    # int and str myIndex are both fine (the live API returns ints)
    assert len(rishui_publish.parse_rows(json.dumps([RAW_ROW]))) == 1
    assert (
        len(rishui_publish.parse_rows(json.dumps([dict(RAW_ROW, myIndex="x1")]))) == 1
    )


EXPECTED_HEADERS = {
    "user-agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
    ),
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "accept-encoding": "gzip, deflate, br",
    "accept-language": "en-GB,en-US;q=0.9,en;q=0.8",
    "connection": "keep-alive",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
}


class _Response:
    status = 200

    def __init__(self, body=b"[]", encoding=None):
        self._body = body
        self.headers = {"Content-Encoding": encoding} if encoding else {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_sends_the_exact_browser_header_set(monkeypatch, tmp_path):
    seen = {}

    def fake_open(request, timeout=40):
        seen.update({k.lower(): v for k, v in request.headers.items()})
        return _Response()

    monkeypatch.setattr(rishui_publish._OPENER, "open", fake_open)
    assert rishui_publish.main(["fetch", "--out", str(tmp_path / "out.json")]) == 0
    # Host is added by the transport from the URL, not by this client.
    assert seen == EXPECTED_HEADERS


def _raw_deflate(data: bytes) -> bytes:
    compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    return compressor.compress(data) + compressor.flush()


@pytest.mark.parametrize(
    ("encoding", "compress"),
    [
        ("gzip", gzip.compress),
        ("deflate", zlib.compress),
        ("deflate", _raw_deflate),
        ("br", brotli.compress),
    ],
)
def test_fetch_decodes_every_advertised_encoding(encoding, compress, monkeypatch):
    payload = json.dumps([{"myIndex": 7, "tik_num": "2026/0001.00"}]).encode()
    monkeypatch.setattr(
        rishui_publish._OPENER,
        "open",
        lambda request, timeout=40: _Response(compress(payload), encoding),
    )
    rows = rishui_publish.fetch_publish()
    assert [row["tik_num"] for row in rows] == ["2026/0001.00"]


def test_fetch_fails_closed_on_an_encoding_it_cannot_decode(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        rishui_publish._OPENER,
        "open",
        lambda request, timeout=40: _Response(b"{}", "zstd"),
    )
    out = tmp_path / "out.json"
    assert rishui_publish.main(["fetch", "--out", str(out)]) == 1
    assert "unsupported response encoding: zstd" in capsys.readouterr().err
    assert not out.exists()


def test_fetch_hard_stops_on_redirect():
    """Single-GET contract: a redirect must not be followed (CodeRabbit #528)."""
    import urllib.error

    class _Resp:
        status = 200

        def read(self):
            return b"[]"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    calls = []

    def fake_open(req, timeout=40):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(
            req.full_url, 302, "Found", {"Location": "https://evil/"}, None
        )

    rishui_publish._OPENER.open = fake_open
    try:
        with pytest.raises(rishui_publish.ChallengeError):
            rishui_publish.fetch_publish("https://example/x")
    finally:
        pass
    assert calls == ["https://example/x"]  # exactly one attempt, no follow


def test_main_returns_challenge_exit_on_challenge(tmp_path, capsys):
    """Stop-on-challenge contract at the CLI boundary: exit 75, no output file."""

    def boom(*a, **k):
        raise rishui_publish.ChallengeError("HTTP 503")

    orig = rishui_publish.fetch_publish
    rishui_publish.fetch_publish = boom
    try:
        rc = rishui_publish.main(["fetch", "--out", str(tmp_path / "o.json")])
    finally:
        rishui_publish.fetch_publish = orig
    assert rc == 75
    assert not (tmp_path / "o.json").exists()
    assert "CHALLENGE" in capsys.readouterr().err


@pytest.mark.parametrize("kind", ["http", "transport", "timeout"])
@pytest.mark.parametrize("existing", [False, True])
def test_main_fetch_errors_fail_closed_without_retry_or_output_change(
    tmp_path,
    capsys,
    monkeypatch,
    kind,
    existing,
):
    import urllib.error

    output = tmp_path / "baseline.json"
    if existing:
        output.write_text("preserved baseline", encoding="utf-8")
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        if kind == "http":
            raise urllib.error.HTTPError(
                "https://private.invalid", 500, "secret body", {}, None
            )
        if kind == "transport":
            raise urllib.error.URLError("private network value")
        raise TimeoutError("private timeout value")

    monkeypatch.setattr(rishui_publish, "fetch_publish", fail)
    assert rishui_publish.main(["fetch", "--out", str(output)]) == 1
    assert calls == [1]
    assert (
        output.read_text(encoding="utf-8") == "preserved baseline"
        if existing
        else not output.exists()
    )
    diagnostic = capsys.readouterr().err
    assert "FETCH_FAILED:" in diagnostic and "no retry" in diagnostic
    assert "private" not in diagnostic and "secret body" not in diagnostic
    assert "500" in diagnostic if kind == "http" else "transport" in diagnostic


@pytest.mark.parametrize("status", [302, 403, 429, 503])
def test_hard_stop_status_does_not_read_error_body(
    status, tmp_path, capsys, monkeypatch
):
    import urllib.error

    class Unreadable:
        def read(self, *args):
            pytest.fail("known hard-stop status must not read body")

        def close(self):
            pass

    def fail(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://example.invalid", status, "private", {}, Unreadable()
        )

    monkeypatch.setattr(rishui_publish._OPENER, "open", fail)
    output = tmp_path / "baseline.json"
    output.write_text("preserved")
    assert rishui_publish.main(["fetch", "--out", str(output)]) == 75
    assert output.read_text() == "preserved"
    assert "CHALLENGE" in capsys.readouterr().err


def test_truncated_http500_has_fixed_diagnostic(tmp_path, capsys, monkeypatch):
    import http.client
    import io
    import urllib.error

    class Socket:
        def makefile(self, *args):
            return io.BytesIO(
                b"HTTP/1.1 500 PRIVATE_REASON\r\nContent-Length: 100\r\n\r\nshort"
            )

    response = http.client.HTTPResponse(Socket())
    response.begin()
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise urllib.error.HTTPError(
            "https://example.invalid", 500, "PRIVATE_REASON", {}, response
        )

    monkeypatch.setattr(rishui_publish._OPENER, "open", fail)
    output = tmp_path / "baseline.json"
    output.write_text("preserved")
    assert rishui_publish.main(["fetch", "--out", str(output)]) == 1
    assert calls == [1]
    assert output.read_text() == "preserved"
    assert (
        capsys.readouterr().err
        == "FETCH_FAILED: malformed or incomplete HTTP response; no retry; output unchanged\n"
    )


def test_decode_body_routes_corrupt_brotli_to_encoding_error():
    with pytest.raises(rishui_publish.EncodingError):
        rishui_publish.decode_body(b"not brotli at all", "br")


def test_decode_body_reports_missing_brotli_as_encoding_error(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "brotli":
            raise ModuleNotFoundError("No module named 'brotli'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(rishui_publish.EncodingError):
        rishui_publish.decode_body(b"payload", "br")


def test_watch_workflow_fetches_with_the_interpreter_that_has_the_lock():
    """sudo resolves python3 through secure_path, which is the system
    interpreter without requirements-lock.txt (2026-12-28: the fetch died on
    a missing brotli module before it ever made the request)."""
    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github/workflows/rishui-publish-watch.yml"
    ).read_text()
    fetch = [
        line for line in workflow.splitlines() if "rishui_publish.py fetch" in line
    ]
    assert fetch, "fetch command not found in the watch workflow"
    assert all('sudo "$(command -v python3)"' in line for line in fetch), fetch


# Section: address/parcel fallback and the permit-feed deadline (#1310)


def test_split_address_reads_the_feed_shape():
    assert rishui_publish.split_address("רבי מאיר 6 קטמון הישנה") == ("רבי מאיר", "6")
    assert rishui_publish.split_address("הרב חיים ברלין 2 קריית שמואל") == (
        "הרב חיים ברלין",
        "2",
    )
    assert rishui_publish.split_address("הרב חיים ברלין קריית שמואל") is None


def test_load_address_parcels_keeps_the_neighborhood_suffix(tmp_path):
    permits = tmp_path / "permits.json"
    permits.write_text(
        json.dumps(
            [
                {"address": "רבי מאיר 6 קטמון הישנה", "gush": 30005, "helka": 78},
                {"address": "רבי מאיר 6 קטמון הישנה", "gush": 30005, "helka": 78},
                {"address": "הרב חיים ברלין 2 קריית שמואל", "gush": 30024, "helka": 47},
                {"address": "הרב חיים ברלין 2 רחביה", "gush": 30024, "helka": 99},
                {"address": "רחוב בלי מספר קטמון", "gush": 30005, "helka": 1},
            ]
        ),
        encoding="utf-8",
    )
    parcels = rishui_publish.load_address_parcels(permits)
    assert parcels[("רבי מאיר", "6")] == [((30005, 78), "קטמון הישנה")]
    assert set(parcels[("הרב חיים ברלין", "2")]) == {
        ((30024, 47), "קריית שמואל"),
        ((30024, 99), "רחביה"),
    }
    assert ("רחוב בלי מספר", "קטמון") not in parcels


def test_parse_declared_parcel_reads_the_place_description():
    row = {"place_description": "רחוב הרב ברלין 2 גוש 30024 חלקה 47"}
    assert rishui_publish.parse_declared_parcel(row) == (30024, 47)
    assert rishui_publish.parse_declared_parcel({"place_description": None}) is None
    assert (
        rishui_publish.parse_declared_parcel({"place_description": "גוש 30024"}) is None
    )


def test_fallback_places_a_row_by_its_declared_parcel():
    rows = [
        {
            "tik_num": "2026/0489.00",
            "neighborhood": "קריית שמואל",
            "place_description": "רחוב הרב ברלין 2 גוש 30024 חלקה 47",
        },
        {
            "tik_num": "2026/0490.00",
            "neighborhood": "קריית שמואל",
            "place_description": "גוש 30024 חלקה 999",
        },
    ]
    rishui_publish.resolve_parcel_fallbacks(rows, {}, {(30024, 47)})
    assert [r["in_polygon"] for r in rows] == [True, False]
    assert rows[0]["in_polygon_source"] == rishui_publish.DECLARED_PARCEL_SOURCE


def test_fallback_places_a_row_by_its_address_and_neighborhood():
    address = {("רבי מאיר", "6"): [((30005, 78), "קטמון הישנה")]}
    rows = [
        {
            "tik_num": "1977/0533.06",
            "neighborhood": "קטמון הישנה",
            "street": "רבי מאיר",
            "house_number": "6",
        },
        {
            "tik_num": "1977/0533.07",
            "neighborhood": "רחביה",
            "street": "רבי מאיר",
            "house_number": "6",
        },
        {
            "tik_num": "1977/0533.08",
            "neighborhood": None,
            "street": "רבי מאיר",
            "house_number": "6",
        },
    ]
    rishui_publish.resolve_parcel_fallbacks(rows, address, {(30005, 78)})
    assert rows[0]["in_polygon"] is True
    assert rows[0]["in_polygon_source"] == rishui_publish.ADDRESS_PARCEL_SOURCE
    assert rows[1].get("in_polygon") is None  # label disagrees with the suffix
    assert rows[2].get("in_polygon") is None  # no label: stays unresolved


def test_fallback_refuses_an_address_with_two_parcels():
    address = {
        ("הרב חיים ברלין", "2"): [
            ((30024, 47), "קריית שמואל"),
            ((30024, 99), "קריית שמואל"),
        ]
    }
    rows = [
        {
            "tik_num": "x",
            "neighborhood": "קריית שמואל",
            "street": "הרב חיים ברלין",
            "house_number": "2",
        },
    ]
    rishui_publish.resolve_parcel_fallbacks(rows, address, {(30024, 47), (30024, 99)})
    assert rows[0].get("in_polygon") is None


def test_fallback_leaves_label_less_rows_unresolved():
    rows = [
        {
            "tik_num": "x",
            "neighborhood": None,
            "street": "רבי מאיר",
            "house_number": "6",
        }
    ]
    rishui_publish.resolve_parcel_fallbacks(
        rows, {("רבי מאיר", "6"): [((30005, 78), "קטמון הישנה")]}, {(30005, 78)}
    )
    assert rows[0].get("in_polygon") is None
    assert "in_polygon_source" not in rows[0]


def test_fallback_leaves_out_of_scope_labels_alone():
    rows = [
        {
            "tik_num": "x",
            "neighborhood": "רמות",
            "street": "רבי מאיר",
            "house_number": "6",
            "in_polygon": False,
        }
    ]
    rishui_publish.resolve_parcel_fallbacks(
        rows, {("רבי מאיר", "6"): [((30005, 78), "קטמון הישנה")]}, {(30005, 78)}
    )
    assert rows[0]["in_polygon"] is False
    assert "in_polygon_source" not in rows[0]


def test_known_parcel_result_is_not_overwritten_by_a_fallback():
    rows = [
        {
            "tik_num": "a",
            "neighborhood": "רחביה",
            "street": "רבי מאיר",
            "house_number": "6",
            "in_polygon": False,
        }
    ]
    rishui_publish.resolve_parcel_fallbacks(
        rows, {("רבי מאיר", "6"): [((30005, 78), "קטמון הישנה")]}, {(30005, 78)}
    )
    assert rows[0]["in_polygon"] is False
    assert "in_polygon_source" not in rows[0]


def test_fill_deadlines_uses_the_window_and_refuses_a_stale_one(tmp_path):
    permits = tmp_path / "permits.json"
    permits.write_text(
        json.dumps(
            {
                "generated": "2026-12-30",
                "requests": [
                    {
                        "tik_num": "1971/0766.04",
                        "publication_start": "2026-12-13",
                        "publication_end_planned": "2027-01-19",
                    },
                    {
                        "tik_num": "1984/0071.06",
                        "publication_start": "2026-12-20",
                        "publication_end_planned": "2023-04-25",
                    },
                    {
                        "tik_num": "1997/0473.07",
                        "publication_start": "",
                        "publication_end_planned": "",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    windows = rishui_publish.load_tik_publication_windows(permits)
    rows = [
        {
            "tik_num": "1971/0766.04",
            "publication_date": "2026-12-13",
            "objection_deadline": None,
        },
        {
            "tik_num": "1984/0071.06",
            "publication_date": "2026-12-20",
            "objection_deadline": None,
        },
        {
            "tik_num": "1997/0473.07",
            "publication_date": "2026-12-17",
            "objection_deadline": None,
        },
        {
            "tik_num": "2026/0001.00",
            "publication_date": None,
            "objection_deadline": "2026-12-25",
        },
    ]
    rishui_publish.fill_deadlines(rows, windows)
    assert rows[0]["objection_deadline"] == "2027-01-19"
    assert (
        rows[0]["objection_deadline_source"]
        == rishui_publish.PERMIT_FEED_DEADLINE_SOURCE
    )
    assert rows[1]["objection_deadline"] is None  # stale window suppressed
    assert rows[2]["objection_deadline"] is None
    assert rows[3]["objection_deadline"] == "2026-12-25"
    assert "objection_deadline_source" not in rows[3]


def test_fill_deadlines_uses_the_feed_start_when_the_page_has_no_date(tmp_path):
    permits = tmp_path / "permits.json"
    permits.write_text(
        json.dumps(
            [
                {
                    "tik_num": "a",
                    "publication_start": "2026-12-01",
                    "publication_end_planned": "2026-12-29",
                }
            ]
        ),
        encoding="utf-8",
    )
    rows = [{"tik_num": "a", "publication_date": None, "objection_deadline": None}]
    rishui_publish.fill_deadlines(
        rows, rishui_publish.load_tik_publication_windows(permits)
    )
    assert rows[0]["objection_deadline"] == "2026-12-29"


def test_fill_deadlines_needs_an_anchor_to_trust_a_window(tmp_path):
    permits = tmp_path / "permits.json"
    permits.write_text(
        json.dumps([{"tik_num": "a", "publication_end_planned": "2026-12-29"}]),
        encoding="utf-8",
    )
    rows = [{"tik_num": "a", "publication_date": None, "objection_deadline": None}]
    rishui_publish.fill_deadlines(
        rows, rishui_publish.load_tik_publication_windows(permits)
    )
    assert rows[0]["objection_deadline"] is None


def test_split_address_parts_normalizes_and_slices_the_suffix():
    assert rishui_publish.split_address_parts("  רבי   מאיר 6   קטמון הישנה ") == (
        "רבי מאיר",
        "6",
        "קטמון הישנה",
    )
    assert rishui_publish.split_address_parts("הרב חיים ברלין 2") == (
        "הרב חיים ברלין",
        "2",
        "",
    )


def test_split_address_parts_accepts_a_letter_or_sub_number():
    assert rishui_publish.split_address_parts("רבי מאיר 6א קטמון הישנה") == (
        "רבי מאיר",
        "6א",
        "קטמון הישנה",
    )
    assert rishui_publish.split_address_parts("קרן היסוד 18/2 טלביה") == (
        "קרן היסוד",
        "18/2",
        "טלביה",
    )


def test_label_matches_handles_the_slash_labels():
    assert rishui_publish.label_matches("טלביה/המוגרבים", "טלביה")
    assert rishui_publish.label_matches("נוה שאנן/ניות", "ניות")
    assert rishui_publish.label_matches("קטמון הישנה", "קטמון הישנה")
    assert not rishui_publish.label_matches("קטמון הישנה", "רחביה")
    assert not rishui_publish.label_matches("", "קטמון הישנה")
    # Padding around the slash or the label must not defeat the match.
    assert rishui_publish.label_matches("טלביה / המוגרבים", "טלביה")
    assert rishui_publish.label_matches(" טלביה/המוגרבים ", "המוגרבים")
    assert rishui_publish.label_matches("נוה שאנן / ניות", "ניות")


def test_address_parcels_match_a_slash_label_suffix(tmp_path):
    permits = tmp_path / "permits.json"
    permits.write_text(
        json.dumps([{"address": "קרן היסוד 18 טלביה", "gush": 30027, "helka": 50}]),
        encoding="utf-8",
    )
    parcels = rishui_publish.load_address_parcels(permits)
    rows = [
        {
            "tik_num": "1997/0473.07",
            "neighborhood": "טלביה/המוגרבים",
            "street": "קרן היסוד",
            "house_number": "18",
        },
    ]
    rishui_publish.resolve_parcel_fallbacks(rows, parcels, {(30027, 50)})
    assert rows[0]["in_polygon"] is True
    assert rows[0]["in_polygon_source"] == rishui_publish.ADDRESS_PARCEL_SOURCE


def test_row_loaders_agree_with_the_path_loaders(tmp_path):
    permits = tmp_path / "permits.json"
    permits.write_text(
        json.dumps(
            {
                "generated": "2026-12-30",
                "requests": [
                    {
                        "tik_num": "a",
                        "gush": 30005,
                        "helka": 78,
                        "address": "רבי מאיר 6 קטמון הישנה",
                        "publication_start": "2026-12-21",
                        "publication_end_planned": "2027-01-19",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    rows = rishui_publish.load_permit_rows(permits)
    assert rishui_publish.tik_parcels_from_rows(
        rows
    ) == rishui_publish.load_tik_parcels(permits)
    assert rishui_publish.address_parcels_from_rows(
        rows
    ) == rishui_publish.load_address_parcels(permits)
    assert rishui_publish.publication_windows_from_rows(
        rows
    ) == rishui_publish.load_tik_publication_windows(permits)
