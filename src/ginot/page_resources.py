"""Shared literal page resources and HTML escaping. No rendering side effects."""

import html

_CSS = """body{font-family:system-ui,Arial;max-width:1100px;margin:1em auto;padding:0 1em;background:#f3f6ff;color:#1f2937}
h1{color:#101f5b;border-right:6px solid #387e6a;padding-right:12px}
h2{color:#101f5b}
a{color:#007996}
table{border-collapse:collapse;width:100%;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 3px rgba(16,31,91,.08)}
td,th{border:1px solid #dde4f6;padding:4px 8px;font-size:14px}
th{background:#101f5b;color:#fff;position:sticky;top:0}
th button{background:none;border:0;font:inherit;color:inherit;cursor:pointer;padding:0}
th button.sorted-asc::after{content:" ▲"}th button.sorted-desc::after{content:" ▼"}
tbody tr:nth-of-type(even){background:#f3f6ff}
.chip{border-radius:8px;padding:1px 8px;background:#dde4f6;color:#101f5b;white-space:nowrap}
.chip.c-deposit{background:#e8c31d;color:#1f2937}.chip.c-review{background:#007996;color:#fff}
.chip.c-cond{background:#c8a4de;color:#1f2937}.chip.c-decision{background:#ff8c00;color:#1f2937}
.chip.c-inproc{background:#387e6a;color:#fff}.chip.c-approved{background:#4c7f24;color:#fff}
.chip.c-closed{background:#ececec;color:#686868;text-decoration:line-through}
.lang-switch{font-size:14px;margin:0 0 8px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.lang-switch select{font-size:16px;min-height:40px;max-width:100%;padding:0 8px;border:1px solid #101f5b;border-radius:8px;background:#fff;color:#101f5b}
.cta-email{display:inline-block;background:#2f7f68;color:#fff;font-weight:700;text-decoration:none;border-radius:8px;padding:10px 16px;min-height:24px}
.cta-email:hover,.cta-email:focus{background:#101f5b;color:#fff}
.legend{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px;margin:4px 0 8px}
.legend .chip{cursor:pointer}
button.chip{font:inherit;border:0}
.more-statuses{flex:1 1 100%}
.more-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.more-statuses summary{display:inline-block;cursor:pointer;color:#101f5b;font-weight:700}
.legend .chip.sel{outline:2px solid #101f5b;outline-offset:1px}
.derived{color:#666}.new td{background:#fdf3d7}
#filters,#pfilters{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 8px;
padding:10px;border:1px solid #dde4f6;border-radius:10px;background:#fff;box-shadow:0 1px 3px rgba(16,31,91,.08)}
#filters input[type=search],#pfilters input[type=search]{flex:1;min-width:180px}
#fcount{font-size:12px;color:#555}
#more,#freset,#pfreset{background:#387e6a;color:#fff;border:0;border-radius:8px;cursor:pointer}
#more{margin:6px 0;padding:8px 16px}
#freset,#pfreset{padding:6px 12px}
tr.filtered-out{display:none}
.pub-missing{color:#8a6d00;font-size:.85em;font-style:italic}
#permits-table .schuna-val{display:none}
#permits-table.show-schuna .schuna-val{display:block;font-size:13px;color:#666}
.pub-official{color:#1f6b3a;font-size:.85em;font-weight:600}
#urgent-list{background:#fff;border:1px solid #dde4f6;border-right:4px solid #e61b2e;border-radius:10px;padding:10px 14px;list-style:none;margin:0}
#changes-list{background:#fff;border:1px solid #dde4f6;border-right:4px solid #387e6a;border-radius:10px;padding:10px 14px;list-style:none;margin:0}
#changes-list li{margin:4px 0}
.changes-panel summary{cursor:pointer;margin:14px 0 8px}.changes-panel summary h2{display:inline;margin:0}#chfilter{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px}#chfilter .chip{cursor:pointer;padding:8px 12px;font-size:14px}#chfilter .chip[aria-pressed=true]{outline:2px solid #101f5b;outline-offset:1px;font-weight:700}#chfilter .chip[aria-pressed=true]::before{content:'\\2713 '}
.ai-banner{background:#fff;border:1px solid #dde4f6;border-right:4px solid #c8a4de;border-radius:10px;padding:10px 14px;margin:0 0 14px}
.draft-note{background:#fdf3d7;border:1px solid #e8c31d;border-right:4px solid #e8c31d;border-radius:10px;padding:10px 14px;margin:0 0 14px}
.review-body{background:#fff;border:1px solid #dde4f6;border-radius:10px;padding:14px 18px;max-width:900px}
.review-body h1{font-size:22px}.review-body h2{font-size:18px;margin-top:18px}.review-body h3{font-size:16px}
.review-body li{margin:4px 0}
.external-reviews{max-width:900px;margin:14px 0;border:1px dashed #9aa6c8;border-radius:10px;padding:8px 14px;background:#f7f8fc}
.external-reviews summary{cursor:pointer;font-weight:600}.ext-note,.ext-meta{color:#5a6485;font-size:13px}
#urgent-list li{margin:4px 0}
#datasets-list li{margin:4px 0}
footer{margin-top:24px;padding-top:10px;border-top:1px solid #dde4f6;font-size:13px;color:#555}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:1em}
.stats>div{background:#fff;border:1px solid #dde4f6;border-radius:10px;padding:10px}
.bars .bar{display:flex;align-items:center;gap:6px;margin:2px 0}
.bars .bl{flex:0 0 10em;overflow-wrap:anywhere}.bars .bt{display:block;flex:1;min-width:30px;height:14px;background:#e1e7ed;border-radius:4px;overflow:hidden}.bars .bf{display:block;height:100%;background:#101f5b;border-radius:4px}.bars .bv{flex:0 0 3ch;text-align:left;font-variant-numeric:tabular-nums}

small.forum-claim,.plan-date-detail,.plan-date-detail small{display:block}
.plan-date-detail{min-width:0;overflow-wrap:anywhere}
@media (max-width:700px){
body{margin:.5em auto;padding:0 .75em;font-size:16px;line-height:1.45}
h1{font-size:22px;line-height:1.3}h2{font-size:19px}
body>p{font-size:14px}
#filters,#pfilters{flex-direction:column;align-items:stretch;gap:10px}
#filters input,#filters select,#filters button,#pfilters input,#pfilters select,#pfilters button{
font-size:16px;min-height:44px;width:100%;box-sizing:border-box}
#filters label,#pfilters label{display:flex;align-items:center;gap:10px;min-height:44px;font-size:16px}
#filters input[type=checkbox],#pfilters input[type=checkbox]{width:24px;min-height:24px;height:24px}
#more{width:100%;min-height:44px;font-size:16px}
.legend .chip{padding:8px 12px;font-size:14px;white-space:normal;text-align:start}
#plans,#plans tbody,#plans tr,#plans td,#permits-table,#permits-table tbody,#permits-table tr,#permits-table td{display:block;width:auto}
#plans thead tr{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
#plans thead th{display:block;background:#fff;border:1px solid #387e6a;border-radius:16px;padding:0;position:static;color:#101f5b}
#plans thead th button{color:#101f5b}
#plans thead th:nth-child(8){display:none}

#plans thead th button{min-height:44px;padding:0 14px;font-size:14px}
#permits-table thead{display:none}
#plans tr,#permits-table tr{border:1px solid #dde4f6;border-radius:10px;margin:0 0 10px;padding:6px 10px;background:#fff}
#plans td,#permits-table td{border:0;padding:3px 0;font-size:15px;display:flex;justify-content:space-between;align-items:baseline;gap:12px}
#plans td::before,#permits-table td::before{content:attr(data-label);color:#666;font-size:13px;flex:0 0 auto;max-width:42%;overflow-wrap:normal;word-break:normal}
#plans td .chip,#permits-table td .chip{white-space:normal;text-align:end;min-width:0}
#plans td.derived{flex-wrap:wrap}
#plans td .plan-date-detail{text-align:end}
#plans td .forum-claim{flex:0 0 100%;text-align:start}
#plans td:nth-child(1){font-weight:600;font-size:17px}
#plans td:nth-child(2){font-size:16px;padding-bottom:6px}
#plans td:nth-child(3){padding-bottom:6px}
#permits-table td:nth-child(1){font-weight:600}
tr.filtered-out{display:none!important}
.stats{grid-template-columns:1fr}.bars .bl{width:8em}
footer{font-size:14px;line-height:1.8}footer a{display:inline-block;min-height:32px}
}
"""


