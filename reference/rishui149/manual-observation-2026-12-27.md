# Section 149: partial manual observation, 2026-12-27

**Partial only. This does not restore validated coverage or replace either publication snapshot.**

At about 13:29 Jerusalem time on 2026-12-27, the signed-out [official Section 149 iframe](https://jergisrishuimessages.jerusalem.muni.il/Rishui149/Pages/msg149.html) loaded with **In force** checked. The table renders only a portion of its rows at a time, so it was sorted by publication date, newest first, and read with overlapping drag-scroll passes. The rendered table holds 146 row indexes; 134 were captured. Row indexes 40, 41, 74, 75, 76, 77, 78, 94, 95, 113, 114, 115 were skipped between passes and are not recorded here. This is a record of what was visible, not a complete register.

## New rows since the 2026-12-25 read

Four rows carry a publication date of 2026-12-27. No objection cutoff is shown for any of them.

| Case | Neighborhood as listed | Street and number | Publication date | Objection cutoff |
| --- | --- | --- | --- | --- |
| 1982/0072.06 | גבעת הורדים | שד ש"י עגנון 15 | 2026-12-27 | Not shown |
| 1999/0385.05 | רמות | הרב מ.ל. רובין 4 | 2026-12-27 | Not shown |
| 2007/0356.01 | מרכז העיר | יפו 31 | 2026-12-27 | Not shown |
| 2010/0585.01 | בית הכרם | צמח שלמה 14 | 2026-12-27 | Not shown |

## Scope check for the four new rows

Scope is the one the user confirmed on 2026-10-26 (issue #527): the publication's neighborhood label must be one of the seven council neighborhoods - המושבה הגרמנית, המושבה היוונית, רחביה, טלביה, קטמון הישנה, קרית שמואל, ניות - **and** its case number must resolve through the tracker's permit data to a parcel in `data/ginot_hair_parcels.geojson`. `SCOPE_SCHN` in `scripts/vpn/rishui_publish.py` carries the municipal label forms the code matches on, and three of the seven differ in spelling from the council names above: מושבה גרמנית for המושבה הגרמנית, קריית שמואל for קרית שמואל, and נוה שאנן/ניות for ניות; טלביה also has the municipal form טלביה/המוגרבים. Where the two lists disagree, the municipal forms are the ones a scope verdict is decided on.

- 1982/0072.06 (שד ש"י עגנון 15, גבעת הורדים): the tracker's permit data resolves it to parcel 30006/130, which is in the parcel set, but גבעת הורדים is not one of the seven. Out of scope.
- 2007/0356.01 (יפו 31, מרכז העיר): מרכז העיר is not one of the seven. Out of scope, and no parcel lookup is needed to say so.
- 1999/0385.05 (הרב מ.ל. רובין 4, רמות) and 2010/0585.01 (צמח שלמה 14, בית הכרם): רמות and בית הכרם are not among the seven. Out of scope.

None of the four has a permit record in the current `data/permit_requests.json`, which was last regenerated 2026-12-02, so a case-number join cannot place them. The three without a record would reach the scheduled watcher as unresolved rows rather than out-of-scope rows, because the neighborhood test there runs only after the case number resolves to a parcel; their neighborhood labels exclude them regardless.

Parcel-set membership alone says nothing about being in scope: `data/ginot_hair_parcels.geojson` is a cadastral join source (KKL/RGM HelkotCadaster, WGS84, 4,739 parcels) and 2,129 of those parcels lie outside the council boundary polygon.

## Cutoff cells in the captured rows

One cutoff cell in the 134 captured rows carries a date: 2027-01-04 for 2026/0171.00 (שד נוה יעקב 7, נוה יעקב), which is not a tracked neighborhood. Every other captured cutoff cell is empty. No date was inferred from a blank cell.

## Automation state

The scheduled watcher has not completed a validated fetch since 2026-12-05 13:42:41 UTC; the runs after it stopped on the municipal HTTP 403. This observation changed no automation, coverage status, snapshot or data file.

## Captured rows

Row index is the position in the sorted table, newest first, so a missing index marks a row that was not captured.

| Row | Case | Neighborhood as listed | Street and number | Publication date | Objection cutoff |
| --- | --- | --- | --- | --- | --- |
| 0 | 1982/0072.06 | גבעת הורדים | שד ש"י עגנון 15 | 2026-12-27 | Not shown |
| 1 | 1999/0385.05 | רמות | הרב מ.ל. רובין 4 | 2026-12-27 | Not shown |
| 2 | 2007/0356.01 | מרכז העיר | יפו 31 | 2026-12-27 | Not shown |
| 3 | 2010/0585.01 | בית הכרם | צמח שלמה 14 | 2026-12-27 | Not shown |
| 4 | 1991/0617.02 | בית וגן | הרב פרנק 3 | 2026-12-24 | Not shown |
| 5 | 2001/0565.14 | רמות | קויפמן יחזקאל 17 | 2026-12-24 | Not shown |
| 6 | 2016/1130.07 | רמות | גדליה בובליק 9 | 2026-12-24 | Not shown |
| 7 | 2020/0558.04 | קרית היובל | גואטמלה 10 | 2026-12-24 | Not shown |
| 8 | 1971/1029.05 | בית הכרם | הבנאי 32 | 2026-12-22 | Not shown |
| 9 | 1995/0708.19 | רוממה | המ"ג 26 | 2026-12-22 | Not shown |
| 10 | 2009/0378.05 | הר נוף | הרב מנחם מנדל משקלוב 6 | 2026-12-22 | Not shown |
| 11 | 2024/0601.00 | בית ישראל | רייכמן 44 | 2026-12-22 | Not shown |
| 12 | 2025/0020.00 | צור באהר | קיסאן 0 | 2026-12-22 | Not shown |
| 13 | 2026/0489.00 | קריית שמואל | הרב חיים ברלין 2 | 2026-12-22 | Not shown |
| 14 | 1977/0533.06 | קטמון הישנה | רבי מאיר 6 | 2026-12-21 | Not shown |
| 15 | 1981/0655.07 | קרית משה | בן ציון 12 | 2026-12-21 | Not shown |
| 16 | 1998/0475.02 | בית וגן | הפסגה 56 | 2026-12-21 | Not shown |
| 17 | 2003/0304.01 | גאולים - בקעה | ברק בן אבינועם 3 | 2026-12-21 | Not shown |
| 18 | 2017/0152.05 | סנהדריה | ים סוף 32 | 2026-12-21 | Not shown |
| 19 | 2026/0458.00 | פסגת זאב | מזל גדי 4 | 2026-12-21 | Not shown |
| 20 | 2008/0013.04 | רמות | עלית הנוער 16 | 2026-12-20 | Not shown |
| 21 | 2014/0169.02 | נוה יעקב | לאה גולדברג 4 | 2026-12-20 | Not shown |
| 22 | 2026/0003.00 | הגבעה הצרפתית–גבעת שפירא | מבוא פל"ים 11 | 2026-12-20 | Not shown |
| 23 | 1997/0473.07 | טלביה/המוגרבים | קרן היסוד 18 | 2026-12-17 | Not shown |
| 24 | 2017/0372.02 | בית וגן | הרב אליעזר ברגמן 6 | 2026-12-17 | Not shown |
| 25 | 2019/0008.04 | נוה יעקב | מאיר בלבן 3 | 2026-12-17 | Not shown |
| 26 | 2020/0321.04 | קרית משה | שדרות המאירי 18 | 2026-12-17 | Not shown |
| 27 | 2026/0284.01 | קרית היובל | גואטמלה 16 | 2026-12-17 | Not shown |
| 28 | 1994/0765.10 | תל ארזה, עזרת תורה | עזרת תורה 28 | 2026-12-16 | Not shown |
| 29 | 2017/0904.01 | פסגת זאב | יוסף נדבה 57 | 2026-12-16 | Not shown |
| 30 | 2020/0634.02 | נוה יעקב | שד נוה יעקב 89 | 2026-12-16 | Not shown |
| 31 | 2025/0250.00 | גבעת מרדכי | הרב חיים הלר 3 | 2026-12-16 | Not shown |
| 32 | 2025/0277.00 | קרית משה | הרב צבי יהודה 11 | 2026-12-16 | Not shown |
| 33 | 1965/0100.03 | בית וגן | בית וגן 58 | 2026-12-15 | Not shown |
| 34 | 1973/0558.13 | נוה יעקב | מאיר בלבן 19 | 2026-12-15 | Not shown |
| 35 | 2014/0123.21 | רמות | הרואה 20 | 2026-12-15 | Not shown |
| 36 | 2014/0553.02 | רמות | יעקב אלעזר 6 | 2026-12-15 | Not shown |
| 37 | 2017/0348.04 | רמות | צונדק 129 | 2026-12-15 | Not shown |
| 38 | 1969/0107.06 | רמת אשכול | שד לוי אשכול 44 | 2026-12-14 | Not shown |
| 39 | 1971/0766.04 | המושבה היוונית | כט בנובמבר 25 | 2026-12-13 | Not shown |
| 42 | 2008/0035.04 | בית וגן | הרב עוזיאל 103 | 2026-12-13 | Not shown |
| 43 | 2018/0054.08 | רוממה | מנחת יצחק 16 | 2026-12-13 | Not shown |
| 44 | 2023/0232.01 | בית חנינה | מרג' אבן עאמר | 2026-12-13 | Not shown |
| 45 | 2025/0577.00 | רמת אשכול | שד לוי אשכול 14 | 2026-12-13 | Not shown |
| 46 | 1963/0351.05 | קרית משה | בית שערים 5 | 2026-12-10 | Not shown |
| 47 | 1988/0034.02 | תל ארזה, עזרת תורה | עלי הכהן 32 | 2026-12-10 | Not shown |
| 48 | 1979/0765.02 | בוכרים | רחובות הבוכרים 43 | 2026-12-09 | Not shown |
| 49 | 1969/0907.02 | גוננים | יהודה הנשיא 13 | 2026-12-08 | Not shown |
| 50 | 2014/0940.02 | פסגת זאב | יפה שמואל 1 | 2026-12-08 | Not shown |
| 51 | 2026/0171.00 | נוה יעקב | שד נוה יעקב 7 | 2026-12-08 | 2027-01-04 |
| 52 | 2026/0362.00 | גאולה | מלכי ישראל 9 | 2026-12-08 | Not shown |
| 53 | 2001/0570.04 | בית וגן | הרב יצחק ברויאר 1 | 2026-12-07 | Not shown |
| 54 | 2007/0279.10 | נוה יעקב | ויקטור ויוליוס 8 | 2026-12-07 | Not shown |
| 55 | 2026/0474.00 | מרכז העיר | בצלאל 2 | 2026-12-07 | Not shown |
| 56 | 1987/0157.03 | פסגת זאב | הארבעה 50 | 2026-12-06 | Not shown |
| 57 | 2017/0492.02 | רמת שרת | רוזן פנחס 5 | 2026-12-06 | Not shown |
| 58 | 2026/0173.00 | ראס אל עמוד | ואדי קדום 1 | 2026-12-06 | Not shown |
| 59 | 2026/0395.00 | הגבעה הצרפתית–גבעת שפירא | אצ"ל 4 | 2026-12-06 | Not shown |
| 60 | 1971/1171.05 | קרית היובל | עמנואל אולסבנגר 48 | 2026-12-03 | Not shown |
| 61 | 1972/0216.05 | גבעת הורדים | הורקניה 25 | 2026-12-03 | Not shown |
| 62 | 1983/0382.22 | קרית היובל | בורוכוב 3 | 2026-12-03 | Not shown |
| 63 | 1990/0031.03 | תל ארזה, עזרת תורה | חנה 8 | 2026-12-03 | Not shown |
| 64 | 2011/0591.06 | גילה | מבוא בשמת 1,2 | 2026-12-03 | Not shown |
| 65 | 2020/0712.01 | בית וגן | בית וגן 80 | 2026-12-03 | Not shown |
| 66 | 1971/0395.09 | גילה | מבוא שרף 1 | 2026-12-02 | Not shown |
| 67 | 1982/0031.03 | רמות | משעול ההדס 20 | 2026-12-02 | Not shown |
| 68 | 1988/0247.06 | רמות | הרב חזקיה שבתאי 16 | 2026-12-02 | Not shown |
| 69 | 1996/0428.04 | גוננים | חננאל 29 | 2026-12-02 | Not shown |
| 70 | 2019/0599.03 | נוה יעקב | שד נוה יעקב 20 | 2026-12-02 | Not shown |
| 71 | 1959/0507.05 | רוממה | המאסף 11 | 2026-12-01 | Not shown |
| 72 | 1969/0040.01 | בית וגן | הרב עוזיאל 56 | 2026-12-01 | Not shown |
| 73 | 1983/0353.01 | גילה | השליו 412 | 2026-12-01 | Not shown |
| 79 | 2002/0433.03 | חומת שמואל | שאול אביגור 21 23 | 2026-11-29 | Not shown |
| 80 | 2023/0523.02 | רמת שלמה | שד' הרב י. אריה גולדקנופף 26 | 2026-11-29 | Not shown |
| 81 | 2026/0269.02 | רמות | סולם יעקב 8 | 2026-11-29 | Not shown |
| 82 | 2026/0343.00 | בית הכרם | חיים נחמן ביאליק 14 | 2026-11-29 | Not shown |
| 83 | 2026/0389.00 | אזור תעשיה עטרות | היצירה 29 | 2026-11-29 | Not shown |
| 84 | 1959/0601.09 | קרית משה | בית שערים 8 | 2026-11-26 | Not shown |
| 85 | 2016/1018.02 | רמות | בן עטר 5 | 2026-11-26 | Not shown |
| 86 | 1986/0215.07 | הקריות החסידיות | קדושת אהרון 4 | 2026-11-25 | Not shown |
| 87 | 2001/0529.10 | תלפיות תעשיה | האומן 17 | 2026-11-25 | Not shown |
| 88 | 2021/0188.01 | מקור חיים | מקור חיים 12 | 2026-11-25 | Not shown |
| 89 | 2026/0422.00 | נוה שאנן/ניות | ניות 2 | 2026-11-25 | Not shown |
| 90 | 2007/0411.25 | רמות | סולם יעקב 6 | 2026-11-24 | Not shown |
| 91 | 2013/0440.02 | שייך גראח | מוסא סייכ 6 | 2026-11-24 | Not shown |
| 92 | 2016/0400.01 | רמות | צפרירים 17 | 2026-11-24 | Not shown |
| 93 | 2018/0144.01 | רמות | עלית הנוער 13 | 2026-11-24 | Not shown |
| 96 | 1998/0664.09 | רמות | קהילות שו"ם 13 | 2026-11-23 | Not shown |
| 97 | 2020/0199.04 | גוננים | הנוטרים 8 | 2026-11-23 | Not shown |
| 98 | 2026/0429.00 | רמות | משעול הקורנית 23 | 2026-11-23 | Not shown |
| 99 | 1981/0346.06 | בית ישראל | ברוך רפפורט 22 | 2026-11-22 | Not shown |
| 100 | 2016/0099.02 | רמות | טללים 1 | 2026-11-22 | Not shown |
| 101 | 2018/0047.02 | הר נוף | אהרון בראנד 2 | 2026-11-22 | Not shown |
| 102 | 2003/0171.11 | רמות | קרני יהודה 135 | 2026-11-19 | Not shown |
| 103 | 2007/0085.04 | כרם אברהם | עובדיה 9 | 2026-11-19 | Not shown |
| 104 | 2026/0074.00 | נוה יעקב | הרב פניז'ל 5,9 | 2026-11-18 | Not shown |
| 105 | 2024/0566.02 | בית חנינה | אל בארודי סמטה 6 | 2026-11-03 | Not shown |
| 106 | 1979/0736.10 | קרית היובל | לוין שמריהו 3 | 2026-10-29 | Not shown |
| 107 | 1998/0685.07 | הקריות החסידיות | הרב זלמן סורוצקין 53 | 2026-10-26 | Not shown |
| 108 | 2026/0318.00 | בית הכרם | המיסדים 8 | 2026-10-21 | Not shown |
| 109 | 2006/0758.03 | נוה יעקב | מעגלות הרב פרדס 37 | 2026-10-19 | Not shown |
| 110 | 2026/0093.00 | טלביה/המוגרבים | דוד מרכוס 11 | 2026-07-29 | Not shown |
| 111 | 1996/0079.07 | גאולים - בקעה | לוי 14 | 2026-07-22 | Not shown |
| 112 | 2024/0573.00 | בית צפפה | אל ג'מעיה | 2026-07-08 | Not shown |
| 116 | 2015/0204.00 | הר נוף | אהרון בראנד 7 | 2025-12-31 | Not shown |
| 117 | 2017/0473.11 | נוה יעקב | דב בר יקר 3 | 2025-12-28 | Not shown |
| 118 | 2017/0646.04 | רמות | טללים 16 | 2025-12-23 | Not shown |
| 119 | 1970/0106.02 | מרכז העיר | בן יהודה 34 | 2025-11-30 | Not shown |
| 120 | 2025/0341.01 | הגבעה הצרפתית–גבעת שפירא | אצ"ל 16 | 2025-11-04 | Not shown |
| 121 | 2021/0129.02 | נוה יעקב | אבא אחימאיר 10 | 2024-07-24 | Not shown |
| 122 | 2013/0842.01 | בית וגן | הפסגה 10 | 2024-05-22 | Not shown |
| 123 | 2021/0359.01 | רחביה | שדרות מגנס 5 | 2024-05-09 | Not shown |
| 124 | 1996/0155.07 | גוננים | יהודה הנשיא 23 | 2024-01-18 | Not shown |
| 125 | 2017/1049.03 | גילה | הצוף 21 | 2023-10-19 | Not shown |
| 126 | 2017/1049.05 | גילה | הצוף 21 | 2023-08-28 | Not shown |
| 127 | 2003/0123.30 | רמות | יוסף צבי הרץ 35 | 2023-01-24 | Not shown |
| 128 | 2000/0785.03 | קרית היובל | גואטמלה 18 | 2022-09-21 | Not shown |
| 129 | 2022/0280.01 | הר החוצבים | הרטום 0 | 2022-08-01 | Not shown |
| 130 | 1998/0083.01 | בית חנינה | אל ע'רבי סמטה 5 1 | 2022-05-08 | Not shown |
| 131 | 2016/1053.01 | שייך גראח | נבי שועייב 0 | 2022-05-03 | Not shown |
| 132 | 2011/0029.05 | קרית מנחם | הסיפן 2 | 2022-02-23 | Not shown |
| 133 | 2021/0511.00 | ימין משה | טורא 29 | 2021-12-23 | Not shown |
| 134 | 2000/0459.05 | קטמון הישנה | הפלמח 49 | 2021-12-13 | Not shown |
| 135 | 2014/0480.01 | בית חנינה | מחמד אל פאתח | 2021-12-13 | Not shown |
| 136 | 2011/1068.01 | גבעת שאול | גבעת שאול 3 | 2021-11-24 | Not shown |
| 137 | 2020/0188.00 | רמות | קהילות שו"ם 4 | 2020-05-25 | Not shown |
| 138 | 1978/0069.04 | קטמון הישנה | משמר העם 17 | 2019-04-17 | Not shown |
| 139 | 2015/0659.00 | בית הכרם | פרחי חן 7 | 2019-03-06 | Not shown |
| 140 | 2010/0978.00 | נוה יעקב | הרב ש"י זווין 69 | 2019-02-21 | Not shown |
| 141 | 2017/0892.00 | רמת אשכול | רמת הגולן 27 | 2018-01-15 | Not shown |
| 142 | 2014/0377.00 | נוה יעקב | אשר גולאק 405 | 2017-12-13 | Not shown |
| 143 | 1999/0593.01 | תלפיות | שלום יהודה | 2017-08-27 | Not shown |
| 144 | 2016/0329.00 | פסגת זאב | שדרות סיירת דוכיפת 35 | 2017-05-31 | Not shown |
| 145 | 2016/0805.00 | גונן ה | המעפילים 19 | 2016-09-14 | Not shown |
