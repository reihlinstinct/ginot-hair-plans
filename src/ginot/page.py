"""Render the static public page (Hebrew RTL) + Atom feed from the plan table.

Default row order: derived objection deadline, farthest first (plans
without a deadline below those with one). Clicking a column header sorts
by that column's true values (dates sort as dates, not text). Approved (non-active) plans are hidden by
default (one click to bring back, count stated on the page), except that a
non-empty free-text search also matches them. Plan rows carry their
neighborhood names (data/neighborhoods.json) in data-search, so the search
resolves neighborhood names and spelling variants to plans on their
streets; the search box offers a native datalist of neighborhoods, streets
and plan numbers. The table
collapses to the top 20 rows of the visible set with a show-more control;
client-side filters (status, inside/partial, date range, free text,
objection-open, show-approved) always operate over all rows.
Dates display as DD.MM.YYYY; ISO values stay in data-* attributes so all
sorting/filtering uses true dates. Statistics render in a collapsed block below the table; the footer (About) is last.
"""

import datetime
import json
import os
from urllib.parse import urlparse

from . import __version__, neighborhoods
from . import i18n as _i18n
from .dates import today_il
from .forum_claims import merge_forum_deadline_claims
from .page_permit_policy import (  # noqa: F401 - keep the page module API
    _PERMIT_GROUP_CLASS,
    _PERMIT_PUB_EVIDENCE_STATUSES,
    _PERMIT_SCOPE_IN,
    _PERMIT_SCOPE_OUT,
    _PERMIT_TERMINAL_STATUSES,
    COMMUNITY_SOURCE_CASES,
    COMMUNITY_SOURCE_RECORDS,
    COMMUNITY_SOURCE_URL,
    PERMIT_AI_REVIEWS,
    PERMIT_ID_RE,
    PERMIT_STATUS_GROUPS,
    _community_source_link,
    _is_default_permit_candidate,
    _permit_review_cell,
    _permit_scope,
    _permit_status_class,
    _permit_status_group,
    _permit_tik_link,
    publication_evidence_tiks,
    write_permit_ids,
)
from .page_permits import _permits_section
from .page_resources import (  # noqa: F401 - keep the page module API
    _ANALYTICS_SNIPPET,
    _CSS,
    _DATASETS_JS,
    _SOURCES_REDIRECT,
    _SOURCES_ROWS,
    COLLAPSE_TOP,
    _date_cell,
    _e,
    _fmt,
    _iso,
)
from .page_secondary import (  # noqa: F401 - keep the page module API
    render_about,
    render_accessibility,
    render_feed,
    render_review,
    review_social_meta,
)
from .public_api import project as public_project

# Section: Main table controls and search

URGENT_DAYS = 30  # objection-window days for the urgent row (issue #153)
ACTIVE_STATUSES = ("הפקדה", "תנאים", "הכרעה", "בדיקה", "בהליך")
DEPOSIT_MARK = "הפקדה"
# Shared search folding for the plans (#fq) and permits (#pfq) tables, applied
# identically to the query and to each row's data-search text (#413, #468).
# Lowercases; drops niqqud/cantillation (U+0591-U+05C7, which includes maqaf),
# geresh/gershayim, ASCII and typographic quotes/primes, hyphens and dashes,
# and invisible bidi/zero-width marks; then collapses whitespace (NBSP included)
# to one space. No aliases: only spelling variants of the same text match.
_NORM_SEARCH_JS = r"""function normSearch(s){
  return (s||'').toLowerCase()
    .replace(/[\u0591-\u05C7\u05F3\u05F4\u00B4\u02B9\u02BC\u2010-\u2015\u2018-\u201F\u2032\u2033\u2212'"`-]/g,'')
    .replace(/[\u200B-\u200F\u202A-\u202E\u2066-\u2069]/g,'')
    .replace(/\s+/g,' ').trim();
}
function searchMatches(text, query){
  var raw=(query||'').trim();
  if(!normSearch(raw)&&raw.indexOf('|')===-1)return true;
  var terms=raw.split('|').map(normSearch).filter(function(t){return t.length>0;});
  return terms.some(function(term){return text.indexOf(term)!==-1;});
}

"""

_JS = """
(function(){
var rows=Array.prototype.slice.call(document.querySelectorAll('#plans tbody tr'));
var fq=document.getElementById('fq'),fstatus=document.getElementById('fstatus'),
fflag=document.getElementById('fflag'),fobj=document.getElementById('fobj'),
ffrom=document.getElementById('ffrom'),fto=document.getElementById('fto'),
fappr=document.getElementById('fappr'),fcount=document.getElementById('fcount'),
more=document.getElementById('more');
var expanded=false;
{_NORM_SEARCH_JS}function match(r){
  if(!fappr.checked&&r.getAttribute('data-active')!=='1'&&!normSearch(fq.value))return false;
  if(!searchMatches(r.__ns||(r.__ns=normSearch(r.getAttribute('data-search'))),fq.value))return false;
  if(fstatus.value&&r.getAttribute('data-status')!==fstatus.value)return false;
  if(fflag.value&&r.getAttribute('data-flag')!==fflag.value)return false;
  if(fobj.checked&&r.getAttribute('data-open')!=='1')return false;
  var a=r.getAttribute('data-recv'),b=r.getAttribute('data-dep');
  if(ffrom.value&&!((a&&a>=ffrom.value)||(b&&b>=ffrom.value)))return false;
  if(fto.value&&!((a&&a<=fto.value)||(b&&b<=fto.value)))return false;
  return true;
}
function apply(){
  document.querySelectorAll('.plan-legend .chip').forEach(function(c){
    var on=c.getAttribute('data-status')===fstatus.value;
    c.classList.toggle('sel',on);c.setAttribute('aria-pressed',on?'true':'false');
  });
  var n=0;
  rows.forEach(function(r){
    var vis=match(r);
    if(vis){n++;if(!expanded&&n>20)vis=false;}
    r.dataset.mapMatch=vis?'1':'0';
    r.classList.toggle('filtered-out',!vis);
  });
  more.style.display=n>20?'':'none';
  more.textContent=expanded?'הצג 20 הראשונות':'הצג את כל '+n+' התכניות';
  fcount.textContent='מציג '+Math.min(n,expanded?n:20)+' מתוך '+n;
  document.dispatchEvent(new Event('plans-filtered'));
}
[fq,fstatus,fflag,fobj,ffrom,fto,fappr].forEach(function(el){
  var h=function(){expanded=false;apply();};
  el.addEventListener('input',h);el.addEventListener('change',h);
});
document.getElementById('freset').addEventListener('click',function(){
  fq.value='';fstatus.value='';fflag.value='';fobj.checked=false;fappr.checked=false;
  ffrom.value='';fto.value='';expanded=false;apply();
});
more.addEventListener('click',function(){expanded=!expanded;apply();});
var sortKey='obj',sortDir=-1;
function val(r,k){
  if(k==='area')return parseFloat(r.getAttribute('data-area'))||0;
  if(k==='num')return r.getAttribute('data-num');
  return r.getAttribute('data-'+k)||'';
}
function resort(){
  var tb=document.querySelector('#plans tbody');
  rows.sort(function(a,b){
    var x=val(a,sortKey),y=val(b,sortKey);
    if(!x&&!y)return 0;if(!x)return 1;if(!y)return -1;
    return (x<y?-1:x>y?1:0)*sortDir;
  });
  rows.forEach(function(r){tb.appendChild(r);});
  document.querySelectorAll('th button').forEach(function(b){
    b.classList.toggle('sorted-asc',b.getAttribute('data-sort')===sortKey&&sortDir===1);
    b.classList.toggle('sorted-desc',b.getAttribute('data-sort')===sortKey&&sortDir===-1);
  });
  apply();
}
document.querySelectorAll('th button').forEach(function(b){
  b.addEventListener('click',function(){
    var k=b.getAttribute('data-sort');
    if(sortKey===k){sortDir=-sortDir;}else{sortKey=k;sortDir=1;}
    expanded=false;resort();
  });
});
document.querySelectorAll('.plan-legend .chip').forEach(function(c){
  c.addEventListener('click',function(){
    var st=c.getAttribute('data-status');
    fstatus.value=(fstatus.value===st)?'':st;
    document.querySelectorAll('.plan-legend .chip').forEach(function(x){
      var on=x.getAttribute('data-status')===fstatus.value;
      x.classList.toggle('sel',on);x.setAttribute('aria-pressed',on?'true':'false');
    });
    expanded=false;apply();
  });
});
var planLink=window.GinotFilterLinks.register('plan',
  {fq:1,fstatus:1,fflag:1,fobj:1,ffrom:1,fto:1,fappr:1}, {
  keys:['expanded','sort','dir'],
  restore:function(p,n){
    if(p.get(n+'.expanded')==='1')expanded=true;
    var k=p.get(n+'.sort'),d=p.get(n+'.dir');
    if(['num','name','status','recv','dep','obj','area'].indexOf(k)!==-1)sortKey=k;
    if(d==='1'||d==='-1')sortDir=Number(d);
  },
  write:function(p,n){
    if(expanded)p.set(n+'.expanded','1');
    if(sortKey!=='obj')p.set(n+'.sort',sortKey);
    if(sortDir!==-1)p.set(n+'.dir',String(sortDir));
  }
});
planLink.restore();resort();
var URGENT_DAYS=30;
function _todayIL(){
  var q=new URLSearchParams(location.search).get('today');
  if(q&&/^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]$/.test(q))return q;
  try{return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Jerusalem'}).format(new Date());}
  catch(e){return new Date().toISOString().slice(0,10);}
}
function _esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function _renderUrgent(){
  var ul=document.getElementById('urgent-list');if(!ul)return;
  var t=_todayIL(),tms=Date.parse(t+'T00:00:00Z'),items=[];
  rows.forEach(function(r){
    var d=r.getAttribute('data-obj');if(!d)return;
    var verf=r.getAttribute('data-verf')==='1';
    var dd=Math.round((Date.parse(d+'T00:00:00Z')-tms)/86400000);
    if(dd<0||dd>URGENT_DAYS)return;
    var a=r.querySelector('td a');
    items.push({dd:dd,href:a?a.getAttribute('href'):'',num:r.getAttribute('data-num')||'',
      name:(r.cells[1]?r.cells[1].textContent:''),d:d.split('-').reverse().join('.'),verf:verf});
  });
  document.querySelectorAll('#permits-table tbody tr').forEach(function(r){
    var group=r.getAttribute('data-group');
    if((group!=='obj'&&group!=='pubcheck')||r.getAttribute('data-scope')==='out')return;
    var a=r.querySelector('td a'),num=a?a.textContent.trim():'';
    function validDeadline(value){
      if(!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value||''))return false;
      var ms=Date.parse(value+'T00:00:00Z');
      return isFinite(ms)&&new Date(ms).toISOString().slice(0,10)===value;
    }
    var candidate=(window.__permitOfficialDeadlines||{})[num];
    var official=validDeadline(candidate)?candidate:'';
    if(group==='pubcheck'&&!official)return;
    var planned=r.getAttribute('data-pubend');
    var start=r.getAttribute('data-pub');
    // A conflicting source estimate cannot create an urgent deadline.
    if(!official&&validDeadline(start)&&validDeadline(planned)&&planned<start)return;
    var d=official||(validDeadline(planned)?planned:'');if(!d)return;
    var parsed=Date.parse(d+'T00:00:00Z');
    if(!isFinite(parsed)||new Date(parsed).toISOString().slice(0,10)!==d)return;
    var dd=Math.round((parsed-tms)/86400000);if(dd<0||dd>URGENT_DAYS)return;
    items.push({dd:dd,href:a?a.getAttribute('href'):'',num:num,
      name:'בקשת היתר: '+(r.cells[1]?r.cells[1].textContent:''),
      d:d.split('-').reverse().join('.'),permit:true,official:!!official,verify:group==='pubcheck'});
  });
  items.sort(function(a,b){return a.dd-b.dd;});
  ul.innerHTML=items.length?items.map(function(it){
    return '<li><a href="'+_esc(it.href)+'">'+_esc(it.num)+'</a> '+_esc(it.name)+
           ' - '+(it.permit?(it.verify?'פרסום עירוני - דורש בדיקה; אפשרות הגשה לא אומתה. מועד בפרסום: ':it.official?'מועד התנגדות (פרסום עירוני): ':'סיום פרסום מתוכנן (לא מאומת): '):(it.verf?'אחרון להתנגדות (מאומת): ':'אחרון להתנגדות (משוער): '))+it.d+'</li>';}).join(''):'<li>\u05d0\u05d9\u05df</li>';
}
window.__renderUrgent=_renderUrgent;
_renderUrgent();
fetch('publications_active.json').then(function(r){if(!r.ok)throw new Error('unavailable');return r.json();}).then(function(list){
  var deadlines={};
  list.forEach(function(r){
    if(r.in_polygon===true&&r.objection_deadline)deadlines[r.tik_num]=r.objection_deadline;
  });
  window.__permitOfficialDeadlines=deadlines;_renderUrgent();
}).catch(function(){/* Planned dates remain clearly labelled, never upgraded. */});
fetch('rows.html').then(function(r){if(!r.ok)throw new Error('http');return r.text();}).then(function(h){
  var tb=document.querySelector('#plans tbody');if(!tb)return;
  tb.innerHTML=h;
  rows=Array.prototype.slice.call(tb.querySelectorAll('tr'));
  resort();_renderUrgent();
  window.__rowsLoaded=true;
}).catch(function(){window.__rowsFailed=true;});
})();
""".replace("{_NORM_SEARCH_JS}", _NORM_SEARCH_JS)