def _sources_rows(
    lang: str = "he", pre: str = ""
) -> list[tuple[str, str, str, str, str]]:
    """The About page's sources table in lang; pre prefixes the relative
    data.json link from a per-language page."""
    from .i18n import t as _tt

    return [
        (
            _tt(lang, "sources.r1.name"),
            _tt(lang, "sources.r1.src"),
            _tt(lang, "sources.r1.what"),
            _tt(lang, "sources.r1.cad"),
            f'<a href="{pre}data.json">data.json</a>',
        ),
        (
            _tt(lang, "sources.r2.name"),
            _tt(lang, "sources.r2.src"),
            _tt(lang, "sources.r2.what"),
            _tt(lang, "sources.r2.cad"),
            '<a href="https://land.gov.il">land.gov.il</a>',
        ),
        (
            _tt(lang, "sources.r3.name"),
            _tt(lang, "sources.r3.src"),
            _tt(lang, "sources.r3.what"),
            _tt(lang, "sources.r3.cad"),
            f'<a href="https://ykpubdata.jerusalem.muni.il/">{_e(_tt(lang, "sources.viewer_name"))}</a>',
        ),
        (
            _tt(lang, "sources.r4.name"),
            _tt(lang, "sources.r4.src"),
            _tt(lang, "sources.r4.what"),
            _tt(lang, "sources.r4.cad"),
            f'<a href="https://mavat.iplan.gov.il/">{_e(_tt(lang, "sources.mavat_name"))}</a>',
        ),
        (
            _tt(lang, "sources.r5.name"),
            _tt(lang, "sources.r5.src"),
            _tt(lang, "sources.r5.what"),
            _tt(lang, "sources.r5.cad"),
            f'<a href="https://github.com/reihlinstinct/ginot-hair-plans/tree/main/data">{_e(_tt(lang, "sources.data_dir"))}</a>',
        ),
    ]


