"""Municipality-year features from OpenBDAP's year-end accounts (`sources.bdap`).

The analogue of Ash et al.'s 797 budget variables. Choices, and what was rejected:

- **Shares, not per-capita amounts.** Spending is each mission-programme-title
  cell's share of total commitments, revenue each type's share of total
  assessed revenue, as Iezzi and Pauselli and Campedelli et al. do. Ash et al.
  use per-capita amounts, which need population; OpenBDAP's tables carry
  none, and ISTAT's population files are a further source. Size enters as
  log total commitments and log total revenue instead.
- **Commitments (*Impegni*)**, not payments: what the council decided that
  year (docs/LITERATURE.md, Iezzi and Pauselli p. 9).
- **Collection efficiency** by revenue title: collected on the year's account
  over assessed on the year's account (*Riscos. in CC* / *Accert. in CC*), the
  UIF paper's strongest revenue predictors.
- **The 55 synthetic indicators** of the *Piano degli indicatori*, value for
  all missions.
- A cell a municipality does not report is a commitment of zero (the tables
  list lines, and an absent line commits nothing); an empty amount in a
  reported line is also read as zero for the totals. A share with a zero
  total is missing, not zero.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

KEY = ["istat_code", "year"]


def _cell(frame: pd.DataFrame, columns: list[str]) -> pd.Series:
    out = frame[columns[0]].astype(str)
    for column in columns[1:]:
        out = out + "." + frame[column].astype(str)
    return out


def spending(spese: pd.DataFrame) -> pd.DataFrame:
    """Share of total commitments by mission.programme.title, and log total."""
    frame = spese.assign(
        cell="spe_"
        + _cell(
            spese,
            ["Codice Missione Arconet", "Codice Programma Arconet", "Codice Titolo Spese Arconet"],
        ),
        amount=spese["Impegni"].fillna(0.0),
    )
    wide = frame.pivot_table(
        index=KEY, columns="cell", values="amount", aggfunc="sum", fill_value=0.0
    )
    total = wide.sum(axis=1)
    shares = wide.div(total.where(total > 0), axis=0)
    shares["spe_log_total"] = np.log1p(total)
    return shares


def revenue(entrate: pd.DataFrame) -> pd.DataFrame:
    """Share of assessed revenue by title.type, collection efficiency by title, log total."""
    assessed = entrate["Accert. in CC"].fillna(0.0)
    collected = entrate["Riscos. in CC"].fillna(0.0)
    frame = entrate.assign(
        cell="ent_"
        + _cell(entrate, ["Codice Titolo Entrata Arconet", "Cod Tipologia Entrata Arconet"]),
        title=entrate["Codice Titolo Entrata Arconet"].astype(str),
        assessed=assessed,
        collected=collected,
    )
    wide = frame.pivot_table(
        index=KEY, columns="cell", values="assessed", aggfunc="sum", fill_value=0.0
    )
    total = wide.sum(axis=1)
    shares = wide.div(total.where(total > 0), axis=0)
    by_title = frame.groupby(KEY + ["title"])[["assessed", "collected"]].sum()
    efficiency = (
        by_title["collected"] / by_title["assessed"].where(by_title["assessed"] > 0)
    ).unstack("title")
    efficiency.columns = [f"ent_collect_{t}" for t in efficiency.columns]
    out = shares.join(efficiency)
    out["ent_log_total"] = np.log1p(total)
    return out


def indicators(table: pd.DataFrame) -> pd.DataFrame:
    """The synthetic indicators, value for all missions, one column each."""
    code = (
        table["Codice Tipologia Indicatore Sintetico 2)a"].astype(str)
        + "."
        + table["Codice Indicatore Sintetico 2)a"].astype(str)
    )
    frame = table.assign(cell="ind_" + code)
    return frame.pivot_table(
        index=KEY, columns="cell", values="Indicatore Tutte Le Missioni", aggfunc="first"
    )


def panel(spese: pd.DataFrame, entrate: pd.DataFrame, indicatori: pd.DataFrame) -> pd.DataFrame:
    """One row per municipality-year with accounts: spending, revenue, indicators."""
    return (
        spending(spese).join(revenue(entrate), how="left").join(indicators(indicatori), how="left")
    )