def _js(lang: str = "he", pre: str = "") -> str:
    """The index filter/sort script in lang; pre prefixes the shared fetch
    (publications_active.json) from a per-language page. rows.html is
    per-language and sits next to the page, so it stays unprefixed."""
    from .i18n import t as _tt

    def J(key: str) -> str:
        return json.dumps(_tt(lang, key), ensure_ascii=False)

    out = _JS.replace(
        "(function(){\nvar rows=",
        "(function(){\nvar TF=function(s,o){return String(s).replace("
        "/\\{(\\w+)\\}/g,function(m,k){return o&&k in o?o[k]:m;});};\nvar rows=",
        1,
    )
    out = out.replace(
        "more.textContent=expanded?'הצג 20 הראשונות':'הצג את כל '+n+' התכניות';",
        "more.textContent=expanded?TF("
        + J("index.show_first")
        + ",{top:20}):TF("
        + J("index.show_all")
        + ",{n:n});",
    )
    out = out.replace(
        "fcount.textContent='מציג '+Math.min(n,expanded?n:20)+' מתוך '+n;",
        "fcount.textContent=TF("
        + J("index.count_showing")
        + ",{shown:Math.min(n,expanded?n:20),total:n});",
    )
    out = out.replace(
        "name:'בקשת היתר: '+", "name:" + J("indexjs.permit_prefix") + "+' '+"
    )
    out = out.replace(
        "'פרסום עירוני - דורש בדיקה; אפשרות הגשה לא אומתה. מועד בפרסום: '",
        J("indexjs.permit_pubcheck") + "+' '",
    )
    out = out.replace(
        "'מועד התנגדות (פרסום עירוני): '", J("indexjs.permit_official") + "+' '"
    )
    out = out.replace(
        "'סיום פרסום מתוכנן (לא מאומת): '", J("indexjs.permit_planned") + "+' '"
    )
    out = out.replace(
        "'אחרון להתנגדות (מאומת): '", J("index.urgent_deadline_verified") + "+' '"
    )
    out = out.replace("'אחרון להתנגדות (משוער): '", J("index.urgent_deadline") + "+' '")
    out = out.replace("'<li>אין</li>'", "'<li>'+" + J("index.none") + "+'</li>'")
    out = out.replace(
        "fetch('publications_active.json')", f"fetch('{pre}publications_active.json')"
    )
    return out


# Section: Plan formatting and statistics


def _deposit_date(r) -> str:
    return r.get("pl_last_deposit_date") or r.get("depositing_date") or ""


def _deposit_cell(r, t) -> str:
    """Label each source field without changing the existing deposit sort key."""
    primary = "index.dep_last" if r.get("pl_last_deposit_date") else "index.dep_hearing"
    parts = []
    for key, raw_date in (
        (primary, _deposit_date(r)),
        ("index.dep_newspaper", r.get("pl_date_advertise")),
    ):
        if date := _date_cell(raw_date):
            parts.append(f"<small>{_e(t(key))}: {date}</small>")
    return f"<span class='plan-date-detail'>{''.join(parts)}</span>" if parts else ""


def _objection_deadline_iso(r) -> str:
    """The deadline the site shows and sorts by: the VERIFIED deadline from
    the plan's signed deposit notice when present
    (data/deadline_overrides.json), otherwise the derived 2-month estimate."""
    return _iso(r.get("objection_deadline_verified")) or _iso(
        r.get("objection_deadline_derived_2m_from_publication")
    )


def _objection_deadline_fmt(r) -> str:
    iso = _objection_deadline_iso(r)
    return f"{iso[8:10]}.{iso[5:7]}.{iso[2:4]}" if iso else ""


def _forum_claim_note(r, claim_text: str = "") -> str:
    """Attributed forum-summary deadline shown under the computed one while the
    two differ. Display only: it never feeds sorting, urgency or the API
    deadline (data/forum_deadline_claims.json)."""
    claim = _iso(r.get("forum_deadline_claim"))
    if not claim or not claim_text:
        return ""
    src = r.get("forum_deadline_claim_source") or ""
    parsed = urlparse(src)
    forum_host = parsed.scheme == "https" and parsed.hostname in (
        "www.ginothair.org.il",
        "ginothair.org.il",
    )
    in_repo_redacted = not parsed.scheme and src.startswith("reviews/")
    if forum_host or in_repo_redacted:
        claim_text = (
            f"<a href='{_e(src)}' target='_blank' rel='noopener noreferrer'>"
            f"{claim_text}</a>"
        )
    return f"<small class='forum-claim'>{claim_text}</small>"


def _objection_cell(
    r, verified_tooltip: str = "", claim_text: str = "", estimate_label: str = ""
) -> str:
    """Deadline cell; a verified deadline carries a visible checkmark marker
    and a localized tooltip (#1084: the column header refers to the marker,
    so it must actually be drawn). _date_cell takes the extra attributes and
    marker directly (#1097): no string surgery on its markup."""
    if r.get("objection_deadline_verified"):
        return _date_cell(
            _objection_deadline_iso(r),
            pre_attrs=f"title='{verified_tooltip}' aria-label='{verified_tooltip}'",
            marker="✓ ",
        ) + _forum_claim_note(r, claim_text)
    date = _date_cell(_objection_deadline_iso(r))
    if date and estimate_label:
        date = f"<span class='plan-date-detail'>{date}<small>{_e(estimate_label)}</small></span>"
    return date + _forum_claim_note(r, claim_text)


def _is_open_objection(r, today: str) -> bool:
    st = r.get("station_desc") or ""
    deadline = _objection_deadline_iso(r)
    return bool(DEPOSIT_MARK in st and deadline and deadline >= today)


def _is_active(r) -> bool:
    st = r.get("station_desc") or ""
    return any(k in st for k in ACTIVE_STATUSES)


def _inside_rank(r) -> int:
    return 0 if r.get("inside_flag") == "inside" else 1


def sort_rows(rows: list[dict], today: str | None = None) -> list[dict]:
    """Default table order: derived objection deadline, farthest first; rows
    without a deadline sort below those with one (then newest entry first).
    Annotates each row with _rank (1-based) and _open_obj (window open today)."""
    today = today or today_il().isoformat()
    for r in rows:
        r["_open_obj"] = _is_open_objection(r, today)
    with_dl = sorted(
        (r for r in rows if _objection_deadline_iso(r)),
        key=lambda r: _objection_deadline_iso(r),
        reverse=True,
    )
    without_dl = sorted(
        (r for r in rows if not _objection_deadline_iso(r)),
        key=lambda r: _iso(r.get("receiving_date")),
        reverse=True,
    )
    ordered = with_dl + without_dl
    for i, r in enumerate(ordered):
        r["_rank"] = i + 1
    return ordered


def _bars(counts: dict, label_map: dict | None = None, lang: str = "he") -> str:
    """Pure-CSS horizontal bars, no external services."""
    from .i18n import t as _tt

    if not counts:
        return f"<p>{_e(_tt(lang, 'stats.no_data'))}</p>"
    top = max(counts.values())
    out = []
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1]):
        label = (label_map or {}).get(k, k) or _tt(lang, "stats.no_label")
        pct = max(2, round(100 * v / top))
        out.append(
            f"<div class='bar'><span class='bl'>{_e(label)}</span>"
            f"<span class='bt'><span class='bf' style='width:{pct}%'></span></span>"
            f"<span class='bv'>{v}</span></div>"
        )
    return "<div class='bars'>" + "".join(out) + "</div>"


def _month_key(iso: str) -> str:
    return iso[:7] if iso and len(iso) >= 7 else ""


