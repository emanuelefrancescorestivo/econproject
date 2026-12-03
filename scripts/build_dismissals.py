"""Municipal councils dismissed for mafia infiltration (art. 143 TUEL), 2016-2025.

Source: the Interior Minister's yearly reports to Parliament on the
commissions that run dismissed councils. Each report lists the year's
dismissals with the date of the presidential decree (DPR) and states how many
there were. This script downloads the reports, reads the lists, applies the
corrections below (each with its evidence), attaches ISTAT codes, and refuses
to write anything unless every year's count equals the count the report
states.

Formats, as read on 2026-12-03:
- 2018-2025: a table "REGIONE PROVINCIA ENTE POPOL. D.P.R." (2019's also lists
  two health authorities, A.S.P., which are not councils and are dropped);
- 2017: a sentence per region, "Canolo (RC), D.P.R. 5 maggio 2017; ...";
- 2016: the 2015-2016 report's sentence is in a font pypdf cannot decode, so
  2016 comes from the running-commissions tables of the 2015-2016 and 2017
  reports (rows "Corleone (PA) 11.286 12/08/16"), keeping decrees dated 2016.

Writes data/labels/dismissals_art143_2016_2025.csv (committed: facts from
public reports, a few kilobytes). Needs pypdf (`pip install -e ".[labels]"`).

    python scripts/build_dismissals.py
"""

from __future__ import annotations

import io
import re
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd
import pypdf

from itcorr.sources.istat import ISTAT_LIST_URL, load_municipalities, normalise

ROOT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "itcorr research (github.com/emanuelefrancescorestivo/econproject)"}
DAIT = "https://dait.interno.gov.it/documenti/"
INTERNO = "https://www.interno.gov.it/sites/default/files/"
REL = "attivita_commissioni_gestione_straordinaria_-_relazione_del_ministro_anno_"
REL_1516 = "relazione_ministro_attivita_commissioni_gestione_straordinaria_anni_2015-2016.pdf"
REPORTS = {
    "2015-2016": DAIT + REL_1516,
    2017: INTERNO + REL + "2017.pdf",
    2018: DAIT + REL + "2018.pdf",
    2019: DAIT + REL + "2019.pdf",
    2020: DAIT + REL + "2020.pdf",
    2021: DAIT + REL + "2021.pdf",
    2022: DAIT + REL + "2022.pdf",
    2023: INTERNO + "2024-08/relazione_al_parlamento_anno_2023.pdf",
    2024: INTERNO + "2025-07/pdf_relazione_al_parlamento_2024_1.pdf",
    2025: INTERNO + "2026-08/relazione_enti_sciolti_per_mafia_anno_2025.pdf",
}  # fmt: skip

# Councils dismissed in each year, as each report states it in words.
STATED = {
    2016: 8, 2017: 21, 2018: 23, 2019: 19, 2020: 11,
    2021: 14, 2022: 11, 2023: 9, 2024: 8, 2025: 10,
}  # fmt: skip

# (name as printed, year) -> fix, with the evidence for it.
CORRECTIONS = {
    ("Lamezia Terme", 2017): {
        "prov": "CZ"
    },  # no abbreviation in the 2017 sentence; CZ in the tables
    ("Cassano all’Ionio", 2017): {"prov": "CS"},  # same
    ("Borgetto", 2017): {
        "prov": "PA"
    },  # printed "(PR)"; Borgetto is in Palermo, listed under Sicily
    ("Tropea", 2016): {"prov": "VV"},  # "(RC)" in the 2015-2016 table, "(VV)" in 2017's
}
# Spellings in the reports that differ from ISTAT's name for the same place.
ALIASES = {"Mojo Alcantara": "Moio Alcantara"}  # 2023 table; ISTAT 083053 "Moio Alcantara"
# Disagreements kept as notes, not fixed: the 2017 sentence and the 2019 table
# give Isola di Capo Rizzuto 24/11/2017, the 2017 and 2018 tables 14/11/2017.
NOTES = {"Isola di Capo Rizzuto": "decree dated 24/11/2017 in two reports, 14/11/2017 in two"}

_MONTH_NAMES = (
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
)  # fmt: skip
MONTHS = {m: i + 1 for i, m in enumerate(_MONTH_NAMES)}
REGIONS = (
    r"(Abruzzo|Basilicata|Calabria|Campania|Emilia[- ]Romagna|Friuli[- ]Venezia Giulia|Lazio|"
    r"Liguria|Lombardia|Marche|Molise|Piemonte|Puglia|Sardegna|Sicilia|Toscana|"
    r"Trentino[- ]Alto Adige|Umbria|Valle [Dd].Aosta|Veneto)"
)


def text_of(url: str) -> str:
    request = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(request, timeout=300) as response:
        reader = pypdf.PdfReader(io.BytesIO(response.read()))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _date(text: str) -> date:
    day, month, year = text.split("/")
    return date(int(year) if len(year) == 4 else 2000 + int(year), int(month), int(day))


def from_table(text: str, year: int) -> list[dict]:
    """2018-2025: the first table after "REGIONE PROVINCIA", up to the next one."""
    start = text.index("REGIONE PROVINCIA")
    end = text.find("PROVINCIA ENTE POP", start + 20)
    block = text[start : end if end > 0 else start + 4000]
    block = re.sub(r"\s+", " ", re.sub(r"=====PAGE=====", " ", block))
    rows = re.findall(
        REGIONS + r" (.+?) (\d{1,3}(?:\.\d{3})*) (\d{2}/\d{2}/(?:\d{4}|\d{2}))", block
    )
    out = []
    for region, place, _, when in rows:
        if "A.S.P." in place:  # health authorities, not councils
            continue
        out.append({"region": region, "place": place, "dpr_date": _date(when), "year": year})
    return out


