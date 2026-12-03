"""Warm-up replication: predict mafia dismissals from municipal accounts.

ROADMAP step 2. The design of Iezzi and Pauselli (2025) and Campedelli et al.
(2024), the label public, evaluated three ways, to measure what their
evaluations leave out (docs/LITERATURE.md):

- "row": municipality-years split at random (Campedelli et al.'s split);
- "group": no municipality in both training and test;
- "temporal": train on earlier years, test on 2021, 2022, 2023 and 2024.

Target: this year's accounts, a dismissal decree next year
(`labels.dismissal_targets`). Features: `itcorr.features` (501 columns).
Benchmarks: a logit on region dummies alone and one on province dummies alone,
with the same splits, to show how much is "where". Within-region AUC for the
four regions with most dismissals, from the group split.

The grid is 2 cells (depth 3 or 6), inner 3 folds, 2 seeds: the question here is
the evaluation, not the tuning; the paper's 288-cell grid is for the main model.

Writes docs/results/warmup_dismissals.md; every number in it comes from this run.

    python scripts/warmup_dismissals.py
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from itcorr.features import KEY
from itcorr.labels import dismissal_targets
from itcorr.metrics import classification_report
from itcorr.models import nested_cv
from itcorr.splits import outer_splits

ROOT = Path(__file__).resolve().parents[1]
GRID = {
    "reg_alpha": [0.1],
    "reg_lambda": [1],
    "max_depth": [3, 6],
    "learning_rate": [0.1],
    "min_child_weight": [1],
}
SEEDS = (0, 1)
TEST_YEARS = (2021, 2022, 2023, 2024)
FOCUS = ("Calabria", "Campania", "Sicilia", "Puglia")
TOP_SHARE = 0.01  # audits for 1% of municipality-years


def dummies_oof(frame: pd.DataFrame, column: str, splits) -> np.ndarray:
    """Out-of-fold scores of a logit on one categorical column (region or province)."""
    X = pd.get_dummies(frame[column].fillna("unknown")).to_numpy(dtype=float)
    y = frame["target"].to_numpy().astype(int)
    oof = np.full(len(frame), np.nan)
    for train, test in splits:
        model = LogisticRegression(max_iter=2000).fit(X[train], y[train])
        oof[test] = model.predict_proba(X[test])[:, 1]
    return oof


def report(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    keep = ~np.isnan(p)
    k = max(1, int(round(TOP_SHARE * keep.sum())))
    out = classification_report(y[keep], p[keep], k=k)
    return {
        "auc_roc": out["auc_roc"],
        "avg_precision": out["avg_precision"],
        "precision_top1pct": out[f"precision_at_{k}"],
        "recall_top1pct": out[f"recall_at_{k}"],
    }


def within_region(frame: pd.DataFrame, p: np.ndarray) -> dict[str, float]:
    out = {}
    for region in FOCUS:
        mask = (frame["region"] == region).to_numpy() & ~np.isnan(p)
        y = frame["target"].to_numpy()[mask]
        out[region] = float(roc_auc_score(y, p[mask])) if 0 < y.sum() < len(y) else float("nan")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--smoke", action="store_true", help="a quick run on the four focus regions"
    )
    args = parser.parse_args()
    started = time.monotonic()
    panel = pd.read_csv(
        ROOT / "data" / "processed" / "panel_bdap.csv.gz",
        dtype={"istat_code": str, "province": str},
    )
    if args.smoke:  # checks the pipeline end to end; its numbers are not results
        panel = panel[panel["region"].isin(FOCUS)]
    dismissals = pd.read_csv(
        ROOT / "data" / "labels" / "dismissals_art143_2016_2025.csv", dtype={"istat_code": str}
    )

    # AUDIT 15: were next year's dismissed councils' accounts filed this year?
    have = set(zip(panel.istat_code, panel.year, strict=True))
    later = dismissals[dismissals.year >= 2017]
    filed = np.mean([(c, y - 1) in have for c, y in zip(later.istat_code, later.year, strict=True)])
    years_span = panel.year.nunique()
    overall = len(panel) / (panel.istat_code.nunique() * years_span)

    panel["target"] = dismissal_targets(panel[KEY], dismissals, last_known_year=2025).to_numpy()
    data = panel.dropna(subset=["target"]).reset_index(drop=True)
    features = [c for c in data.columns if c.startswith(("spe_", "ent_", "ind_"))]
    X = data[features].to_numpy(dtype=float)
    y = data["target"].to_numpy().astype(int)
    groups = data["istat_code"].to_numpy()
    print(f"{len(data)} rows, {int(y.sum())} positives, {len(features)} features", flush=True)

    rows = []
    region_rows = []
    for name in ("row", "group"):
        for seed in SEEDS:
            splits = outer_splits(data, name, n_splits=5, seed=seed)
            res = nested_cv(
                X, y, splits, grid=GRID, groups=groups if name == "group" else None,
                inner_splits=3, seed=seed,
            )  # fmt: skip
            rows.append({"split": name, "seed": seed, "model": "accounts", **report(y, res.oof)})
            for column in ("region", "province"):
                oof = dummies_oof(data, column, splits)
                rows.append(
                    {"split": name, "seed": seed, "model": f"{column} only", **report(y, oof)}
                )
            if name == "group":
                region_rows.append({"seed": seed, **within_region(data, res.oof)})
            print(f"{name} seed {seed}: {time.monotonic() - started:.0f} s", flush=True)

    splits = outer_splits(data, "temporal", test_years=TEST_YEARS)
    res = nested_cv(X, y, splits, grid=GRID, groups=groups, inner_splits=3, seed=0)
    rows.append({"split": "temporal", "seed": 0, "model": "accounts", **report(y, res.oof)})
    for column in ("region", "province"):
        oof = dummies_oof(data, column, splits)
        rows.append({"split": "temporal", "seed": 0, "model": f"{column} only", **report(y, oof)})
    print(f"temporal: {time.monotonic() - started:.0f} s", flush=True)

    table = pd.DataFrame(rows)
    summary = table.groupby(["split", "model"]).agg(["mean", "std"]).drop(columns="seed")
    regions = pd.DataFrame(region_rows).drop(columns="seed").agg(["mean", "std"]).T

    def fmt(frame: pd.DataFrame) -> str:
        """A Markdown table without the optional `tabulate` package."""
        frame = frame.round(3)
        names = [" ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in frame.columns]
        index = [" / ".join(map(str, i)) if isinstance(i, tuple) else str(i) for i in frame.index]
        head = "| | " + " | ".join(names) + " |"
        rule = "|---" * (len(names) + 1) + "|"
        body = [
            "| " + i + " | " + " | ".join(map(str, r)) + " |"
            for i, r in zip(index, frame.to_numpy(), strict=True)
        ]
        return "\n".join([head, rule, *body])

    positives_by_region = data.groupby("region")["target"].sum().astype(int)
    lines = [
        "# Warm-up: mafia dismissals from municipal accounts",
        "",
        "Generated by `scripts/warmup_dismissals.py`; do not edit by hand.",
        "",
        f"- Rows (municipality-years with accounts and a known target): {len(data)}",
        f"- Positives (accounts of the year before a dismissal decree): {int(y.sum())}",
        f"- Features: {len(features)}",
        f"- Councils dismissed 2017-2025 whose previous year's accounts were filed: {filed:.3f}",
        f"- All municipality-years with accounts, 2016-2025: {overall:.3f}",
        f"- Audits in the top-1% columns: {TOP_SHARE:.0%} of rows",
        f"- Grid {GRID}, inner 3 folds, seeds {list(SEEDS)}",
        f"- Temporal test years {list(TEST_YEARS)}",
        "",
        "## Out-of-fold performance (mean and standard deviation over seeds)",
        "",
        fmt(summary),
        "",
        "## Within-region AUC of the accounts model, group split",
        "",
        fmt(regions),
        "",
        "## Positives by region",
        "",
        fmt(positives_by_region[positives_by_region > 0].to_frame("positives")),
        "",
        f"Run time: {time.monotonic() - started:.0f} s.",
        "",
    ]
    name = "warmup_dismissals_SMOKE.md" if args.smoke else "warmup_dismissals.md"
    out = ROOT / "data" / "processed" / name if args.smoke else ROOT / "docs" / "results" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