def stats_section(rows: list[dict], lang: str = "he") -> str:
    from collections import Counter

    from .i18n import t as _tt

    no_label = _tt(lang, "stats.no_label")
    by_status = Counter(r.get("station_desc") or no_label for r in rows)
    by_flag = Counter(r.get("inside_flag") or no_label for r in rows)
    deposits = Counter(
        filter(
            None,
            (
                _month_key(
                    r.get("pl_last_deposit_date") or r.get("depositing_date") or ""
                )
                for r in rows
            ),
        )
    )
    deposits_by_month = dict(sorted(deposits.items())[-24:])
    approvals = Counter(
        filter(None, ((r.get("pl_date_8_approval") or "")[:4] for r in rows))
    )
    approvals_by_year = dict(sorted(approvals.items()))
    flag_labels = {
        "inside": _tt(lang, "index.flag_inside"),
        "partial": _tt(lang, "index.flag_partial"),
    }
    return f"""<details id="stats"><summary>{_e(_tt(lang, "stats.title"))}</summary>
<div class="stats">
<div><h3>{_e(_tt(lang, "stats.by_status"))}</h3>{_bars(dict(by_status), {k: _i18n.plan_status_label(lang, k) for k in by_status}, lang=lang)}</div>
<div><h3>{_e(_tt(lang, "stats.by_flag"))}</h3>{_bars(dict(by_flag), flag_labels, lang=lang)}</div>
<div><h3>{_e(_tt(lang, "stats.deposits"))}</h3>{_bars(deposits_by_month, lang=lang)}</div>
<div><h3>{_e(_tt(lang, "stats.approvals"))}</h3>{_bars(approvals_by_year, lang=lang)}</div>
</div></details>"""


# Section: Permit browser controller

