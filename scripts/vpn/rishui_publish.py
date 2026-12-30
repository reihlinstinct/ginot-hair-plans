"""Active s.149 publications list from the municipality's Rishui149 API (issue #519).

One GET through the owner-operated L2TP tunnel. Stop-on-challenge contract:
HTTP 403/429/503 or a challenge-shaped body exits 75 with no retry and no
workaround; argparse usage errors keep their own exit 2, so a caller can
never mistake a malformed invocation for a municipal block. The payload carries only public notice fields (tik number, street,
house number, neighborhood, dates) - no personal data.
"""

from __future__ import annotations

import argparse
import gzip
import http.client
import json
import re
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path

PUBLISH_URL = (
    "https://jergisrishuimessages.jerusalem.muni.il"
    "/Rishui149/api/publish/?fromDate=&toDate=&tik_num=&streetcode=&schncode=&betokef=true"
)
# Owner decision, 2026-12-27: the site answered our previous single-header
# request with HTTP 403, while the same URL returned 200 to a browser from
# his own line - and also to a bare curl from that line, which is why the
# header set below is not a proven discriminator. He directed sending what a
# Safari navigation sends and letting the next scheduled run settle it. If it
# still refuses, the remaining variable is the network path, not the request.
# Still one GET, no cookies, no retry, redirects not followed.
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Accept-Language": "en-GB,en-US;q=0.9,en;q=0.8",
    "Connection": "keep-alive",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
}
CHALLENGE_STATUSES = {403, 429, 503}
# Distinct from argparse's usage-error exit 2: a caller that tolerates a
# challenge must not also tolerate a malformed command line.
CHALLENGE_EXIT = 75
CHALLENGE_MARKERS = ("access denied", "akamai", "captcha", "challenge")

# Scope (issue #527, user-confirmed 2026-10-26): the Ginot HaIr council area is
# the 7 neighborhoods listed by the council itself - המושבה הגרמנית, המושבה
# היוונית, רחביה, טלביה, קטמון הישנה, קריית שמואל, ניות. A publication is in
# scope iff BOTH: its neighborhood label is one of the 7 (with the municipal
# spelling variants below) AND its tik resolves (via the tracker's permit rows)
# to a parcel inside the council polygon parcel set. The exported polygon alone
# is too wide (it spans the Katamonim/Givat Orden/San Simon/Talpiot belt).
SCOPE_SCHN = frozenset(
    {
        "קטמון הישנה",
        "רחביה",
        "קריית שמואל",
        "מושבה גרמנית",
        "המושבה היוונית",
        "טלביה",
        "טלביה/המוגרבים",
        "נוה שאנן/ניות",
    }
)


class EncodingError(Exception):
    """A response encoding we advertised but cannot decode."""