def from_sentences(text: str, year: int) -> list[dict]:
    """2017: "Name (XX), D.P.R. d mese yyyy;" items after the year's statement."""
    start = text.index(f"Nel corso dell’anno {year} sono stati sciolti")
    block = text[start : start + 3000].replace("=====PAGE=====", " ")
    block = re.sub(r"\s+", " ", block)
    block = re.sub(r"DIPARTIMENTO PER GLI AFFARI INTERNI E TERRITORIALI \d+ ", "", block)
    items = re.findall(
        r"(?:: |; )([A-ZÀ-Ý][^;:()]+?)(?: \(([A-Z]{2})\))?, D\.P\.R\. (\d{1,2}) (\w+) " + str(year),
        block,
    )
    return [
        {
            "name": n.strip(),
            "prov": p or None,
            "dpr_date": date(year, MONTHS[m], int(d)),
            "year": year,
        }
        for n, p, d, m in items
    ]


def from_running_tables(texts: list[str], year: int) -> list[dict]:
    """2016: rows "Name (XX) pop dd/mm/yy" of the running-commissions tables."""
    seen: dict[str, dict] = {}
    pattern = r"\d+\.\s+([A-ZÀ-Ý][^()\n]+?)\s+\(([A-Z]{2})\)\s+[\d.]+\s+(\d{2}/\d{2}/(\d{2}))"
    for text in texts:
        for name, prov, when, yy in re.findall(pattern, text):
            if 2000 + int(yy) == year:
                seen.setdefault(
                    name.strip(),
                    {"name": name.strip(), "prov": prov, "dpr_date": _date(when), "year": year},
                )
    return list(seen.values())


def attach_istat(rows: list[dict], istat: pd.DataFrame) -> pd.DataFrame:
    """ISTAT code by name within the province (2016-2017) or within the region,
    trying each split of "Province Name" (2018-2025)."""
    by_prov = {
        (normalise(n), p): c
        for n, p, c in zip(istat.name_it, istat.prov, istat.istat_code, strict=True)
    }
    region_of = dict(zip(istat.prov, istat.region, strict=False))
    by_region: dict[tuple[str, str], list[str]] = {}
    for n, r, c in zip(istat.name_it, istat.region, istat.istat_code, strict=True):
        by_region.setdefault((normalise(n), normalise(r)[:6]), []).append(c)
    out = []
    for row in rows:
        fix = CORRECTIONS.get((row.get("name"), row["year"]), {})
        row = {**row, **fix}
        if "place" in row:  # "Province Name": find the split whose tail is a municipality
            words, region = row["place"].split(), normalise(row["region"])[:6]
            for k in range(1, len(words)):
                tail = " ".join(words[k:])
                hits = by_region.get((normalise(ALIASES.get(tail, tail)), region), [])
                if len(hits) == 1:
                    row.update(
                        name=" ".join(words[k:]), province=" ".join(words[:k]), istat_code=hits[0]
                    )
                    break
            else:
                raise ValueError(f"no unique municipality in {row['place']!r} ({row['region']})")
        else:
            code = by_prov.get((normalise(row["name"]), row["prov"]))
            if code is None:
                raise ValueError(f"{row['name']} ({row['prov']}) not in ISTAT's list")
            row.update(istat_code=code, region=region_of[row["prov"]])
        row["note"] = NOTES.get(row["name"], "")
        out.append(row)
    return pd.DataFrame(out)


def main() -> None:
    texts = {key: text_of(url) for key, url in REPORTS.items()}
    rows = from_running_tables([texts["2015-2016"], texts[2017]], 2016)
    rows += from_sentences(texts[2017], 2017)
    for year in range(2018, 2026):
        rows += from_table(texts[year], year)

    istat_path = ROOT / "data" / "raw" / "istat" / "Elenco-comuni-italiani.csv"
    if not istat_path.exists():
        istat_path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(ISTAT_LIST_URL, headers=UA)) as r:
            istat_path.write_bytes(r.read())
    istat = load_municipalities(istat_path)
    frame = attach_istat(rows, istat)
    # One spelling of each region, ISTAT's, whatever the report printed.
    frame["region"] = frame["istat_code"].map(
        dict(zip(istat.istat_code, istat.region, strict=True))
    )

    counts = frame.groupby("year").size().to_dict()
    if counts != STATED:
        raise SystemExit(f"counts differ from the reports: read {counts}, stated {STATED}")
    frame["source"] = frame["year"].map(lambda y: REPORTS["2015-2016" if y == 2016 else y])
    columns = ["istat_code", "name", "region", "dpr_date", "year", "note", "source"]
    out = ROOT / "data" / "labels" / "dismissals_art143_2016_2025.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.sort_values(["dpr_date", "istat_code"])[columns].to_csv(out, index=False)
    print(f"wrote {out}: {len(frame)} dismissals, {frame.istat_code.nunique()} municipalities")
    print(frame.groupby("year").size().to_string())


if __name__ == "__main__":
    main()