_PERMITS_JS = """
(function(){
var rows=Array.prototype.slice.call(document.querySelectorAll('#permits-table tbody tr'));
if(!rows.length){window.__permitsLoaded=true;return;}
var pfq=document.getElementById('pfq'),pfstatus=document.getElementById('pfstatus'),
pfsug=document.getElementById('pfsug'),pffrom=document.getElementById('pffrom'),
pfto=document.getElementById('pfto'),pfclosed=document.getElementById('pfclosed'),
pfopenonly=document.getElementById('pfopenonly'),pfscope=document.getElementById('pfscope'),
pfschuna=document.getElementById('pfschuna'),
pfshowschuna=document.getElementById('pfshowschuna'),
pfgroups=document.getElementById('pfgroups'),
pfcount=document.getElementById('pfcount'),pmore=document.getElementById('pmore'),
pfunknown=document.getElementById('pfunknown'),pfflag=document.getElementById('pfflag');
var expanded=false;
function cancelPendingUrlState(){
  if(pendingUrlState){pendingUrlState=false;setFilterLinksPending(false);}
}
function isoDate(d){
  return d.getFullYear()+'-'+('0'+(d.getMonth()+1)).slice(-2)+'-'+('0'+d.getDate()).slice(-2);
}
// Objection-window checks run against "today" in Asia/Jerusalem (the permit
// deadline is local), recomputed at every page load (issue #153 pattern).
function todayJL(){
  try{return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Jerusalem'}).format(new Date());}
  catch(e){return isoDate(new Date());}
}
var TODAY=todayJL();
function validIso(v){
  if(!/^\\d{4}-\\d{2}-\\d{2}$/.test(v))return false;
  var p=new Date(v+'T00:00:00');
  return !isNaN(p)&&isoDate(p)===v;
}
// Category per design: dated / pub-nodate (published, date unknown) /
// no-evidence. Rows from an older fragment lack data-pubcat - classify in JS.
var PUB_EVIDENCE={'\u05ea\u05d5\u05dd \u05ea\u05e7\u05d5\u05e4\u05ea \u05e4\u05e8\u05e1\u05d5\u05dd':1,'\u05e4\u05d5\u05e8\u05e1\u05de\u05d4 \u05d1\u05e7\u05e9\u05d4 \u05dc\u05d4\u05e7\u05dc\u05d4':1};
function pubcat(r,pub){
  var c=r.getAttribute('data-pubcat');
  if(c)return c;
  if(pub)return 'dated';
  if(PUB_EVIDENCE[r.getAttribute('data-status')]||r.getAttribute('data-pubend'))return 'pub-nodate';
  return 'no-evidence';
}
// Default order (#451): dated rows newest-first, then date-unknown rows in
// their own honest placement (pub-nodate before no-evidence), feed order
// kept stable inside each group.
function pubRank(r){
  var pub=r.getAttribute('data-pub')||'';
  var c=pubcat(r,pub);
  return c==='dated'?0:(c==='pub-nodate'?1:2);
}
function sortRows(){
  rows.forEach(function(r,i){r.__seq=i;});
  rows.sort(function(a,b){
    var ra=pubRank(a),rb=pubRank(b);
    if(ra!==rb)return ra-rb;
    if(ra===0){
      var pa=a.getAttribute('data-pub')||'',pb=b.getAttribute('data-pub')||'';
      if(pa!==pb)return pa<pb?1:-1; // ISO strings: newest first
    }
    var ta=a.getAttribute('data-tik')||'',tb=b.getAttribute('data-tik')||'';
    if(ta!==tb)return ta<tb?-1:1;
    return a.__seq-b.__seq;
  });
  var tb=document.querySelector('#permits-table tbody');
  if(tb)rows.forEach(function(r){tb.appendChild(r);});
}
// #521: group chips are the primary filter. Chips with data-default='1' start
// selected (the objection-relevant groups); the rest sit behind the
// "סטטוסים נוספים" disclosure and toggle the same way.
function selectedGroups(){
  var s={};
  pfgroups.querySelectorAll('.chip.sel').forEach(function(c){s[c.getAttribute('data-group')]=1;});
  return s;
}
{_NORM_SEARCH_JS}function match(r){
  var sel=selectedGroups();
  var g=r.getAttribute('data-group')||'unmapped';
  if(!sel[g])return false;
  // Scope flag (#521): out-of-area rows are hidden until "הצג גם מחוץ ל-7
  // השכונות" is checked; unknown-scope stays visible (fail visible).
  if(pfscope&&!pfscope.checked&&r.getAttribute('data-scope')==='out')return false;
  // "רק מועד התנגדות שלא עבר" applies to the open-objection group only:
  // a row whose (planned) window already closed is hidden while checked;
  // no end date = stays visible (deadline unknown, not elapsed).
  if(g==='obj'&&pfopenonly&&pfopenonly.checked){
    // #519: the official printed-notice deadline (PD900), when the overlay
    // supplied one, binds over the feed's planned end.
    var officialEnd=r.getAttribute('data-pubend-official')||'';
    var pe=r.getAttribute('data-pubend-official')||r.getAttribute('data-pubend');
    var sourceStart=r.getAttribute('data-pub')||'';
    // Invalid source chronology means unknown, not an elapsed deadline.
    if(!validIso(officialEnd)&&validIso(sourceStart)&&validIso(pe)&&pe<sourceStart)pe='';
    var evidence=r.getAttribute('data-publication-evidence')||'';
    // Keep raw planned end, but a later official publication makes that old
    // window stale. The new deadline remains unknown, not auto-extended.
    var superseded=validIso(evidence)&&validIso(pe)&&evidence>pe;
    if(pe&&pe<TODAY&&!superseded)return false;
  }
  if(!pfclosed.checked&&!pfstatus.value&&r.getAttribute('data-active')!=='1')return false;
  if(!searchMatches(r.__ns||(r.__ns=normSearch(r.getAttribute('data-search'))),pfq.value))return false;
  if(pfstatus.value&&r.getAttribute('data-status')!==pfstatus.value)return false;
  if(pfsug.value&&r.getAttribute('data-sug')!==pfsug.value)return false;
  if(pfschuna&&pfschuna.value&&(r.getAttribute('data-schuna')||'')!==pfschuna.value)return false;
  var pub=r.getAttribute('data-pub');
  if(pub&&!validIso(pub))pub='';
  // Date filters apply to dated rows only (design option A): undated rows
  // are never hidden by the recency filter, they stay visible and marked.
  if(pub){
    var effFrom=pffrom.value;
    if(effFrom&&!validIso(effFrom))effFrom='';
    if(effFrom&&pub<effFrom)return false;
    if(pfto.value&&pub>pfto.value)return false;
  }
  return true;
}
function apply(){
  // #409: disclose that the filter excludes permits with no neighborhood on file.
  var pfschunanote=document.getElementById('pfschuna-note');
  if(pfschunanote)pfschunanote.hidden=!(pfschuna&&pfschuna.value);
  if(!fullLoaded&&defaultFailed){showLoadState();return;}
  if(!fullLoaded&&!isDefaultView()){loadFullPermits();showLoadState();return;}
  showLoadState();
  var n=0;
  rows.forEach(function(r){
    var vis=match(r);
    if(vis){n++;if(!expanded&&n>20)vis=false;}
    r.classList.toggle('filtered-out',!vis);
  });
  pmore.style.display=n>20?'':'none';
  pmore.textContent=expanded?'הצג 20 הראשונות':'הצג את כל '+n+' הבקשות';
  pfcount.textContent='מציג '+Math.min(n,expanded?n:20)+' מתוך '+n;
  // Split date-unknown counters (design): category 3 vs category 4, live.
  var c3=0,c4=0;
  rows.forEach(function(r){
    if(r.classList.contains('filtered-out'))return;
    var cat=pubcat(r,r.getAttribute('data-pub'));
    if(cat==='pub-nodate')c3++;else if(cat==='no-evidence')c4++;
  });
  pfunknown.textContent=(c3||c4)?'תאריך פרסום חסר: '+c3+' (פורסם, תאריך לא ידוע) · '+c4+' (אין ראיית פרסום)':'';
  pfflag.style.display=(pffrom.value&&!validIso(pffrom.value))?'':'none';
  document.dispatchEvent(new Event('permits-filtered'));
}
[pfq,pfstatus,pfsug,pfschuna,pffrom,pfto,pfclosed,pfopenonly,pfscope].forEach(function(el){
  if(!el)return;
  var h=function(){cancelPendingUrlState();expanded=false;apply();};
  el.addEventListener('input',h);el.addEventListener('change',h);
});
// Checking "הצג בקשות שהסתיימו" also selects the closed+issued group chips:
// the checkbox would otherwise reveal nothing while those groups are
// unselected (both gates must pass for a terminal row to show).
// #409: the neighborhood field is display-only - reveal it on demand.
if(pfshowschuna){
  var applySchunaView=function(){
    document.getElementById('permits-table').classList.toggle('show-schuna',pfshowschuna.checked);
  };
  pfshowschuna.addEventListener('change',function(){cancelPendingUrlState();applySchunaView();apply();});
  applySchunaView();
}
if(pfclosed&&pfgroups){
  pfclosed.addEventListener('change',function(){
    cancelPendingUrlState();
    pfgroups.querySelectorAll('.chip').forEach(function(c){
      var g=c.getAttribute('data-group');
      if(g==='closed'||g==='issued'){
        c.classList.toggle('sel',pfclosed.checked);
        c.setAttribute('aria-pressed',pfclosed.checked?'true':'false');
      }
    });
    expanded=false;apply();
  });
}
document.getElementById('pfreset').addEventListener('click',function(){
  cancelPendingUrlState();
  pfq.value='';pfstatus.value='';pfsug.value='';if(pfschuna)pfschuna.value='';pffrom.value='';pfto.value='';
  pfclosed.checked=false;if(pfscope)pfscope.checked=false;if(pfopenonly)pfopenonly.checked=true;
  if(pfshowschuna){pfshowschuna.checked=false;document.getElementById('permits-table').classList.remove('show-schuna');}
  pfgroups.querySelectorAll('.chip').forEach(function(c){
    var on=c.getAttribute('data-default')==='1';
    c.classList.toggle('sel',on);c.setAttribute('aria-pressed',on?'true':'false');
  });
  expanded=false;apply();
});
pmore.addEventListener('click',function(){cancelPendingUrlState();expanded=!expanded;apply();});
function statusClass(st){
  st=st||'';
  if(st.indexOf('נסגרה')!==-1)return 'c-closed';
  if(st.indexOf('הופק')!==-1)return 'c-approved';
  if(st.indexOf('פרסום')!==-1||st.indexOf('הודעות לפני תקנה')!==-1)return 'c-deposit';
  if(st.indexOf('וועד')!==-1||st.indexOf('ועדת')!==-1||st.indexOf('רשות הרישוי')!==-1)return 'c-review';
  if(st.indexOf('טיוטת היתר')!==-1)return 'c-cond';
  return 'c-inproc';
}
var GROUP_LABELS={'unmapped':'לא מסווג'};
var GROUP_CLASS={'unmapped':'c-inproc'};
function ensureGroupChips(){
  // #622: subset rows can introduce a status absent from the weekly shell.
  // Add the selected fail-visible chip without inventing full-dataset counts.
  var have={};
  pfgroups.querySelectorAll('.chip').forEach(function(c){have[c.getAttribute('data-group')]=1;});
  rows.forEach(function(r){
    var k=r.getAttribute('data-group')||'unmapped';
    if(have[k])return;
    have[k]=1;
    var c=document.createElement('span');
    c.className='chip '+(GROUP_CLASS[k]||'c-inproc')+' sel';
    c.setAttribute('data-group',k);
    c.setAttribute('data-default','1');
    c.setAttribute('data-label',GROUP_LABELS[k]||k);
    c.textContent=GROUP_LABELS[k]||k;
    pfgroups.insertBefore(c,pfgroups.querySelector('.more-statuses'));
  });
}
function rebuildDerived(){
  ensureGroupChips(); // One chip builder for subset and full-list paths (#625).
  // #414: chips, filter options and counters derive from the loaded fragment
  // rows (the live source), not the weekly index.html shell; #521: the legend
  // counts are per status GROUP, raw statuses fill the select.
  var counts={},sugs={},closed=0,gcounts={},outscope=0,i,st,sug,g;
  var dated=0,planned=0;
  for(i=0;i<rows.length;i++){
    if(validIso(rows[i].getAttribute('data-pub')||''))dated++;
    if(validIso(rows[i].getAttribute('data-pubend')||''))planned++;
    st=rows[i].getAttribute('data-status')||'';
    if(st)counts[st]=(counts[st]||0)+1;
    sug=rows[i].getAttribute('data-sug')||'';
    if(sug)sugs[sug]=1;
    if(rows[i].getAttribute('data-active')==='0')closed++;
    g=rows[i].getAttribute('data-group')||'unmapped';
    gcounts[g]=(gcounts[g]||0)+1;
    if(rows[i].getAttribute('data-scope')==='out')outscope++;
  }
  var coverage=document.getElementById('permit-coverage-counts');
  if(coverage)coverage.textContent=rows.length+' בקשות במאגר; '+dated+
    ' עם תאריך תחילת פרסום; '+planned+' עם סיום פרסום מתוכנן; '+
    (rows.length-dated)+' ללא תאריך תחילת פרסום.';
  pfgroups.querySelectorAll('.chip').forEach(function(c){
    var k=c.getAttribute('data-group');
    c.textContent=c.getAttribute('data-label')+' ('+(gcounts[k]||0)+')';
    delete gcounts[k];
  });
  function refill(sel,first,values){
    var keep=sel.value;
    sel.innerHTML='';
    var o=document.createElement('option');o.value='';o.textContent=first;sel.appendChild(o);
    values.forEach(function(v){var x=document.createElement('option');x.value=v;x.textContent=v;sel.appendChild(x);});
    sel.value=values.indexOf(keep)!==-1?keep:'';
  }
  refill(pfstatus,'כל סטטוסי המקור',Object.keys(counts).sort());
  refill(pfsug,'כל הסוגים',Object.keys(sugs).sort());
  if(pfclosed&&pfclosed.parentNode&&pfclosed.parentNode.lastChild){
    pfclosed.parentNode.lastChild.textContent=' הצג בקשות שהסתיימו ('+closed+')';
  }
  if(pfscope&&pfscope.parentNode&&pfscope.parentNode.lastChild){
    pfscope.parentNode.lastChild.textContent=' הצג גם מחוץ ל-7 השכונות ('+outscope+')';
  }
}
if(pfgroups){
  pfgroups.addEventListener('click',function(ev){
    var c=ev.target.closest?ev.target.closest('.chip'):null;
    if(!c||!pfgroups.contains(c))return;
    cancelPendingUrlState();c.classList.toggle('sel');
    c.setAttribute('aria-pressed',c.classList.contains('sel')?'true':'false');
    expanded=false;apply();
  });
}
// #573: a newer publication list can precede the permit-feed status update.
// Overlay display evidence only. Never rewrite the raw source status or create
// a deadline. Only confirmed in-scope, valid-dated, nonterminal rows qualify.
// 90 days is a display-evidence freshness policy, NOT a legal deadline.
var PUBLICATION_EVIDENCE_MAX_DAYS=90;
var publicationEvidence=[];
function applyPublicationEvidence(){
  var byId={};
  publicationEvidence.forEach(function(p){
    if(currentEvidence(p))byId[p.tik_num]=p;
  });
  rows.forEach(function(r){
    var p=byId[r.getAttribute('data-tik')];
    if(!p||r.getAttribute('data-active')!=='1')return;
    var current=r.getAttribute('data-pub')||'';
    // Feed status_date may be absent (all committed rows at this change);
    // then only the recency/current-publication and conservative postpub guards apply.
    var stage=r.getAttribute('data-statusdate')||'';
    var group=r.getAttribute('data-group');
    // #804: unknown official deadline is not a safe blank or a computed date.
    // Keep source planned dates and viewer links untouched. Equal-date evidence
    // still needs the warning even when it cannot promote the display again.
    if((!validIso(current)||p.publication_date>=current)&&
       (group==='obj'||(!validIso(stage)||p.publication_date>=stage))&&
       (group!=='postpub'||(validIso(stage)&&p.publication_date>stage))){
      var official=validIso(p.objection_deadline)?p.objection_deadline:'';
      // #519: the official printed-notice deadline (PD900) is a NEW field
      // alongside the feed's planned end; the printed notice wins for
      // objection work (Palmach 41: official 13.11 vs feed-planned 24.11).
      r.setAttribute('data-pubend-official',official);
      var note=r.querySelector('[data-deadline-note]');
      if(note){
        note.textContent=official?TF('{_DL_OFFICIAL_TMPL_}',{date:official.split('-').reverse().join('.')}):
          '{_DL_UNKNOWN_}';
        note.className=official?'pub-official':'pub-missing';
      }
    }
    if(group==='postpub'&&(!validIso(stage)||p.publication_date<=stage))return;
    if(validIso(stage)&&p.publication_date<=stage)return;
    // An older/repeated listing cannot resurrect a later workflow state.
    if(validIso(current)&&p.publication_date<=current)return;
    // A publication sighting does not establish filing eligibility for paid advance.
    r.setAttribute('data-group',r.getAttribute('data-status')==='שולמה מקדמה'?'pubcheck':'obj');
    r.setAttribute('data-publication-evidence',p.publication_date);
    r.setAttribute('data-pub',p.publication_date);
    r.setAttribute('data-pubcat','dated');
    var cell=r.querySelector('[data-publication-cell]');
    if(cell){
      cell.textContent=p.publication_date.split('-').reverse().join('.')+' (פרסום עירוני; קבוצת התצוגה נקבעת לפי הפרסום)';
      cell.setAttribute('data-iso',p.publication_date);
    }
  });
}
function currentEvidence(p){
  // The overlay window, shared with the #441 subset safety net.
  if(!p||p.in_polygon!==true||!validIso(p.publication_date))return false;
  var age=(Date.parse(TODAY+'T00:00:00Z')-Date.parse(p.publication_date+'T00:00:00Z'))/86400000;
  return age>=0&&age<=PUBLICATION_EVIDENCE_MAX_DAYS;
}
fetch('publications_active.json').then(function(r){if(!r.ok)throw new Error('unavailable');return r.json();}).then(function(list){
  if(!Array.isArray(list))throw new Error('invalid publication list');
  publicationEvidence=list;
  try{
    applyPublicationEvidence();sortRows();if(fullLoaded)rebuildDerived();
    // #757: complete a deferred URL-state restore a failed post-install never
    // reached: clearing the render retry below without it would strand the
    // pending state with no way to re-run. Must precede apply() so the
    // restored controls filter this render. Only once the full rows are in:
    // group chips introduced by the full rows (ensureGroupChips, #622) do not
    // exist on the subset, so an earlier restore would fail validation and
    // silently drop the link's group selection.
    if(fullLoaded&&pendingUrlState&&permitLink){permitLink.restore();pendingUrlState=false;setFilterLinksPending(false);}
    apply();
    if(window.__renderUrgent)window.__renderUrgent();
    // A successful re-render supersedes any earlier render failure.
    if(renderFailed){renderFailed=false;window.__permitsRenderFailed=false;pfload.textContent='';}
  }catch(err){
    showRenderRetry(function(){
      applyPublicationEvidence();sortRows();if(fullLoaded)rebuildDerived();
      if(fullLoaded&&pendingUrlState&&permitLink){permitLink.restore();pendingUrlState=false;setFilterLinksPending(false);}
      apply();
      if(window.__renderUrgent)window.__renderUrgent();
    });
  }
  // Data-state signaling is not rendering: it must fire even when the render
  // above failed, or the #441 safety net never learns about new evidence.
  window.__permitPublicationEvidenceLoaded=true;
  document.dispatchEvent(new Event('publication-evidence-loaded'));
}).catch(function(){window.__permitPublicationEvidenceFailed=true;});
// #441: the page first loads the small default-view subset
// (permits-default.html: active default-group rows not out of scope, plus
// rows with in-polygon publication evidence). The full permits.html loads
// once, through one shared promise, on the first interaction that leaves the
// default view. A non-default view never shows subset results: it shows a
// loading state, and on failure a retry button while the subset stays.
var fullLoaded=false,fullPromise=null,fullFailed=false;
// Closure state; the window.__permits* flags are test hooks only.
var defaultFailed=false,evidenceNeedsFull=false;
var defaultLoaded=false,evidenceLoaded=false,pendingUrlState=false,permitLink=null;
function setFilterLinksPending(v){
  ['copy-plan-link','copy-permit-link'].forEach(function(id){var b=document.getElementById(id);if(b)b.disabled=v;});
}
var pfload=document.createElement('span');
pfload.id='pfload';pfload.setAttribute('role','status');
if(pfcount&&pfcount.parentNode)pfcount.parentNode.insertBefore(pfload,pfcount.nextSibling);
function installRows(h){
  var tb=document.querySelector('#permits-table tbody');if(!tb)return false;
  tb.innerHTML=h;
  rows=Array.prototype.slice.call(tb.querySelectorAll('tr'));
  ensureGroupChips();
  applyPublicationEvidence();
  sortRows();
  return true;
}
function isDefaultView(){
  if(pendingUrlState)return false;
  if(expanded||pfq.value.trim()||pfstatus.value||pfsug.value||(pfschuna&&pfschuna.value)||pffrom.value||pfto.value)return false;
  if(pfclosed.checked||(pfscope&&pfscope.checked)||(pfopenonly&&!pfopenonly.checked))return false;
  var same=true;
  pfgroups.querySelectorAll('.chip').forEach(function(c){
    if(c.classList.contains('sel')!==(c.getAttribute('data-default')==='1'))same=false;
  });
  return same;
}
function showRetry(){
  pfload.textContent='טעינת הרשימה המלאה נכשלה. ';
  var b=document.createElement('button');
  b.type='button';b.id='pfretry';b.textContent='נסו שוב';
  b.addEventListener('click',function(){loadFullPermits();});
  pfload.appendChild(b);
}
function showLoadState(){
  if(fullLoaded){if(!renderFailed)pfload.textContent='';return;}
  if(isDefaultView()&&!defaultFailed){
    // The subset view stays visible. A full load the evidence safety net
    // asked for (a current publication outside the subset) must still say
    // when it failed, or that permit is silently missing.
    // A failed full fetch for evidence missing from the subset is the
    // blocking problem: show its retry first. The render failure re-surfaces
    // through the post-install catch once the fetch succeeds.
    if(fullFailed&&evidenceNeedsFull)showRetry();
    // A render failure otherwise stays visible until its retry succeeds: a
    // later publications/apply cycle must not wipe it in the default view.
    else if(renderFailed){/* keep the render retry visible */}
    else pfload.textContent='';
    return;
  }
  rows.forEach(function(r){r.classList.add('filtered-out');});
  pmore.style.display='none';
  pfcount.textContent='';pfunknown.textContent='';
  if(fullFailed)showRetry();
  else pfload.textContent='טוען את הרשימה המלאה…';
}
// #624: a post-install render failure is not a load failure. The rows are
// already in the table, so the honest state is "loaded, processing failed"
// with a retry that re-runs only the post-install steps - not a refetch.
var renderFailed=false;
function showRenderRetry(rerun){
  renderFailed=true;window.__permitsRenderFailed=true;
  pfload.textContent='הרשימה נטענה אך עיבוד התצוגה נכשל. ';
  var b=document.createElement('button');
  b.type='button';b.id='pfrenderretry';b.textContent='נסו שוב';
  b.addEventListener('click',function(){
    try{rerun();renderFailed=false;window.__permitsRenderFailed=false;pfload.textContent='';}
    catch(err){showRenderRetry(rerun);}
  });
  pfload.appendChild(b);
}
function runFullPostInstall(){
  rebuildDerived();
  if(pendingUrlState&&permitLink){permitLink.restore();pendingUrlState=false;setFilterLinksPending(false);}
  apply();
  if(window.__renderUrgent)window.__renderUrgent();
}
function loadFullPermits(){
  if(fullLoaded)return Promise.resolve(true);
  if(fullPromise)return fullPromise;
  fullFailed=false;window.__permitsFailed=false;
  fullPromise=fetch('permits.html').then(function(r){if(!r.ok)throw new Error('http');return r.text();}).then(function(h){
    if(!installRows(h))throw new Error('permit table unavailable');
    fullLoaded=true;
    try{runFullPostInstall();renderFailed=false;window.__permitsRenderFailed=false;pfload.textContent='';}
    catch(err){
      // The rows stay installed for the retry, but never unfiltered under an
      // active non-default view: replay the filter before surfacing the state.
      try{apply();}catch(ignore){}
      showRenderRetry(runFullPostInstall);
    }
    window.__permitsLoaded=true;
    return true;
  }).catch(function(){
    fullPromise=null;fullFailed=true;window.__permitsFailed=true;
    showLoadState();
    return false;
  });
  showLoadState();
  return fullPromise;
}
window.__loadFullPermits=loadFullPermits;
// Safety net for the #573 overlay: the publication list refreshes daily,
// independently of the permit render. Evidence the overlay would apply today
// for a tik missing from the subset means the subset may be older than the
// evidence: load it all. Old evidence (outside the overlay window, e.g. for
// closed requests) promotes nothing, so it must not cost the full fetch.
function evidenceOutsideSubset(ids){
  var have={};
  rows.forEach(function(r){have[r.getAttribute('data-tik')]=1;});
  // ids: set of tiks that exist in the full table (permit-ids.json), or null
  // when that list is unavailable. Evidence for a tik that is in no table row
  // cannot be shown by loading the full list, so it must not cost the fetch.
  return publicationEvidence.some(function(p){return currentEvidence(p)&&!have[p.tik_num]&&(ids===null||ids[p.tik_num]===1);});
}
var permitIdsPromise=null;
function loadPermitIds(){
  if(!permitIdsPromise)permitIdsPromise=fetch('permit-ids.json').then(function(r){if(!r.ok)throw new Error('http');return r.json();}).then(function(d){
    var s={};
    if(!d||!Array.isArray(d.ids))return null;
    d.ids.forEach(function(i){if(typeof i==='string')s[i]=1;});
    return s;
  }).catch(function(){return null;});
  return permitIdsPromise;
}
function checkSubsetAgainstEvidence(){
  if(fullLoaded||!defaultLoaded||!evidenceLoaded||!evidenceOutsideSubset(null))return;
  loadPermitIds().then(function(ids){
    if(!fullLoaded&&evidenceOutsideSubset(ids)){evidenceNeedsFull=true;loadFullPermits();}
  });
}
document.addEventListener('publication-evidence-loaded',function(){evidenceLoaded=true;checkSubsetAgainstEvidence();});
fetch('permits-default.html').then(function(r){if(!r.ok)throw new Error('http');return r.text();}).then(function(h){
  if(fullLoaded)return;
  if(!installRows(h))return;
  // #624: a subset render failure keeps the subset rows and says so; it is
  // not a subset fetch failure and must not trigger a misleading full reload.
  try{
    apply();
    if(window.__renderUrgent)window.__renderUrgent();
  }catch(err){
    try{apply();}catch(ignore){}
    showRenderRetry(function(){apply();if(window.__renderUrgent)window.__renderUrgent();});
  }
  defaultLoaded=true;window.__permitsDefaultLoaded=true;
  checkSubsetAgainstEvidence();
}).catch(function(){
  // No subset (an older deploy, or a fetch error): fall back to the full list.
  defaultFailed=true;window.__permitsDefaultFailed=true;loadFullPermits();
});
permitLink=window.GinotFilterLinks.register('permit',
  {pfq:1,pfstatus:1,pfsug:1,pfschuna:1,pfshowschuna:1,pffrom:1,pfto:1,pfclosed:1,pfopenonly:1,pfscope:1}, {
  keys:['expanded','groups'],
  restore:function(p,n){
    if(p.get(n+'.expanded')==='1')expanded=true;
    var raw=p.get(n+'.groups'),chips=Array.from(pfgroups.querySelectorAll('.chip'));
    var wanted=raw&&raw.length<=500?raw.split(','):[];
    var valid=raw!==null&&raw.length<=500&&wanted.every(function(k){
      return chips.some(function(c){return c.getAttribute('data-group')===k;});
    });
    if(valid){
      chips.forEach(function(c){c.classList.toggle('sel',wanted.indexOf(c.getAttribute('data-group'))!==-1);});
    }else if(pfclosed.checked){
      chips.forEach(function(c){var g=c.getAttribute('data-group');if(g==='closed'||g==='issued')c.classList.add('sel');});
    }
    // A bare permit deep link (?permit.pfq=..., no filters=1 marker)
    // targets one permit: widen every default visibility gate so the target
    // is always revealed - terminal rows, elapsed objection windows,
    // non-default status groups (e.g. review/draft), and out-of-area rows.
    // A copied filters=1 link carries the sender's saved state, so it is
    // never widened; explicit gate params also skip this branch.
    // #409: a bare neighborhood link (?permit.pfschuna=...) is widened the same
    // way: "show me everything in X" must include closed and out-of-window rows.
    if(p.get('filters')===null&&(p.get(n+'.pfq')||p.get(n+'.pfschuna'))&&p.get(n+'.pfclosed')===null&&p.get(n+'.pfopenonly')===null&&p.get(n+'.pfscope')===null&&raw===null&&!p.get(n+'.pfstatus')){
      pfclosed.checked=true;
      if(pfopenonly)pfopenonly.checked=false;
      if(pfscope)pfscope.checked=true;
      chips.forEach(function(c){c.classList.add('sel');c.setAttribute('aria-pressed','true');});
    }
    // #409: a restored pfshowschuna checkbox fires no change event -
    // sync the display class here.
    if(pfshowschuna)document.getElementById('permits-table').classList.toggle('show-schuna',pfshowschuna.checked);
  },
  write:function(p,n){
    if(expanded)p.set(n+'.expanded','1');
    var chips=Array.from(pfgroups.querySelectorAll('.chip'));
    if(pfclosed.checked||chips.some(function(c){return c.classList.contains('sel')!==(c.getAttribute('data-default')==='1');})){
      p.set(n+'.groups',chips.filter(function(c){return c.classList.contains('sel');}).map(function(c){return c.getAttribute('data-group');}).sort().join(','));
    }
  }
});
pendingUrlState=permitLink.hasState;
if(pendingUrlState){setFilterLinksPending(true);loadFullPermits();}
sortRows();apply();
})();
""".replace("{_NORM_SEARCH_JS}", _NORM_SEARCH_JS)