class ChallengeError(Exception):
    """Anti-bot challenge or access denial: hard stop (exit 2), never worked around."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Single-GET contract: never follow redirects. A redirect would turn the
    one allowed request into several (and is how anti-bot systems bounce
    clients), so it is surfaced as an HTTPError and stopped on."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)

# Keys the pipeline reads upstream (issue #805). The diagnostic projection
# tracks their presence/type plus an allowlisted raw copy, so a null in the
# normalized output can be told apart from a missing or renamed upstream key.
TRACKED_KEYS = ("PD900", "DocId", "ED800", "ED700")
# Raw values retained per row: public notice fields only (dates and the
# municipality's document id) - never whole upstream payloads or personal data.
RAW_KEYS = ("PD900", "DocId", "ED800", "ED700")
KNOWN_KEYS = frozenset(
    {
        "myIndex",
        "tik_num",
        "rehov",
        "misp_bait",
        "schn",
        "teur_makom",
        "connectedRecID",
        *TRACKED_KEYS,
    }
)


_DATE_LIKE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_DATE_FIELDS = ("PD900", "ED800", "ED700")
_MAX_RAW_LEN = 32
_MAX_DOC_ID_LEN = 64
_MAX_UNEXPECTED_KEYS = 20
_MAX_KEY_LEN = 64


# Section: Publication fetch


def decode_body(raw: bytes, encoding: str | None) -> str:
    """Decode a response body for the encodings we advertise.

    We send `Accept-Encoding: gzip, deflate, br`, so all three must decode;
    anything else is a hard failure rather than a parse error on compressed
    bytes.
    """
    name = (encoding or "").strip().lower()
    if name in {"", "identity"}:
        return raw.decode("utf-8", errors="replace")
    if name == "gzip":
        return gzip.decompress(raw).decode("utf-8", errors="replace")
    if name == "deflate":
        try:
            return zlib.decompress(raw).decode("utf-8", errors="replace")
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS).decode(
                "utf-8", errors="replace"
            )
    if name == "br":
        # Imported here so the module loads on an interpreter that has no
        # brotli: the fetch step runs under sudo, which can resolve python3 to
        # a system interpreter without our pinned packages. A missing decoder
        # is an encoding error, never a municipal challenge.
        try:
            import brotli
        except ModuleNotFoundError as exc:
            raise EncodingError("brotli is not installed on this interpreter") from exc
        try:
            return brotli.decompress(raw).decode("utf-8", errors="replace")
        except brotli.error as exc:
            raise EncodingError(f"brotli decode failed: {exc}") from exc
    raise EncodingError(f"unsupported response encoding: {name}")


def fetch_publish(url: str = PUBLISH_URL, timeout: int = 40) -> list[dict]:
    req = urllib.request.Request(url, headers=dict(REQUEST_HEADERS))
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            status = resp.status
            body = decode_body(resp.read(), resp.headers.get("Content-Encoding"))
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise ChallengeError(f"HTTP {exc.code} redirect (not followed)") from exc
        if exc.code in CHALLENGE_STATUSES:
            raise ChallengeError(f"HTTP {exc.code}") from exc
        body = (
            decode_body(exc.read(), exc.headers.get("Content-Encoding"))
            if exc.fp
            else ""
        )
        if is_challenge(exc.code, body):
            raise ChallengeError(f"HTTP {exc.code}") from exc
        raise
    if is_challenge(status, body):
        raise ChallengeError(f"HTTP {status}")
    return parse_rows(body)


def is_challenge(status: int, body: str) -> bool:
    if status in CHALLENGE_STATUSES:
        return True
    low = body.lower()
    return any(marker in low for marker in CHALLENGE_MARKERS)


def parse_rows(payload: str) -> list[dict]:
    data = json.loads(payload)
    if not isinstance(data, list):
        raise TypeError("publish API did not return a list")
    rows = []
    for item in data:
        if not isinstance(item, dict):
            raise TypeError("unexpected publish API row shape")
        # myIndex is the dedup key and tik_num the permit join key: both must
        # be real scalars, not null/containers (a null myIndex would collapse
        # detect_new's known-set onto one key).
        my_index = item.get("myIndex")
        tik_num = item.get("tik_num")
        if (
            isinstance(my_index, bool)
            or not isinstance(my_index, (int, str))
            or my_index == ""
        ):
            raise ValueError("unexpected publish API row shape: bad myIndex")
        if not isinstance(tik_num, str) or not tik_num:
            raise ValueError("unexpected publish API row shape: bad tik_num")
        rows.append(normalize_row(item))
    return rows


def normalize_row(item: dict) -> dict:
    return {
        "myIndex": item["myIndex"],
        "tik_num": item["tik_num"],
        "street": item.get("rehov"),
        "house_number": item.get("misp_bait"),
        "neighborhood": item.get("schn"),
        "place_description": item.get("teur_makom"),
        "publication_date": _date(item.get("ED800")),
        "objection_deadline": _date(item.get("PD900")),
        "ed700": _date(item.get("ED700")),
        "connected_rec_id": item.get("connectedRecID"),
        "doc_id": item.get("DocId"),
        "diagnostics": row_diagnostics(item),
    }


def _date(value: object) -> str | None:
    if not value:
        return None
    return str(value)[:10]


# Section: Source diagnostics


def row_diagnostics(item: dict) -> dict:
    """Privacy-safe schema diagnostics for one upstream row (issue #805).

    Key names of unexpected fields are schema information, not data, so they
    are safe to keep; their VALUES are never copied. A renamed upstream key
    shows up as the expected key missing plus a new unexpected key name.
    """
    unexpected = sorted(str(k)[:_MAX_KEY_LEN] for k in item if k not in KNOWN_KEYS)
    return {
        "fields": {key: _field_diag(item, key) for key in TRACKED_KEYS},
        "raw": {key: _raw_copy(key, item.get(key)) for key in RAW_KEYS},
        "unexpected_keys": unexpected[:_MAX_UNEXPECTED_KEYS],
        "unexpected_keys_total": len(unexpected),
    }


def _field_diag(item: dict, key: str) -> dict:
    if key not in item:
        return {"present": False, "null": False, "type": "missing"}
    value = item[key]
    if value is None:
        return {"present": True, "null": True, "type": "null"}
    diag = {"present": True, "null": False, "type": type(value).__name__}
    if key in _DATE_FIELDS:
        diag["date_like"] = isinstance(value, str) and bool(_DATE_LIKE.match(value))
    return diag


def _raw_copy(key: str, value: object) -> object:
    """Bounded raw copy (issue #805): dates only when date-like strings, DocId
    only as a short scalar, everything truncated; containers and oversized
    values are never copied - the row drift is still visible via fields[]."""
    if value is None:
        return None
    if key in _DATE_FIELDS:
        if isinstance(value, str) and _DATE_LIKE.match(value):
            return value[:_MAX_RAW_LEN]
        return {"omitted": type(value).__name__}
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return {"omitted": type(value).__name__}
    text = str(value)
    if len(text) > _MAX_DOC_ID_LEN:
        return {"omitted": type(value).__name__}
    return text[:_MAX_RAW_LEN]


# Section: Verified scope joins


DECLARED_PARCEL_SOURCE = "declared_parcel"
ADDRESS_PARCEL_SOURCE = "address_parcel_fallback"
PERMIT_FEED_DEADLINE_SOURCE = "permit_feed_publication_end"


def split_address_parts(address: object) -> tuple[str, str, str] | None:
    """(street, house, suffix) from the permit feed's single address string.

    The feed writes "רבי מאיר 6 קטמון הישנה": street, then the house number,
    then the neighborhood. A house number may carry a letter or a sub-number
    (6א, 6/1). The suffix is sliced from the same normalized text the street and
    number were read from, so doubled or leading spaces cannot shift it.
    """
    text = re.sub(r"\s+", " ", str(address or "")).strip()
    match = re.match(r"^(.*?)\s+(\d{1,4}[א-ת]?(?:/\d{1,3})?)(?:\s|$)", text)
    if not match:
        return None
    return match.group(1).strip(), match.group(2), text[match.end(2) :].strip()


def split_address(address: object) -> tuple[str, str] | None:
    """(street, house) from the feed address; see split_address_parts."""
    parts = split_address_parts(address)
    return None if parts is None else (parts[0], parts[1])


def label_matches(label: str, suffix: str) -> bool:
    """True when the row's neighborhood label names the feed's address suffix.

    Two scope labels carry a slash (טלביה/המוגרבים, נוה שאנן/ניות) while the
    feed suffix usually names one of the two, so either part may match.
    """
    label = label.strip()
    if not label:
        return False
    if label in suffix:
        return True
    parts = [part.strip() for part in label.split("/")]
    return any(part and part in suffix for part in parts)


def load_permit_rows(permit_requests: Path) -> list[dict]:
    """The permit feed's request rows, read once per run."""
    data = json.loads(Path(permit_requests).read_text(encoding="utf-8"))
    rows = (
        data
        if isinstance(data, list)
        else data.get("rows") or data.get("requests") or []
    )
    return [row for row in rows if isinstance(row, dict)]


def load_address_parcels(
    permit_requests: Path,
) -> dict[tuple[str, str], list[tuple[tuple[int, int], str]]]:
    """(street, house) -> [(parcel, neighborhood suffix)] from the feed."""
    return address_parcels_from_rows(load_permit_rows(permit_requests))


def address_parcels_from_rows(
    rows: list[dict],
) -> dict[tuple[str, str], list[tuple[tuple[int, int], str]]]:
    """Address parcels from already-loaded feed rows.

    Used when a publication's case number is missing from the tracker but the
    same address is in the feed (2026/0489.00 at הרב חיים ברלין 2, whose case
    row never appears). The suffix is kept so a match can be checked against
    the row's own neighborhood instead of trusting the street number alone.
    """
    seen: dict[tuple[str, str], list[tuple[tuple[int, int], str]]] = {}
    for row in rows:
        if not (row.get("gush") and row.get("helka")):
            continue
        parts = split_address_parts(row.get("address"))
        if parts is None:
            continue
        street, house, suffix = parts
        entry = ((int(row["gush"]), int(row["helka"])), suffix)
        entries = seen.setdefault((street, house), [])
        if entry not in entries:
            entries.append(entry)
    return seen


def parse_declared_parcel(row: dict) -> tuple[int, int] | None:
    """Parcel written into the row's own place description.

    Some rows carry "גוש 30024 חלקה 47" in the place description; that is the
    case's own parcel, so it can place a row whose case is not in the feed.
    """
    text = str(row.get("place_description") or "")
    match = re.search(r"גוש\s*(\d{3,6})\D{1,12}?חלקה\s*(\d{1,6})", text)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def load_tik_publication_windows(
    permit_requests: Path,
) -> dict[str, dict[str, str | None]]:
    """tik_num -> the permit feed's own publication window (start and end)."""
    return publication_windows_from_rows(load_permit_rows(permit_requests))


def publication_windows_from_rows(
    rows: list[dict],
) -> dict[str, dict[str, str | None]]:
    """Publication windows from already-loaded feed rows."""
    windows: dict[str, dict[str, str | None]] = {}
    for row in rows:
        if not row.get("tik_num"):
            continue
        start = _date(row.get("publication_start"))
        end = _date(row.get("publication_end_planned"))
        if start or end:
            windows[row["tik_num"]] = {"start": start, "end": end}
    return windows


def fill_deadlines(
    rows: list[dict], windows: dict[str, dict[str, str | None]]
) -> list[dict]:
    """Fill a missing objection deadline from the permit feed's window end.

    The publications page records the objection end only for some rows (PD900);
    the permit record for the same case carries publication_end_planned, which
    is the city's own end of the window (1971/0766.04: published 2026-12-13,
    ends 2027-01-19). A deadline the page states is never overwritten, and the
    source is stamped so the baseline shows where the date came from.
    """
    for row in rows:
        if row.get("objection_deadline"):
            continue
        window = windows.get(row.get("tik_num")) or {}
        end = window.get("end")
        if not end:
            continue
        # A window that ends before the row was published belongs to an earlier
        # round of the same case (1984/0071.06 carries a 2023 end while its
        # publication is in 2026), so it is not this publication's deadline.
        # With no anchor at all there is nothing to check it against.
        anchor = row.get("publication_date") or window.get("start")
        if not anchor or end < anchor:
            continue
        row["objection_deadline"] = end
        row["objection_deadline_source"] = PERMIT_FEED_DEADLINE_SOURCE
    return rows


def resolve_parcel_fallbacks(
    rows: list[dict],
    address_parcels: dict[tuple[str, str], list[tuple[tuple[int, int], str]]],
    parcel_keys: set[tuple[int, int]],
) -> list[dict]:
    """Place rows whose case number the tracker does not know, without guessing.

    Runs after the curated point evidence, so a human-verified record always
    wins. A row is placed by the parcel it declares, else by the parcel the feed
    holds for the same street and house - and that match must be unique among
    the entries whose neighborhood suffix agrees with the row's own label.
    """
    for row in rows:
        if row.get("in_polygon") is not None:
            continue
        label = row.get("neighborhood")
        # No label means nothing in the row can be tested against the scope
        # list, so it stays unresolved - the same rule the parcel join follows.
        if not label or label not in SCOPE_SCHN:
            continue
        parcel = parse_declared_parcel(row)
        source = DECLARED_PARCEL_SOURCE if parcel is not None else None
        if parcel is None:
            street = re.sub(r"\s+", " ", str(row.get("street") or "")).strip()
            house = str(row.get("house_number") or "").strip()
            entries = address_parcels.get((street, house), [])
            matching = {
                candidate
                for candidate, suffix in entries
                if label_matches(label, suffix)
            }
            if len(matching) == 1:
                parcel = next(iter(matching))
                source = ADDRESS_PARCEL_SOURCE
        if parcel is None:
            continue
        row["in_polygon"] = parcel in parcel_keys
        row["in_polygon_source"] = source
    return rows


def resolve_in_polygon(
    rows: list[dict],
    tik_parcels: dict[str, tuple[int, int]],
    parcel_keys: set[tuple[int, int]],
) -> list[dict]:
    """Stamp each row: in_polygon True (neighborhood in the 7 AND parcel inside
    the polygon), False otherwise, or None when the neighborhood is in scope but
    the tik is unknown (not yet in the tracker) and must not be silently dropped.

    Scope is an AND, so a label that is present and outside the seven decides the
    verdict on its own: the row is out of area whatever the case number resolves
    to, and stamping it None would surface an out-of-area publication as
    UNRESOLVED (#1262). A row with no label at all stays unresolved: nothing in
    it can be tested against the scope list."""
    for row in rows:
        label = row.get("neighborhood")
        if label and label not in SCOPE_SCHN:
            row["in_polygon"] = False
            continue
        parcel = tik_parcels.get(row["tik_num"])
        if not label or parcel is None:
            row["in_polygon"] = None
        else:
            row["in_polygon"] = parcel in parcel_keys
    return rows


def load_parcel_keys(parcels_geojson: Path) -> set[tuple[int, int]]:
    data = json.loads(Path(parcels_geojson).read_text(encoding="utf-8"))
    keys = set()
    for feature in data["features"]:
        props = feature.get("properties", {})
        if props.get("gush") and props.get("helka"):
            keys.add((int(props["gush"]), int(props["helka"])))
    return keys


def load_tik_parcels(permit_requests: Path) -> dict[str, tuple[int, int]]:
    """tik_num -> parcel from the permit feed (reads the file once)."""
    return tik_parcels_from_rows(load_permit_rows(permit_requests))


def tik_parcels_from_rows(rows: list[dict]) -> dict[str, tuple[int, int]]:
    """tik_num -> parcel from already-loaded feed rows."""
    mapping = {}
    for row in rows:
        if row.get("tik_num") and row.get("gush") and row.get("helka"):
            mapping[row["tik_num"]] = (int(row["gush"]), int(row["helka"]))
    return mapping


# Section: Change reporting


def detect_new(old_rows: list[dict], new_rows: list[dict]) -> list[dict]:
    known = {row["myIndex"] for row in old_rows}
    return [row for row in new_rows if row["myIndex"] not in known]


def summarize(rows: list[dict]) -> str:
    """Human summary of a fetch. Handles both scope-stamped rows (watch path,
    every row carries in_polygon) and raw rows (probe path, falls back to the
    neighborhood filter so the probe artifact stays meaningful)."""
    if any("in_polygon" in row for row in rows):
        inside = [r for r in rows if r.get("in_polygon") is True]
        unresolved = [r for r in rows if r.get("in_polygon") is None]
        lines = [
            f"active publications: {len(rows)}",
            (
                f"inside Ginot HaIr polygon: {len(inside)}; "
                f"unresolved tik (not in tracker): {len(unresolved)}"
            ),
        ]
        shown = inside + unresolved
    else:
        shown = [r for r in rows if r.get("neighborhood") in SCOPE_SCHN]
        lines = [
            f"active publications: {len(rows)}",
            f"in tracked neighborhoods: {len(shown)}",
        ]
    for row in shown:
        deadline = row["objection_deadline"] or "-"
        marker = "" if row.get("in_polygon", True) else " [UNRESOLVED]"
        lines.append(
            f"  {row['tik_num']} | {row['street']} {row['house_number']} | "
            f"{row['neighborhood']} | published {row['publication_date']} | deadline {deadline}{marker}"
        )
    return "\n".join(lines)


# Section: Command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    fetch_cmd = sub.add_parser(
        "fetch", help="fetch the active publications list (one request)"
    )
    fetch_cmd.add_argument("--out", required=True, help="output JSON path")
    args = parser.parse_args(argv)
    if args.cmd == "fetch":
        try:
            rows = fetch_publish()
        except ChallengeError as exc:
            print(f"CHALLENGE: {exc}; hard stop, no retry", file=sys.stderr)
            return CHALLENGE_EXIT
        except EncodingError as exc:
            print(
                f"FETCH_FAILED: {exc}; no retry; output unchanged",
                file=sys.stderr,
            )
            return 1
        except urllib.error.HTTPError as exc:
            print(
                f"FETCH_FAILED: upstream HTTP {exc.code}; no retry; output unchanged",
                file=sys.stderr,
            )
            return 1
        except http.client.HTTPException:
            print(
                "FETCH_FAILED: malformed or incomplete HTTP response; no retry; output unchanged",
                file=sys.stderr,
            )
            return 1
        except (urllib.error.URLError, OSError):
            print(
                "FETCH_FAILED: transport error; no retry; output unchanged",
                file=sys.stderr,
            )
            return 1
        Path(args.out).write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(summarize(rows))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
