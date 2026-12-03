"""Download municipal year-end accounts from OpenBDAP and keep the modelling tables.

For each year and region: ask the portal for its two zips, download them in
byte ranges (resumable), and extract the tables in `itcorr.sources.bdap.TABLES`
for municipalities only. Writes, under data/ (git-ignored):

- data/raw/bdap/<year>/<region>_<schemi|indicatori>.zip   the files as served
- data/interim/bdap/<table>_<year>.csv.gz                  every region of a year
- data/interim/bdap/manifest.json                          what was fetched, sizes,
                                                           rows, municipalities, failures

A year's table is written only when all its regions were read, so a partial
year never looks complete (a run over some regions writes `..._subset`); run
the script again to resume.

    python scripts/fetch_bdap.py                      # 2016-2025, every region
    python scripts/fetch_bdap.py --years 2019 --regions Calabria
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from itcorr.sources import bdap

ROOT = Path(__file__).resolve().parents[1]
ZIPS = {"Schemi di bilancio": "schemi", "Piano degli indicatori": "indicatori"}


def fetch(raw: Path, year: int, region: str) -> dict[str, Path]:
    files = {short: raw / str(year) / f"{region}_{short}.zip" for short in ZIPS.values()}
    if all(path.exists() for path in files.values()):  # done before: no need to ask the portal
        return files
    files = {}
    for name, url in bdap.documents(year, region).items():
        files[ZIPS[name]] = bdap.download(url, raw / str(year) / f"{region}_{ZIPS[name]}.zip")
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--years", type=int, nargs="+", default=list(bdap.YEARS))
    parser.add_argument("--regions", nargs="+", default=list(bdap.REGIONS))
    parser.add_argument("--workers", type=int, default=4, help="regions downloaded at once")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()

    raw, interim = args.data_dir / "raw" / "bdap", args.data_dir / "interim" / "bdap"
    interim.mkdir(parents=True, exist_ok=True)
    manifest_path = interim / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    for year in args.years:
        frames: dict[str, list[pd.DataFrame]] = {t: [] for t in bdap.TABLES}
        complete = True
        # Downloads are the slow part (about 100 KB/s a connection through the
        # container's proxy), so a few regions are fetched at once; tables are
        # then read one region at a time.
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            pending = {r: pool.submit(fetch, raw, year, r) for r in args.regions}
        for region in args.regions:
            key = f"{year}/{region}"
            try:
                files = pending[region].result()
                entry = {"bytes": {k: p.stat().st_size for k, p in files.items()}, "tables": {}}
                for table in bdap.TABLES:
                    source = files["indicatori" if table == "indicatori" else "schemi"]
                    frame = bdap.read_table(source, year, table)
                    frame.insert(2, "region_portal", region)
                    frames[table].append(frame)
                    entry["tables"][table] = {
                        "rows": len(frame),
                        "municipalities": int(frame["istat_code"].nunique()),
                    }
            except Exception as exc:  # noqa: BLE001 - recorded in the manifest, run goes on
                complete = False
                entry = {"error": repr(exc)}
            manifest[key] = entry
            manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
            status = entry.get("error") or entry["tables"]["spese"]["municipalities"]
            print(f"{key}: {status}", flush=True)
        print(f"{year}: {time.monotonic() - started:.0f} s", flush=True)

        # A run over some regions only is kept apart from the whole year's file.
        suffix = "" if set(args.regions) == set(bdap.REGIONS) else "_subset"
        if complete:
            for table, parts in frames.items():
                out = interim / f"{table}_{year}{suffix}.csv.gz"
                pd.concat(parts, ignore_index=True).to_csv(out, index=False)
            print(f"{year}: written", flush=True)
        else:
            print(f"{year}: incomplete, run again to resume", flush=True)


def summary(manifest: dict) -> str:
    """Municipalities per year in the spending table, as docs/DATA.md quotes them."""
    years: dict[str, dict[str, int]] = {}
    for key, entry in manifest.items():
        year, region = key.split("/", 1)
        if "tables" in entry:
            years.setdefault(year, {})[region] = entry["tables"]["spese"]["municipalities"]
    lines = [
        f"{y}: {sum(r.values())} municipalities in {len(r)} regions"
        for y, r in sorted(years.items())
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
    print(summary(json.loads((ROOT / "data/interim/bdap/manifest.json").read_text())))