def _permits_js(lang: str, pre: str) -> str:
    """The permits-section script in lang; pre prefixes the shared data fetch
    (publications_active.json) from a per-language page. The permits.html and
    permits-default.html fragments are per-language and sit next to the page,
    so they stay unprefixed. Source-status matching strings stay Hebrew (they
    match raw values from the municipal feed)."""
    import json as _json

    from . import i18n as _i18n

    def J(key: str) -> str:
        return _json.dumps(_i18n.t(lang, key), ensure_ascii=False)

    out = _PERMITS_JS
    out = out.replace(
        "(function(){\nvar rows=",
        "(function(){\nvar TF=function(s,m){return String(s).replace(/\\{(\\w+)\\}/g,function(_,k){return m[k];});};\nvar rows=",
    )
    # The full-list install rebuilds the status select from the raw values;
    # show each as its translated label (the option value stays raw).
    psl = _json.dumps(
        {
            raw: _i18n.t(lang, key)
            for raw, key in _i18n.PERMIT_STATUS_KEYS.items()
            if lang != _i18n.default_lang()
        },
        ensure_ascii=False,
    )
    # Same for the type select (#1175 follow-up): the option text is the
    # translated type, the value stays the raw Hebrew data-sug.
    pgl = _json.dumps(
        {
            raw: _i18n.t(lang, key)
            for raw, key in _i18n.PERMIT_SUG_KEYS.items()
            if lang != _i18n.default_lang()
        },
        ensure_ascii=False,
    )
    out = out.replace(
        "x.value=v;x.textContent=v;",
        "x.value=v;x.textContent=(sel===pfstatus&&PSL[v])||(sel===pfsug&&PSG[v])||v;",
    )
    out = out.replace(
        "var TF=function", f"var PSL={psl};\nvar PSG={pgl};\nvar TF=function", 1
    )
    out = out.replace(
        "fetch('publications_active.json')", f"fetch('{pre}publications_active.json')"
    )
    out = out.replace("fetch('permit-ids.json')", f"fetch('{pre}permit-ids.json')")
    out = out.replace(
        "pmore.textContent=expanded?'הצג 20 הראשונות':'הצג את כל '+n+' הבקשות';",
        f"pmore.textContent=expanded?{J('permitsjs.show_first20')}:TF({J('permitsjs.show_all')},{{n:n}});",
    )
    out = out.replace(
        "pfcount.textContent='מציג '+Math.min(n,expanded?n:20)+' מתוך '+n;",
        f"pfcount.textContent=TF({J('permitsjs.showing')},{{shown:Math.min(n,expanded?n:20),total:n}});",
    )
    out = out.replace(
        "pfunknown.textContent=(c3||c4)?'תאריך פרסום חסר: '+c3+' (פורסם, תאריך לא ידוע) · '+c4+' (אין ראיית פרסום)':'';",
        f"pfunknown.textContent=(c3||c4)?TF({J('permitsjs.unknown')},{{c3:c3,c4:c4}}):'';",
    )
    out = out.replace(
        "if(coverage)coverage.textContent=rows.length+' בקשות במאגר; '+dated+\n"
        "    ' עם תאריך תחילת פרסום; '+planned+' עם סיום פרסום מתוכנן; '+\n"
        "    (rows.length-dated)+' ללא תאריך תחילת פרסום.';",
        f"if(coverage)coverage.textContent=TF({J('permits.coverage_text')},{{total:rows.length,dated:dated,planned:planned,nodate:rows.length-dated}});",
    )
    out = out.replace(
        "refill(pfstatus,'כל סטטוסי המקור',",
        f"refill(pfstatus,{J('permits.status_all')},",
    )
    out = out.replace(
        "refill(pfsug,'כל הסוגים',",
        f"refill(pfsug,{J('permits.sug_all')},",
    )
    out = out.replace(
        "pfclosed.parentNode.lastChild.textContent=' הצג בקשות שהסתיימו ('+closed+')';",
        f"pfclosed.parentNode.lastChild.textContent=' '+TF({J('permits.closed')},{{n:closed}});",
    )
    out = out.replace(
        "pfscope.parentNode.lastChild.textContent=' הצג גם מחוץ ל-7 השכונות ('+outscope+')';",
        f"pfscope.parentNode.lastChild.textContent=' '+TF({J('permits.scope')},{{n:outscope}});",
    )
    out = out.replace(
        "var GROUP_LABELS={'unmapped':'לא מסווג'};",
        f"var GROUP_LABELS={{'unmapped':{J('permitsjs.group_unmapped')}}};",
    )
    out = out.replace(
        "pfload.textContent='טעינת הרשימה המלאה נכשלה. ';",
        f"pfload.textContent={J('permitsjs.retry_load')};",
    )
    out = out.replace(
        "b.textContent='נסו שוב';", f"b.textContent={J('permitsjs.retry')};"
    )
    out = out.replace(
        "pfload.textContent='טוען את הרשימה המלאה…';",
        f"pfload.textContent={J('permitsjs.loading_full')};",
    )
    out = out.replace(
        "pfload.textContent='הרשימה נטענה אך עיבוד התצוגה נכשל. ';",
        f"pfload.textContent={J('permitsjs.render_failed')};",
    )
    out = out.replace("'{_DL_UNKNOWN_}'", J("permitsjs.deadline_unknown"))
    out = out.replace("'{_DL_OFFICIAL_TMPL_}'", J("permitsjs.official_deadline"))
    out = out.replace(
        "' (פרסום עירוני; קבוצת התצוגה נקבעת לפי הפרסום)'",
        J("permitsjs.pubcell_suffix"),
    )
    return out


