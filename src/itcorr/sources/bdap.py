"""Municipal year-end accounts from OpenBDAP (MEF, Ragioneria Generale dello Stato).

The source Iezzi and Pauselli (2025) use: the harmonised year-end accounts
(*rendiconto*, d.lgs. 118/2011) that every municipality files with BDAP.

What was verified on 2026-12-03, by requesting the endpoints below:

- The open-data catalogue (bdap-opendata.rgs.mef.gov.it) was down: its pages
  answered HTTP 500 and its CKAN API "connection refused" from its own
  database. A public issue (dataciviclab/bilancio-pubblico #25) reports it
  offline since 2026-09-03. Not used.
- The OpenBDAP portal's local-finance page lists bulk files instead:
  `/fet/GetDocuments?type=Rendiconto&year=Y&country=<region>` answers a JSON
  list of two zips per region and year, "Schemi di bilancio" (the accounts)
  and "Piano degli indicatori" (the 55 synthetic indicators). Years 2016 to
  2025 answered; 2015 did not.
- Calabria 2019: the accounts zip is 16.8 MB with 96 files (CSV tables and
  PDF layouts); the indicators zip 3.8 MB with 16. Downloads of the accounts
  zip were reset after about 11 seconds every time, through the development
  container's proxy; HTTP range requests of 2 MB worked, with a few retries.
  `download` therefore fetches in ranges and resumes.
- CSVs are semicolon-separated, quoted, one row per entity and item. Most
  were UTF-8 with a byte-order mark; the indicators file was cp1252, so
  `read_table` tries both.
- Every row names its entity type; municipalities are `ELCOMU`. The ISTAT
  code is the three-digit province code followed by the three-digit
  municipality code: for all 404 Calabrian municipalities in 2019 it matched
  ISTAT's current list (five names differed by accents or spelling only).
  Whether this holds across the Sardinian province reforms is not checked yet.
- Licence: not found on the portal's pages without their script. Data is
  therefore not committed; the test fixture is made up in the real layout.
"""

from __future__ import annotations

import http.client
import io
import json
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

BASE = "https://openbdap.rgs.mef.gov.it"
USER_AGENT = "itcorr research (github.com/emanuelefrancescorestivo/econproject)"
YEARS = range(2016, 2026)

# The portal's own region values (its drop-down), not ISTAT's names.
REGIONS = (
    "Abruzzo", "Basilicata", "Calabria", "Campania", "EMILIA-ROMAGNA",
    "Friuli-Venezia Giulia", "Lazio", "Liguria", "Lombardia", "Marche", "Molise",
    "Piemonte", "Puglia", "Sardegna", "Sicilia", "Toscana",
    "TRENTINO-ALTO ADIGE_SUDTIROL", "Umbria", "VALLE D_AOSTA_VALLEE D_AOSTE", "Veneto",
)  # fmt: skip

# Tables kept for modelling, by the name a member has after its "<year>_" prefix.
# Chosen: spending by mission, programme and title (the paper's detailed
# budget lines), revenue by title and type (collection efficiency, as in Iezzi
# and Pauselli), current and capital commitments by economic nature, and the
# synthetic indicators. The other 40-odd tables (balance sheet, funds, ...) can
# be added by name.
TABLES = {
    "spese": "Rendiconto SDB Spese",
    "entrate": "Rendiconto SDB Entrate",
    "spese_correnti_macro": "Rendiconto SDB Allegato e Spese Correnti per Macroaggregato - Impegni",
    "spese_capitale_macro": (
        "Rendiconto SDB Allegato e Spese in Conto Capitale per Macroaggregato - Impegni"
    ),
    "indicatori": "Rendiconto PDI Sintetici Allegato 2-a",
}
MUNICIPALITY = "ELCOMU"

# Columns that describe rather than measure; every other column is an amount.
_TEXT_PREFIXES = (
    "Esercizio", "Codice", "Cod ", "Desc", "Descrizione", "Denominazione", "CF ",
    "Data", "Definizione",
)  # fmt: skip


def documents_url(year: int, region: str, kind: str = "Rendiconto") -> str:
    query = urllib.parse.urlencode({"type": kind, "year": year, "country": region})
    return f"{BASE}/fet/GetDocuments?{query}"


def _get(url: str, headers: dict[str, str] | None = None, timeout: float = 120.0):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urllib.request.urlopen(request, timeout=timeout)


