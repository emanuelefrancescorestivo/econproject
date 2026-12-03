"""Build the municipality-year feature panel from the extracted OpenBDAP tables.

Reads data/interim/bdap/<table>_<year>.csv.gz (scripts/fetch_bdap.py) and writes
data/processed/panel_bdap.csv.gz: one row per municipality-year with accounts,
the features of `itcorr.features`, plus region and province from the ISTAT code.
Not committed (OpenBDAP's licence was not found).

    python scripts/build_panel.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from itcorr import features
from itcorr.features import KEY
from itcorr.sources import bdap
from itcorr.sources.istat import load_municipalities

ROOT = Path(__file__).resolve().parents[1]
INTERIM = ROOT / "data" / "interim" / "bdap"
CODES = {
    "istat_code": str,
    "Codice Regione": str,
    "Codice Missione Arconet": str,
    "Codice Programma Arconet": str,
    "Codice Titolo Spese Arconet": str,
    "Codice Titolo Entrata Arconet": str,
    "Cod Tipologia Entrata Arconet": str,
    "Codice Tipologia Indicatore Sintetico 2)a": str,
    "Codice Indicatore Sintetico 2)a": str,
}


NAMES = ["Codice Regione", "Descrizione Comune"]  # to repair stale codes (AUDIT 13)


def read(table: str, year: int, columns: list[str], istat: pd.DataFrame) -> pd.DataFrame:
    path = INTERIM / f"{table}_{year}.csv.gz"
    columns = columns + NAMES
    frame = pd.read_csv(path, usecols=columns, dtype={c: CODES[c] for c in columns if c in CODES})
    return bdap.harmonise_codes(frame, istat)


def main() -> None:
    istat = load_municipalities(ROOT / "data" / "raw" / "istat" / "Elenco-comuni-italiani.csv")
    parts, unmatched = [], 0
    for year in bdap.YEARS:
        spese = read(
            "spese", year,
            ["istat_code", "year", "Codice Missione Arconet", "Codice Programma Arconet",
             "Codice Titolo Spese Arconet", "Impegni"],
            istat,
        )  # fmt: skip
        entrate = read(
            "entrate", year,
            ["istat_code", "year", "Codice Titolo Entrata Arconet", "Cod Tipologia Entrata Arconet",
             "Accert. in CC", "Riscos. in CC"],
            istat,
        )  # fmt: skip
        ind = read(
            "indicatori", year,
            ["istat_code", "year", "Codice Tipologia Indicatore Sintetico 2)a",
             "Codice Indicatore Sintetico 2)a", "Indicatore Tutte Le Missioni"],
            istat,
        )  # fmt: skip
        unmatched += spese.loc[~spese["code_matched"], "istat_code"].nunique()
        part = features.panel(spese, entrate, ind)
        parts.append(part)
        print(f"{year}: {len(part)} municipality-years, {part.shape[1]} features", flush=True)

    panel = pd.concat(parts).sort_index().reset_index()
    regions = dict(zip(istat.istat_code, istat.region, strict=True))
    place = pd.DataFrame(
        {"region": panel["istat_code"].map(regions), "province": panel["istat_code"].str[:3]}
    )
    panel = pd.concat([panel[["istat_code", "year"]], place, panel.drop(columns=KEY)], axis=1)
    unknown = panel["region"].isna().sum()
    out = ROOT / "data" / "processed" / "panel_bdap.csv.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    panel.to_csv(out, index=False)
    print(f"wrote {out}: {len(panel)} rows, {panel.shape[1] - 4} features")
    print(f"rows whose code ISTAT's current list does not know, after repair: {unknown}")
    print(f"municipality-years left unmatched (summed over years): {unmatched}")


if __name__ == "__main__":
    main()