# Section: Main page rendering


def _social_meta(council_name: str, base_url: str, preview_image: bool) -> str:
    """Open Graph + Twitter card tags. The image URL must be absolute, so the
    image tags appear only with a base_url and a generated og.png."""
    title = f"תכניות תכנון ובנייה - {council_name}"
    desc = "תכניות והיתרים באזור: סטטוס, מועדי הפקדה ותאריך אחרון להתנגדות (משוער)."
    tags = [
        ("name", "description", desc),
        ("property", "og:type", "website"),
        ("property", "og:locale", "he_IL"),
        ("property", "og:title", title),
        ("property", "og:description", desc),
    ]
    if base_url:
        tags.append(("property", "og:url", base_url))
    if base_url and preview_image:
        tags += [
            ("property", "og:image", base_url.rstrip("/") + "/og.png"),
            ("property", "og:image:width", "1200"),
            ("property", "og:image:height", "630"),
            ("property", "og:image:alt", title),
            ("name", "twitter:card", "summary_large_image"),
            ("name", "twitter:image", base_url.rstrip("/") + "/og.png"),
        ]
    else:
        tags.append(("name", "twitter:card", "summary"))
    tags += [("name", "twitter:title", title), ("name", "twitter:description", desc)]
    return "\n".join(f'<meta {k}="{n}" content="{_e(v)}">' for k, n, v in tags)


