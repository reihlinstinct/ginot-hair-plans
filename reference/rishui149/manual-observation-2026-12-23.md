# Section 149: partial manual observation, 2026-12-23

**Partial only. This does not restore validated coverage or replace either publication snapshot.**

At about 08:55 Jerusalem time, the signed-out [municipal Section 149 page](https://www.jerusalem.muni.il/he/residents/planningandbuilding/licensingconstruction/activepublications/) displayed 14 dated rows in its embedded active-publications table. Seven visible rows had publication dates from December 5 through December 23. No objection cutoff was displayed for those seven. This is a record of the visible results, not a complete register.

| Case | Address/area shown | Publication date | Objection cutoff |
| --- | --- | --- | --- |
| 1969/0907.02 | גוננים יהודה הנשיא 13 | 2026-12-08 | Not shown |
| 1963/0351.05 | קרית משה בית שערים 5 | 2026-12-10 | Not shown |
| 1971/0766.04 | המושבה היוונית כט בנובמבר 25 | 2026-12-13 | Not shown |
| 1969/0107.06 | רמת אשכול שד לוי אשכול 44 | 2026-12-14 | Not shown |
| 1965/0100.03 | בית וגן בית וגן 58 | 2026-12-15 | Not shown |
| 1973/0558.13 | נוה יעקב מאיר בלבן 19 | 2026-12-15 | Not shown |
| 1971/1029.05 | בית הכרם הבנאי 32 | 2026-12-22 | Not shown |

## Ginot HaIr case

Case 1971/0766.04 (Kaf-Tet BeNovember 25, Greek Colony) resolves to block 30009, parcel 56 in the repository permit data, and that parcel is included in the tracker’s Ginot HaIr parcel set. The [official case process record](https://ykpubdata.jerusalem.muni.il/#/Details?TikNum=1971/0766.04&SystemCode=26400046&Page=ProcessInfo) records actual Section 149 publication beginning on 2026-12-13. It lists 2027-01-19 as a planned publication-completion date, **not an objection deadline**. No notice with an exact cutoff or extension was found in the accessible [optical archive listing](https://ykpubdata.jerusalem.muni.il/#/Details?TikNum=1971/0766.04&SystemCode=26400046&Page=ArchivInfo). The actual cutoff remains unverified.

## Coverage limits

One search using 2026-12-05 to 2026-12-23 with the in-force checkbox off and no location filter returned no items, despite the seven in-range rows visible with the default filter. This does not establish that no notices were published, does not verify expired notices, and does not close the gap from December 6 onward. The [scheduled watcher summary](https://github.com/reihlinstinct/ginot-hair-plans/actions/runs/51051852519/job/157626549021#step:4:1) still lists 2026-12-05 13:42:41 UTC as the last validated automated fetch. No automation, coverage status, or publication snapshots were changed.

## December 25 supplemental read

At about 13:57 Jerusalem time, the [official Section 149 iframe](https://jergisrishuimessages.jerusalem.muni.il/Rishui149/Pages/msg149.html) loaded with **In force** checked. The table only renders a portion of its rows at a time. Sorting by publication date, newest first, and taking overlapping readings while scrolling reached continuously indexed rows 0 through 60 without conflicts. This yielded 56 rows dated December 6 through December 24; the next row was dated December 3. Four rows show December 24. No December 5 or December 25 row appeared in this view. This is an active-list observation, not evidence about notices that are no longer listed or a complete historical backfill. The smaller December 23 observation above describes only the rows then examined.

The [December 25 scheduled run](https://github.com/reihlinstinct/ginot-hair-plans/actions/runs/51779921746) stopped on the municipal HTTP 403 after the VPN connected. The [December 5 successful watch job](https://github.com/reihlinstinct/ginot-hair-plans/actions/runs/47526387677/job/145693755458) was the last validated automated fetch (13:42:41 UTC). Its fetch logged 135 active notices citywide and 10 in tracked neighborhoods, and the diff logged no new in-polygon notices and no unresolved notice candidates. Twenty scheduled runs after that read failed through December 25. None of the 56 manually observed case/date pairs was in the current canonical active snapshot at the time of comparison. Neither the canonical snapshots nor the workflow or coverage state was changed by this observation.

Exact case-number joins to `data/permit_requests.json` and parcel membership checks in `data/ginot_hair_parcels.geojson` confirmed three of the 56 cases. This join does not establish that the other 53 are outside the boundary. No objection cutoff was shown for any of the three:

| Case | Address as listed | Iframe publication date | Tracked parcel |
| --- | --- | --- | --- |
| 1997/0473.07 | קרן היסוד 18, טלביה/המוגרבים | 2026-12-17 | 30027/50 |
| 1971/0766.04 | כט בנובמבר 25, המושבה היוונית | 2026-12-13 | 30009/56 |
| 1969/0907.02 | יהודה הנשיא 13, גוננים | 2026-12-08 | 30171/91 |

For 1997/0473.07, the December 5 job listed a November 10 publication date for the same case. The December 17 value is what the city iframe shows now; this does not establish why it changed or whether a statutory period restarted. For 1969/0907.02, the existing permit record lists a December 7 publication start; the iframe column and permit process field are kept separate. No dates were inferred from blank cutoff cells.

Only one of the 56 cutoff cells contained a date, 2027-01-04 for 2026/0171.00, listed in Neve Yaakov and not matched to the Ginot HaIr permit records. The date is transcribed from the municipal column, not extrapolated.

### Observed citywide case/date pairs

| Case | Publication date shown | Objection cutoff shown |
| --- | --- | --- |
| 1991/0617.02 | 2026-12-24 | Not shown |
| 2001/0565.14 | 2026-12-24 | Not shown |
| 2016/1130.07 | 2026-12-24 | Not shown |
| 2020/0558.04 | 2026-12-24 | Not shown |
| 1971/1029.05 | 2026-12-22 | Not shown |
| 1995/0708.19 | 2026-12-22 | Not shown |
| 2009/0378.05 | 2026-12-22 | Not shown |
| 2024/0601.00 | 2026-12-22 | Not shown |
| 2025/0020.00 | 2026-12-22 | Not shown |
| 2026/0489.00 | 2026-12-22 | Not shown |
| 1977/0533.06 | 2026-12-21 | Not shown |
| 1981/0655.07 | 2026-12-21 | Not shown |
| 1998/0475.02 | 2026-12-21 | Not shown |
| 2003/0304.01 | 2026-12-21 | Not shown |
| 2017/0152.05 | 2026-12-21 | Not shown |
| 2026/0458.00 | 2026-12-21 | Not shown |
| 2008/0013.04 | 2026-12-20 | Not shown |
| 2014/0169.02 | 2026-12-20 | Not shown |
| 2026/0003.00 | 2026-12-20 | Not shown |
| 1997/0473.07 | 2026-12-17 | Not shown |
| 2017/0372.02 | 2026-12-17 | Not shown |
| 2019/0008.04 | 2026-12-17 | Not shown |
| 2020/0321.04 | 2026-12-17 | Not shown |
| 2026/0284.01 | 2026-12-17 | Not shown |
| 1994/0765.10 | 2026-12-16 | Not shown |
| 2017/0904.01 | 2026-12-16 | Not shown |
| 2020/0634.02 | 2026-12-16 | Not shown |
| 2025/0250.00 | 2026-12-16 | Not shown |
| 2025/0277.00 | 2026-12-16 | Not shown |
| 1965/0100.03 | 2026-12-15 | Not shown |
| 1973/0558.13 | 2026-12-15 | Not shown |
| 2014/0123.21 | 2026-12-15 | Not shown |
| 2014/0553.02 | 2026-12-15 | Not shown |
| 2017/0348.04 | 2026-12-15 | Not shown |
| 1969/0107.06 | 2026-12-14 | Not shown |
| 1971/0766.04 | 2026-12-13 | Not shown |
| 1992/0779.03 | 2026-12-13 | Not shown |
| 2005/0624.05 | 2026-12-13 | Not shown |
| 2008/0035.04 | 2026-12-13 | Not shown |
| 2018/0054.08 | 2026-12-13 | Not shown |
| 2023/0232.01 | 2026-12-13 | Not shown |
| 2025/0577.00 | 2026-12-13 | Not shown |
| 1963/0351.05 | 2026-12-10 | Not shown |
| 1988/0034.02 | 2026-12-10 | Not shown |
| 1979/0765.02 | 2026-12-09 | Not shown |
| 1969/0907.02 | 2026-12-08 | Not shown |
| 2014/0940.02 | 2026-12-08 | Not shown |
| 2026/0171.00 | 2026-12-08 | 2027-01-04 |
| 2026/0362.00 | 2026-12-08 | Not shown |
| 2001/0570.04 | 2026-12-07 | Not shown |
| 2007/0279.10 | 2026-12-07 | Not shown |
| 2026/0474.00 | 2026-12-07 | Not shown |
| 1987/0157.03 | 2026-12-06 | Not shown |
| 2017/0492.02 | 2026-12-06 | Not shown |
| 2026/0173.00 | 2026-12-06 | Not shown |
| 2026/0395.00 | 2026-12-06 | Not shown |