_ANALYTICS_SNIPPET = (
    "\n<!-- Cloudflare Web Analytics: anonymous, cookieless visit counter (issue #821) -->"
    "\n<script type='module' src='https://static.cloudflareinsights.com/beacon.min.js'"
    ' data-cf-beacon=\'{"token": "ddb51e25c65545bea5cda52329983b4c"}\'></script>'
)


_SOURCES_REDIRECT = """<!DOCTYPE html>
<html dir="rtl" lang="he"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="0; url=about.html">
<title>מקורות נתונים</title>
<link rel="icon" type="image/x-icon" sizes="16x16 32x32 48x48" href="favicon.ico?v=20261022">
<link rel="icon" type="image/svg+xml" sizes="any" href="favicon.svg?v=20261022">
<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png?v=20261022">
<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png?v=20261022">
<!-- Cloudflare Web Analytics: anonymous, cookieless visit counter (issue #821) -->
<script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{"token": "ddb51e25c65545bea5cda52329983b4c"}'></script></head>
<body><p>העמוד עבר: <a href="about.html">אודות ומקורות נתונים</a></p></body></html>
"""


_DATASETS_JS = """
fetch('index.json').then(function(r){if(!r.ok)throw new Error('http');return r.json();}).then(function(ix){
  var ul=document.getElementById('datasets-list');if(!ul)return;
  ul.innerHTML=(ix.datasets||[]).map(function(d){
    return '<li><a href="'+String(d.url).replace(/&/g,'&amp;').replace(/</g,'&lt;')+'">'+String(d.name).replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</a>'+
      (d.records!=null?' - '+d.records+' \u05e8\u05e9\u05d5\u05de\u05d5\u05ea':'')+'</li>';
  }).join('')||'<li>\u05d0\u05d9\u05df</li>';
}).catch(function(){
  var ul=document.getElementById('datasets-list');
  if(ul)ul.innerHTML='<li>\u05e8\u05e9\u05d9\u05de\u05ea \u05de\u05e2\u05e8\u05db\u05d9 \u05d4\u05e0\u05ea\u05d5\u05e0\u05d9\u05dd \u05dc\u05d0 \u05d6\u05de\u05d9\u05e0\u05d4 \u05db\u05e8\u05d2\u05e2</li>';
});
"""


def _datasets_js(lang: str = "he", pre: str = "") -> str:
    """The datasets-list script in lang; pre prefixes the index.json fetch
    from a per-language page."""
    import json as _json

    from .i18n import t as _tt

    def J(key: str) -> str:
        return _json.dumps(_tt(lang, key), ensure_ascii=False)

    return (
        _DATASETS_JS.replace("fetch('index.json')", f"fetch('{pre}index.json')")
        .replace("'רשומות'", J("ds.records"))
        .replace("'<li>אין</li>'", "'<li>'+" + J("ds.none") + "+'</li>'")
        .replace(
            "'<li>רשימת מערכי הנתונים לא זמינה כרגע</li>'",
            "'<li>'+" + J("ds.unavailable") + "+'</li>'",
        )
    )


def _e(s):
    return html.escape(str(s or ""))


def _iso(d) -> str:
    d = (d or "").strip()[:10]
    if len(d) < 10 or d[4] != "-" or d[7] != "-":
        return ""
    try:
        m, day = int(d[5:7]), int(d[8:10])
    except ValueError:
        return ""
    # scraper-sourced field: reject impossible months/days so a malformed
    # publication_start degrades to "date unknown" instead of a bogus date
    return d if 1 <= m <= 12 and 1 <= day <= 31 else ""


def _fmt(d) -> str:
    iso = _iso(d)
    return f"{iso[8:10]}.{iso[5:7]}.{iso[2:4]}" if iso else ""


def _date_cell(d, pre_attrs: str = "", marker: str = "") -> str:
    """Date span; pre_attrs (extra span attributes) and marker (inline text
    before the date) are inserted structurally so callers never patch this
    markup with string replaces (#1097)."""
    iso = _iso(d)
    if not iso:
        return ""
    lead = f" {pre_attrs}" if pre_attrs else ""
    return f"<span{lead} dir='ltr' data-iso='{iso}'>{marker}{_e(_fmt(d))}</span>"


COLLAPSE_TOP = 20


_SOURCES_ROWS = _sources_rows()
