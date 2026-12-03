import math

import pandas as pd
import pytest

from itcorr import features
from itcorr.labels import dismissal_targets


def _spese():
    return pd.DataFrame(
        {
            "istat_code": ["000001", "000001", "000001", "000002"],
            "year": [2019, 2019, 2019, 2019],
            "Codice Missione Arconet": ["10", "10", "01", "10"],
            "Codice Programma Arconet": ["05", "05", "02", "05"],
            "Codice Titolo Spese Arconet": ["01", "02", "01", "01"],
            "Impegni": [30.0, 10.0, float("nan"), 0.0],
        }
    )


def test_spending_shares_sum_to_one_and_zero_total_is_missing():
    out = features.spending(_spese())
    first = out.loc[("000001", 2019)]
    assert first["spe_10.05.01"] == pytest.approx(0.75)
    assert first["spe_10.05.02"] == pytest.approx(0.25)
    assert first["spe_01.02.01"] == 0.0  # an empty amount commits nothing
    assert first["spe_log_total"] == pytest.approx(math.log1p(40.0))
    assert math.isnan(out.loc[("000002", 2019), "spe_10.05.01"])  # total zero: share unknown


def test_revenue_efficiency_by_title():
    entrate = pd.DataFrame(
        {
            "istat_code": ["000001", "000001"],
            "year": [2019, 2019],
            "Codice Titolo Entrata Arconet": ["01", "01"],
            "Cod Tipologia Entrata Arconet": ["0101", "0104"],
            "Accert. in CC": [80.0, 20.0],
            "Riscos. in CC": [40.0, 20.0],
        }
    )
    out = features.revenue(entrate).loc[("000001", 2019)]
    assert out["ent_01.0101"] == pytest.approx(0.8)
    assert out["ent_collect_01"] == pytest.approx(0.6)


def test_dismissal_targets_next_year_and_commission_years():
    index = pd.DataFrame(
        {"istat_code": ["000001"] * 5 + ["000002"], "year": [2017, 2018, 2019, 2020, 2021, 2024]}
    )
    dismissals = pd.DataFrame({"istat_code": ["000001"], "dpr_date": ["2019-03-28"]})
    target = dismissal_targets(index, dismissals, last_known_year=2025)
    assert target.tolist()[:2] == [0.0, 1.0]  # 2018 accounts, dismissed in 2019
    assert all(math.isnan(v) for v in target.tolist()[2:5])  # 2019-2021: the commission's years
    assert target.tolist()[5] == 0.0
    late = dismissal_targets(index.tail(1), dismissals, last_known_year=2024)
    assert math.isnan(late.iloc[0])  # 2025 is beyond the list
