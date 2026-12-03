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
from pathlib import Path

import pandas as pd

from itcorr.sources import bdap

ROOT = Path(__file__).resolve().parents[1]
ZIPS = {"Schemi di bilancio": "schemi", "Piano degli indicatori": "indicatori"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--years", type=int, nargs="+", default=list(bdap.YEARS))
    parser.add_argument("--regions", nargs="+", default=list(bdap.REGIONS))
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()

    raw, interim = args.data_dir / "raw" / "bdap", args.data_dir / "interim" / "bdap"
    interim.mkdir(parents=True, exist_ok=True)
    manifest_path = interim / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    for year in args.years:
        frames: dict[str, list[pd.DataFrame]] = {t: [] for t in bdap.TABLES}
        complete = True
        for region in args.regions:
            key = f"{year}/{region}"
            started = time.monotonic()
            try:
                files = {}
                for name, url in bdap.documents(year, region).items():
                    short = ZIPS[name]
                    path = raw / str(year) / f"{region}_{short}.zip"
                    files[short] = bdap.download(url, path)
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
                entry["seconds"] = round(time.monotonic() - started, 1)
            except Exception as exc:  # noqa: BLE001 - recorded in the manifest, run goes on
                complete = False
                entry = {"error": repr(exc)}
            manifest[key] = entry
            manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
            status = entry.get("error") or entry["tables"]["spese"]["municipalities"]
            print(f"{key}: {status}", flush=True)

        # A run over some regions only is kept apart from the whole year's file.
        suffix = "" if set(args.regions) == set(bdap.REGIONS) else "_subset"
        if complete:
            for table, parts in frames.items():
                out = interim / f"{table}_{year}{suffix}.csv.gz"
                pd.concat(parts, ignore_index=True).to_csv(out, index=False)
            print(f"{year}: written", flush=True)
        else:
            print(f"{year}: incomplete, run again to resume", flush=True)


if __name__ == "__main__":
    main()