def render_index(
    rows: list[dict],
    changes: list[dict],
    generated: str,
    council_name: str,
    permits: list[dict] | None = None,
    base_url: str = "",
    preview_image: bool = False,
    reviews: dict[str, str] | None = None,
    rows_file: str | None = None,
    permits_file: str | None = None,
    permits_default_file: str | None = None,
    evidence_tiks: frozenset = frozenset(),
    lang: str = "he",
    conservation_cases: list[dict] | None = None,
) -> str:
    reviews = reviews or {}
    from . import conservation as _conservation
    from . import i18n as _i18n
    from . import mapview

    _meta = _i18n.meta(lang)
    pre = _i18n.asset_prefix(lang)

    def _t(key: str, **fmt) -> str:
        return _i18n.t(lang, key, **fmt)

    def _claim_text(r):
        c = _iso(r.get("forum_deadline_claim"))
        if not c:
            return ""
        fd = _iso(r.get("forum_deadline_claim_forum_date"))
        return _e(
            _t(
                "index.forum_claim",
                forum=f"{fd[8:10]}.{fd[5:7]}.{fd[2:4]}" if fd else "",
                date=f"{c[8:10]}.{c[5:7]}.{c[2:4]}",
            )
        )

    rows = sort_rows(rows)
    statuses = sorted({(r.get("station_desc") or "") for r in rows} - {""})

    def _status_class(st):
        if "הפקדה" in st:
            return "c-deposit"
        if "בדיקה" in st:
            return "c-review"
        if "תנאים" in st:
            return "c-cond"
        if "הכרעה" in st:
            return "c-decision"
        if "בהליך" in st:
            return "c-inproc"
        if "אישור" in st:
            return "c-approved"
        return ""

    def _label(st):
        return _i18n.plan_status_label(lang, st)

    def chip(st):
        st = st or ""
        return f'<span class="chip {_status_class(st)}" data-status="{_e(st)}">{_e(_label(st))}</span>'

    def legend_chip(st):
        st = st or ""
        return (
            f'<button type="button" class="chip {_status_class(st)}"'
            f' data-status="{_e(st)}" aria-pressed="false">{_e(_label(st))}</button>'
        )

    def review_cell(r):
        url = reviews.get(r["pl_number"])
        source = _community_source_link(r["pl_number"], lang, pre)
        if not url:
            return source or "—"
        return (
            f"<a class='ai-review' href='{pre}{_e(url)}' "
            f'title="{_e(_t("index.review_link_title"))}">{_e(_t("index.review_link_text"))}</a>'
        ) + source

    def tr(r):
        extra = neighborhoods.search_extra(r.get("pl_name") or "")
        search = _e(
            (r["pl_number"] + " " + (r.get("pl_name") or "") + " " + extra)
            .strip()
            .lower()
        )
        attrs = (
            f"data-status='{_e(r.get('station_desc'))}' data-flag='{_e(r.get('inside_flag'))}' "
            f"data-recv='{_e(_iso(r.get('receiving_date')))}' data-dep='{_e(_iso(_deposit_date(r)))}' "
            f"data-open='{1 if r['_open_obj'] else 0}' data-obj='{_e(_objection_deadline_iso(r))}' data-verf='{1 if r.get('objection_deadline_verified') else 0}' data-num='{_e(r['pl_number'])}' data-name='{_e((r.get('pl_name') or '').lower())}' data-area='{_e(r['pl_area_dunam'])}' "
            f"data-active='{1 if r['_open_obj'] or _is_active(r) else 0}' data-search='{search}'"
        )
        cls = "new" if r.get("_is_new") else ""
        return (
            f"<tr class='{cls}' {attrs}>"
            f"<td><a href='{_e(r['mavat_url'])}'>{_e(r['pl_number'])}</a></td>"
            f"<td>{_e(r['pl_name'])}</td><td>{chip(r['station_desc'])}</td>"
            f"<td data-label='{_e(_t('index.col_recv'))}'>{_date_cell(r['receiving_date'])}</td>"
            f"<td data-label='{_e(_t('index.col_dep'))}'>{_deposit_cell(r, _t)}</td>"
            f"<td class='derived' data-label='{_e(_t('index.col_obj'))}'>{_objection_cell(r, _e(_t('index.obj_verified_tooltip')), _claim_text(r), _t('index.obj_estimate'))}</td>"
            f"<td data-label='{_e(_t('index.col_area'))}'>{_e(r['pl_area_dunam'])}</td><td data-label='{_e(_t('index.col_review'))}'>{review_cell(r)}</td></tr>"
        )

    new_ids = {c["pl_number"] for c in changes if c["kind"] == "new"}
    for r in rows:
        r["_is_new"] = r["pl_number"] in new_ids
    if rows_file:  # full set loads client-side (#164); the page keeps only the top rows
        with open(rows_file, "w", encoding="utf-8") as fh:
            fh.write("\n".join(tr(r) for r in rows))
    body = "\n".join(tr(r) for r in rows[:COLLAPSE_TOP])
    stats_html = stats_section(rows, lang)
    # Urgent = derived objection deadline within [0, URGENT_DAYS] of the
    # generation date; the browser recomputes the same window at page load
    # against "today" in Asia/Jerusalem, so the row stays current between
    # refreshes with no Action (issue #153).
    gen_d = datetime.date.fromisoformat(generated)

    def _urgent_window(r):
        iso = _objection_deadline_iso(r)
        if not iso:
            return False
        try:
            dd = (datetime.date.fromisoformat(iso) - gen_d).days
        except ValueError:
            return False
        return 0 <= dd <= URGENT_DAYS

    urgent = sorted(
        (r for r in rows if _urgent_window(r)),
        key=lambda r: _objection_deadline_iso(r),
    )
    urgent_html = (
        "".join(
            f"<li><a href='{_e(r['mavat_url'])}'>{_e(r['pl_number'])}</a> {_e(r['pl_name'])} - "
            f"{_e(_t('index.urgent_deadline_verified' if r.get('objection_deadline_verified') else 'index.urgent_deadline'))} {_e(_objection_deadline_fmt(r))}</li>"
            for r in urgent
        )
        or f"<li>{_e(_t('index.none'))}</li>"
    )
    _kinds = ("new", "status_change", "removed")

    def _kind_label(kind):
        return _t(f"changes.kind_{kind}") if kind in _kinds else kind

    changes_html = (
        "".join(
            f"<li data-kind='{_e(c['kind'])}'>{_e(_kind_label(c['kind']))}: <a href='{_e(c['mavat_url'])}'>{_e(c['pl_number'])}</a> {_e(c['pl_name'])}"
            + (
                f" ({_e(_i18n.plan_status_label(lang, c.get('from') or ''))} → {_e(_i18n.plan_status_label(lang, c.get('to') or ''))})"
                if c["kind"] == "status_change"
                else ""
            )
            + "</li>"
            for c in changes
        )
        or f"<li>{_e(_t('index.no_changes'))}</li>"
    )
    _kind_chip = {"new": "c-approved", "status_change": "c-deposit", "removed": ""}
    changes_filter_opts = "".join(
        f"<button type='button' class='{('chip ' + _kind_chip[k]).strip()}' data-kind='{k}' aria-pressed='false'>"
        f"{_e(_t(f'changes.kind_{k}'))} ({sum(1 for c in changes if c['kind'] == k)})</button>"
        for k in _kinds
    )
    status_opts = "".join(
        f"<option value='{_e(s)}'>{_e(_label(s))}</option>" for s in statuses
    )
    n_approved = sum(1 for r in rows if not r["_open_obj"] and not _is_active(r))
    suggest_options = "".join(
        f"<option value='{_e(t)}'></option>"
        for t in neighborhoods.autocomplete_terms()
        + sorted(r["pl_number"] for r in rows)
    )
    legend = (
        f'<div class="legend plan-legend"><b>{_e(_t("index.legend_label"))}</b> '
        + " ".join(legend_chip(s) for s in statuses)
        + "</div>"
    )
    return f"""<!DOCTYPE html>
<html dir="{_meta["dir"]}" lang="{_meta["lang"]}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(_t("index.html_title", council=council_name))}</title>
<link rel="alternate" type="application/atom+xml" href="{pre}feed.xml">
{_social_meta(council_name, base_url, preview_image)}
{_i18n.hreflang_links("index.html", base_url)}
<link rel="icon" type="image/x-icon" sizes="16x16 32x32 48x48" href="{pre}favicon.ico?v=20261022">
<link rel="icon" type="image/svg+xml" sizes="any" href="{pre}favicon.svg?v=20261022">
<link rel="icon" type="image/png" sizes="32x32" href="{pre}favicon-32.png?v=20261022">
<link rel="apple-touch-icon" sizes="180x180" href="{pre}apple-touch-icon.png?v=20261022">
<meta name="theme-color" content="#101f5b">
<link rel="stylesheet" href="{pre}style.css"><link rel="stylesheet" href="{pre}plan-map.css">{_ANALYTICS_SNIPPET}</head><body>
{_i18n.js_snippet(lang, mapview.MAP_JS_KEYS + _FL_JS_KEYS)}
{_i18n.switcher(lang, "index.html")}
<h1>{_e(_t("index.h1", council=council_name))}</h1>
<p>{_e(_t("index.updated", generated=generated))}</p>
{_i18n.draft_note(lang)}
<p><a class="cta-email" href="{pre}{_i18n.page_path(lang, "email.html")}">&#9993; {_e(_t("index.email_cta"))}</a></p>
<p>{_t("index.default_order_html", top=COLLAPSE_TOP, n_approved=n_approved)}</p>
<p>{_t("index.obj_column_note_html")}</p>
<p>{_t("index.review_note_html")}</p>
{legend}
<div id="filters">
<input id="fq" type="search" list="fq-suggest" placeholder="{_e(_t("index.search_placeholder"))}" title="{_e(_t("index.search_title"))}">
<datalist id="fq-suggest">{suggest_options}</datalist>
<select id="fstatus" aria-label="{_e(_t("index.fstatus_aria"))}"><option value="">{_e(_t("index.all_statuses"))}</option>{status_opts}</select>
<select id="fflag" aria-label="{_e(_t("index.fflag_aria"))}"><option value="">{_e(_t("index.flag_all"))}</option><option value="inside">{_e(_t("index.flag_inside"))}</option><option value="partial">{_e(_t("index.flag_partial"))}</option></select>
<label><input type="checkbox" id="fobj"> {_e(_t("index.open_obj_label"))}</label>
<label><input type="checkbox" id="fappr"> {_e(_t("index.show_approved", n=n_approved))}</label>
<label>{_e(_t("index.from_date"))} <input type="date" id="ffrom"></label>
<label>{_e(_t("index.to_date"))} <input type="date" id="fto"></label>
<button id="freset" type="button">{_e(_t("index.reset"))}</button>
<button id="copy-plan-link" type="button">{_e(_t("index.copy_link"))}</button>
<span id="fcount"></span>
</div>
<table id="plans"><thead><tr><th><button type="button" data-sort="num">{_e(_t("index.col_num"))}</button></th>
<th><button type="button" data-sort="name">{_e(_t("index.col_name"))}</button></th>
<th><button type="button" data-sort="status">{_e(_t("index.col_status"))}</button></th>
<th><button type="button" data-sort="recv">{_e(_t("index.col_recv"))}</button></th>
<th><button type="button" data-sort="dep">{_e(_t("index.col_dep"))}</button></th>
<th><button type="button" data-sort="obj">{_e(_t("index.col_obj"))}</button></th>
<th><button type="button" data-sort="area">{_e(_t("index.col_area"))}</button></th>
<th title="{_e(_t("index.col_review_title"))}">{_e(_t("index.col_review"))}</th></tr></thead>
<tbody>{body}</tbody></table>
<noscript><p>{_e(_t("index.noscript", top=COLLAPSE_TOP))}</p></noscript>
<button id="more" type="button">{_e(_t("index.show_all", n=len(rows)))}</button>
{_permits_section(permits or [], rows_file=permits_file, default_rows_file=permits_default_file, evidence_tiks=evidence_tiks, lang=lang, pre=pre)}
{mapview.panel(lang, pre)}
{_conservation.render_section(conservation_cases or [], _t, pre)}
<h2>{_e(_t("index.urgent_h"))}</h2><ul id="urgent-list">{urgent_html}</ul>
<details id="changes-panel" class="changes-panel">
<summary><h2>{_e(_t("index.changes_h"))} ({len(changes)})</h2></summary>
<div id="chfilter" role="group" aria-label="{_e(_t("changes.filter_aria"))}">{changes_filter_opts}</div>
<ul id="changes-list">{changes_html}</ul>
</details>
<script>(function(){{var g=document.getElementById('chfilter');if(!g)return;
function apply(){{var on={{}},n=0;g.querySelectorAll('button[aria-pressed=true]').forEach(function(b){{on[b.getAttribute('data-kind')]=1;n++;}});
document.querySelectorAll('#changes-list li[data-kind]').forEach(function(li){{li.hidden=n>0&&!on[li.getAttribute('data-kind')];}});}}
g.addEventListener('click',function(e){{var b=e.target.closest('button[data-kind]');if(!b)return;
b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')==='true'?'false':'true');apply();}});}})();</script>
{stats_html}
<footer dir="{_meta["dir"]}"><p>
{_e(_t("index.footer_html"))}
<a href="https://github.com/reihlinstinct/ginot-hair-plans">GitHub</a>
&middot; <a href="{pre}{_i18n.page_path(lang, "about.html")}">{_e(_t("index.footer_about"))}</a>
&middot; <a href="{pre}{_i18n.page_path(lang, "email.html")}">{_e(_t("index.footer_email"))}</a>
&middot; <a href="{pre}{_i18n.page_path(lang, "accessibility.html")}">{_e(_t("index.footer_a11y"))}</a>
&middot; <a href="https://github.com/reihlinstinct/ginot-hair-plans/blob/main/CONTRIBUTING.md">{_e(_t("index.footer_contrib"))}</a>
</p><p class="site-version">{_e(_t("index.version"))} <span dir="ltr">{__version__}</span> · Version {__version__}</p></footer>
<script src="{pre}filter-links.js"></script>
<script>{_js(lang, pre)}{_permits_js(lang, pre)}{_STATS_JS}</script>
<script>// Strip free-text search params from the URL before the analytics beacon
// executes (deferred), so search text never leaves the browser in the ping (#821).
(function(){{try{{var u=new URL(location.href),dirty=false;
['plan.fq','permit.pfq'].forEach(function(k){{if(u.searchParams.has(k)){{u.searchParams.delete(k);dirty=true;}}}});
if(dirty)history.replaceState(null,'',u);}}catch(e){{}}}})();</script>
</body></html>"""


# Section: Privacy-limited usage counters