def _retrying(call, retries: int):
    """Run `call` until it returns, on resets and short reads.

    The server sometimes sends nothing for 11 s, and the container's proxy then
    closes the tunnel: wait longer each time, up to a minute.
    """
    for attempt in range(retries):
        try:
            return call()
        except (OSError, http.client.HTTPException):
            if attempt == retries - 1:
                raise
            time.sleep(min(2**attempt, 60))
    raise AssertionError("unreachable")


def documents(year: int, region: str, retries: int = 10) -> dict[str, str]:
    """{"Schemi di bilancio": absolute url, "Piano degli indicatori": absolute url}."""

    def ask():
        with _get(documents_url(year, region)) as response:
            return json.loads(response.read().decode("utf-8"))

    items = _retrying(ask, retries)
    return {item["Name"]: BASE + urllib.parse.quote(item["Url"]) for item in items}


def download(url: str, path: str | Path, chunk: int = 2 * 1024 * 1024, retries: int = 10) -> Path:
    """Fetch `url` to `path` in byte ranges, resuming a `.part` file; skip if done."""
    path = Path(path)
    if path.exists():
        return path
    part = path.with_suffix(path.suffix + ".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    total = None
    while True:
        done = part.stat().st_size if part.exists() else 0
        if total is not None and done >= total:
            break

        def chunk_from(start=done):
            with _get(url, {"Range": f"bytes={start}-{start + chunk - 1}"}) as response:
                if response.status != 206:
                    raise OSError(f"expected a partial answer, got HTTP {response.status}")
                return int(response.headers["Content-Range"].rsplit("/", 1)[1]), response.read()

        total, body = _retrying(chunk_from, retries)
        with part.open("ab") as out:
            out.write(body)
    part.rename(path)
    return path


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def member(names: list[str], year: int, table: str) -> str:
    """The zip member holding `table` for `year`; the "_" after the stem keeps
    "Spese" apart from "Spese Riepilogo Missioni"."""
    prefix = f"{year}_{TABLES.get(table, table)}_"
    found = [n for n in names if n.startswith(prefix) and n.lower().endswith(".csv")]
    if len(found) != 1:
        raise KeyError(f"{len(found)} members match {prefix!r}")
    return found[0]


def read_table(source: str | Path | bytes, year: int, table: str, entity: str = MUNICIPALITY):
    """One table of a zip as a frame: rows of `entity` only, amounts as numbers,
    and `istat_code` from the province and municipality codes."""
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        text = _decode(archive.read(member(archive.namelist(), year, table)))
    frame = pd.read_csv(io.StringIO(text), sep=";", dtype=str, keep_default_na=False)
    frame.columns = [c.strip() for c in frame.columns]
    # Rows end with a ";", which pandas reads as one more, empty column.
    frame = frame.loc[:, [c for c in frame.columns if c and not c.startswith("Unnamed")]]
    frame = frame[frame["Codice Tipologia Soggetto"] == entity].copy()
    for column in frame.columns:
        if not column.startswith(_TEXT_PREFIXES):
            frame[column] = pd.to_numeric(frame[column].str.strip(), errors="coerce")
    frame.insert(
        0,
        "istat_code",
        frame["Codice Provincia"].str.zfill(3) + frame["Codice Comune"].str.zfill(3),
    )
    frame.insert(1, "year", year)
    return frame.reset_index(drop=True)


def harmonise_codes(frame: pd.DataFrame, istat: pd.DataFrame) -> pd.DataFrame:
    """Replace ISTAT codes that ISTAT's current list does not know.

    Found on the full panel (AUDIT 13): every Sardinian municipality carries the
    pre-reform province codes 112 to 119, so province + municipality code is
    not an ISTAT code there. Such a row is matched by its name within its
    region (OpenBDAP's region code is ISTAT's); a name unique in the region
    gets that region's code, anything else keeps its code and `code_matched`
    False. Rows whose code ISTAT knows are left alone.
    """
    from itcorr.sources.istat import normalise

    known = set(istat["istat_code"])
    names = istat.assign(key=istat["name_it"].map(normalise) + "|" + istat["region_code"])
    unique = names.drop_duplicates("key", keep=False).set_index("key")["istat_code"]
    out = frame.copy()
    region = out["Codice Regione"].astype(str).str.zfill(2)
    stale = ~out["istat_code"].isin(known)
    keys = out.loc[stale, "Descrizione Comune"].map(normalise) + "|" + region[stale]
    found = keys.map(unique)
    out.loc[found.dropna().index, "istat_code"] = found.dropna()
    out["code_matched"] = out["istat_code"].isin(known)
    return out