_STATS_JS = r"""
// Anonymous usage statistics (#821): aggregate counters only. A search is
// reported ONLY when it exactly matches a value from the site's own data
// (a plan number/name, street, permit number, or filter value) after the
// same folding the search box uses; anything else is reported as "other".
// Raw free text never leaves the browser, and the server re-validates every
// key against its own dictionary before storing it. One event per distinct
// key per page load.
(function(){
{_NORM_SEARCH_JS}
var API='https://ginot-hair-api.reihlinstinct.workers.dev';
var sent={};
function sendStat(e,k){
  var id=e+'|'+k;
  if(sent[id])return;
  sent[id]=1;
  try{
    var blob=new Blob([JSON.stringify({e:e,k:k,src:'site'})],{type:'text/plain'});
    if(navigator.sendBeacon&&navigator.sendBeacon(API+'/stats/event',blob))return;
    fetch(API+'/stats/event',{method:'POST',body:blob,keepalive:true}).catch(function(){});
  }catch(err){}
}
// Same rule as the server's streetOf (worker/api.mjs): leading tokens until
// the first token containing a digit.
function streetOf(addr){
  var t=String(addr||'').trim().split(/\s+/),out=[];
  for(var i=0;i<t.length;i++){if(/\d/.test(t[i]))break;out.push(t[i]);}
  return out.join(' ');
}
var planDict=null,permitDict=null;
function buildPlanDict(){
  if(planDict)return planDict;
  planDict={};
  document.querySelectorAll('#plans tbody tr').forEach(function(r){
    var num=r.getAttribute('data-num')||'';
    if(num)planDict[normSearch(num)]=num;
    var nm=r.getAttribute('data-name')||'';
    // data-name is lowercased; report the exact plan number for a name hit.
    if(nm&&num)planDict[normSearch(nm)]=num;
    var st=r.getAttribute('data-status')||'';
    if(st)planDict[normSearch(st)]=st;
  });
  return planDict;
}
function buildPermitDict(){
  if(permitDict)return permitDict;
  permitDict={};
  document.querySelectorAll('#permits-table tbody tr').forEach(function(r){
    var tik=r.getAttribute('data-tik')||'';
    if(tik)permitDict[normSearch(tik)]=tik;
    var st=r.getAttribute('data-status')||'';
    if(st)permitDict[normSearch(st)]=st;
    var sug=r.getAttribute('data-sug')||'';
    if(sug)permitDict[normSearch(sug)]=sug;
    var td=r.querySelector('td:nth-child(2)');
    var addr=td&&td.firstChild?td.firstChild.textContent:'';
    var street=streetOf(addr);
    if(street)permitDict[normSearch(street)]=street;
  });
  return permitDict;
}
var tPlans,tPermits;
document.addEventListener('plans-filtered',function(){
  clearTimeout(tPlans);tPlans=setTimeout(reportPlans,1200);
});
document.addEventListener('permits-filtered',function(){
  clearTimeout(tPermits);tPermits=setTimeout(reportPermits,1200);
});
function reportPlans(){
  var fq=document.getElementById('fq');if(!fq)return;
  var q=normSearch(fq.value.trim());
  if(q)sendStat('search',buildPlanDict()[q]||'other');
  var fs=document.getElementById('fstatus');
  if(fs&&fs.value)sendStat('filter',fs.value);
}
function reportPermits(){
  var pfq=document.getElementById('pfq');if(!pfq)return;
  var q=normSearch(pfq.value.trim());
  if(q)sendStat('permits_search',buildPermitDict()[q]||'other');
  var st=document.getElementById('pfstatus');
  if(st&&st.value)sendStat('permits_filter',st.value);
  var sug=document.getElementById('pfsug');
  if(sug&&sug.value)sendStat('permits_filter',sug.value);
}
})();
""".replace("{_NORM_SEARCH_JS}", _NORM_SEARCH_JS)


# Strings the static filter-links.js needs (like mapview.MAP_JS_KEYS; the file
# keeps its Hebrew literals as fallback for pages without window.GINOT_I18N).
_FL_JS_KEYS = ["fl.aria", "fl.not_copied", "fl.copied"]


# Section: Site output orchestration


def render_site(
    rows: list[dict],
    changes: list[dict],
    out_dir: str,
    council_name: str = "גינות העיר",
    base_url: str = "",
    permits_path: str | None = None,
    council_geojson: str | None = None,
    plans_dir: str = "plans",
    external_reviews_path: str = "data/external_reviews.json",
    conservation_path: str = "data/conservation_cases.json",
):
    import glob
    import re as _re
    import shutil

    # Overlay attributed forum claims from the committed data file on copies of
    # the rows (display only; snapshot rows may be stale or carry none).
    rows = merge_forum_deadline_claims([dict(r) for r in rows])

    os.makedirs(out_dir, exist_ok=True)
    from pathlib import Path

    static = Path(__file__).parent / "static"
    shutil.copytree(static, out_dir, dirs_exist_ok=True)
    reviews = {}
    review_pages = {}
    for path in sorted(
        glob.glob(os.path.join(plans_dir, "*", "analysis", "talking_points_*.md"))
    ):
        m = _re.fullmatch(r"talking_points_(\d+-\d+)\.md", os.path.basename(path))
        if m:
            reviews[m.group(1)] = f"reviews/talking_points_{m.group(1)}.html"
            with open(path, encoding="utf-8") as rf:
                review_pages[m.group(1)] = rf.read()
    generated = today_il().isoformat()
    permits = []
    if permits_path:
        try:
            with open(permits_path, encoding="utf-8") as pf:
                permits = json.load(pf).get("requests", [])
        except (FileNotFoundError, json.JSONDecodeError):
            permits = []
    from .mapdata import write_permit_points

    permit_map = write_permit_points(
        permits,
        os.path.join(
            os.path.dirname(permits_path or "data/permit_requests.json"),
            "ginot_hair_parcels.geojson",
        ),
        f"{out_dir}/permit-points.json",
    )
    missing_positions = set(permit_map["missing_location"])
    permits = [
        dict(p, _map_missing=p.get("tik_num") in missing_positions) for p in permits
    ]
    # Public normalized publication metadata only, never permit-file documents.
    publications_path = os.path.join(
        os.path.dirname(permits_path or "data/permit_requests.json"),
        "publications_active.json",
    )
    from .publications import write_projection

    write_projection(publications_path, f"{out_dir}/publications_active.json")
    from . import preview

    sort_rows(rows)  # annotates _open_obj, which the preview card counts
    has_img = preview.render_preview(
        rows,
        council_name,
        generated,
        "data/council_ginot_hair.geojson"
        if os.path.exists("data/council_ginot_hair.geojson")
        else "data/council.geojson",
        f"{out_dir}/og.png",
    )
    with open(f"{out_dir}/style.css", "w", encoding="utf-8") as fh:
        fh.write(_CSS)
    from . import i18n

    evidence_tiks = publication_evidence_tiks(publications_path)
    from . import conservation as _cons

    conservation_cases = _cons.load(conservation_path)
    if _cons.validate(conservation_cases):
        import sys

        print(
            "conservation_cases.json invalid, section omitted: "
            + "; ".join(_cons.validate(conservation_cases)),
            file=sys.stderr,
        )
        conservation_cases = []  # never render an invalid file
    for code in i18n.lang_codes():  # languages come from i18n/strings.json
        index_path = f"{out_dir}/{i18n.page_path(code, 'index.html')}"
        lang_dir = os.path.dirname(index_path)
        os.makedirs(lang_dir, exist_ok=True)
        with open(index_path, "w", encoding="utf-8") as fh:
            fh.write(
                render_index(
                    rows,
                    changes,
                    generated,
                    council_name,
                    permits,
                    base_url=base_url,
                    preview_image=has_img,
                    reviews=reviews,
                    rows_file=f"{lang_dir}/rows.html",
                    permits_file=f"{lang_dir}/permits.html",
                    permits_default_file=f"{lang_dir}/permits-default.html",
                    evidence_tiks=evidence_tiks,
                    lang=code,
                    conservation_cases=conservation_cases,
                )
            )
    if permits_path:
        # Rewrite every run, even with zero requests (#530): an empty list is
        # the correct state, and skipping the write would leave the previous
        # ids published, so the submit worker would keep accepting reviews for
        # requests no longer in the table.
        write_permit_ids(permits, f"{out_dir}/permit-ids.json")
    from . import external_reviews as _er

    external = _er.load(external_reviews_path)
    if _er.validate_entries(external):
        external = []  # never render an invalid file
    if review_pages:
        os.makedirs(f"{out_dir}/reviews", exist_ok=True)
        row_by_number = {r.get("pl_number"): r for r in rows}
        for pl, md_text in review_pages.items():
            row = row_by_number.get(pl, {"pl_number": pl})
            review_image = preview.render_review_preview(
                row, generated, f"{out_dir}/reviews/og_{pl}.png"
            )
            with open(
                f"{out_dir}/reviews/talking_points_{pl}.html", "w", encoding="utf-8"
            ) as fh:
                fh.write(
                    render_review(
                        pl,
                        md_text,
                        generated,
                        council_name,
                        base_url,
                        row.get("pl_name") or "",
                        review_image,
                        _er.render_section(external, pl),
                    )
                )
    for code in i18n.lang_codes():  # languages come from i18n/strings.json
        about_path = f"{out_dir}/{i18n.page_path(code, 'about.html')}"
        os.makedirs(os.path.dirname(about_path), exist_ok=True)
        with open(about_path, "w", encoding="utf-8") as fh:
            fh.write(render_about(generated, council_name, code, base_url=base_url))
        a11y_path = f"{out_dir}/{i18n.page_path(code, 'accessibility.html')}"
        with open(a11y_path, "w", encoding="utf-8") as fh:
            fh.write(
                render_accessibility(generated, council_name, code, base_url=base_url)
            )
    from .page_email import render_email_page

    for code in i18n.lang_codes():  # languages come from i18n/strings.json
        email_path = f"{out_dir}/{i18n.page_path(code, 'email.html')}"
        os.makedirs(os.path.dirname(email_path), exist_ok=True)
        with open(email_path, "w", encoding="utf-8") as fh:
            fh.write(
                render_email_page(
                    rows, generated, council_name, code, base_url=base_url
                )
            )
    with open(f"{out_dir}/sources.html", "w", encoding="utf-8") as fh:
        fh.write(_SOURCES_REDIRECT)
    with open(f"{out_dir}/feed.xml", "w", encoding="utf-8") as fh:
        fh.write(render_feed(changes, generated, council_name, base_url))
    with open(f"{out_dir}/data.json", "w", encoding="utf-8") as fh:
        json.dump(
            {
                "generated": generated,
                "rows": public_project(rows, "rows"),
                "changes": public_project(changes, "changes"),
                "permits": public_project(permits, "permits"),
            },
            fh,
            ensure_ascii=False,
        )
    # Public "open plans" endpoint (owner request 2026-10-21): plans still in
    # the planning process (definition A: station_desc is not "אישור"), with a
    # public flag for an open objection window. sort_rows above already
    # annotated _open_obj for every row.
    open_rows = []
    for r in rows:
        if _is_active(r):
            rr = dict(r)
            rr["in_objection_period"] = bool(r.get("_open_obj"))
            open_rows.append(rr)
    with open(f"{out_dir}/open.json", "w", encoding="utf-8") as fh:
        json.dump(
            {
                "generated": generated,
                "definition": "station_desc != 'אישור' - תכניות שעדיין בתהליך תכנוני",
                "count": len(open_rows),
                "plans": public_project(open_rows, "plans"),
            },
            fh,
            ensure_ascii=False,
        )
    # Versioned read-only contract (#121): api/v1/*.json + schema files
    # (static/api/v1/schema/, copied by the static copytree above).
    from .public_api import write_v1

    write_v1(out_dir, rows, changes, permits, generated)

    # Content-Security-Policy meta on every generated document (GitHub Pages sends no headers)
    from .csp import apply_to_site

    apply_to_site(out_dir)
