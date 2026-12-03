import io
import math
import zipfile
from pathlib import Path

import pytest

from itcorr.sources import bdap

ZIP = Path(__file__).parent / "fixtures" / "bdap_rendiconto_2019_madeup.zip"


def test_member_keeps_similar_names_apart():
    names = zipfile.ZipFile(ZIP).namelist()
    assert bdap.member(names, 2019, "spese") == "2019_Rendiconto SDB Spese_CALABRIA.csv"
    with pytest.raises(KeyError):
        bdap.member(names, 2018, "spese")


def test_read_table_keeps_municipalities_and_builds_istat_codes():
    frame = bdap.read_table(ZIP, 2019, "spese")
    assert frame.istat_code.tolist() == ["078001", "078001"]  # the province row is dropped
    assert frame.year.unique().tolist() == [2019]
    assert frame["Impegni"].iloc[0] == pytest.approx(1000.5)
    assert math.isnan(frame["Impegni"].iloc[1])  # an empty amount is missing, not zero
    assert frame["Codice Missione Arconet"].iloc[0] == "10"  # codes stay text
    assert not any(c.startswith("Unnamed") for c in frame.columns)


def test_read_table_falls_back_to_cp1252():
    frame = bdap.read_table(ZIP.read_bytes(), 2019, "indicatori")
    assert frame["Descrizione Comune"].iloc[0] == "CITTÀ"
    assert frame["Indicatore Tutte Le Missioni"].iloc[0] == pytest.approx(14.68)
    assert frame["Definizione Indicatore Sintetico 2)a"].iloc[0] == "Rigidità / entrate"


def test_documents_url_encodes_region_names():
    url = bdap.documents_url(2019, "VALLE D_AOSTA_VALLEE D_AOSTE")
    assert url.endswith("type=Rendiconto&year=2019&country=VALLE+D_AOSTA_VALLEE+D_AOSTE")


class _Answer(io.BytesIO):
    status = 206

    def __init__(self, body, total):
        super().__init__(body)
        self.headers = {"Content-Range": f"bytes 0-0/{total}"}


def test_download_resumes_in_ranges(tmp_path, monkeypatch):
    payload = bytes(range(256)) * 10
    calls = []

    def fake_get(url, headers=None, timeout=120.0):
        start, end = (int(x) for x in headers["Range"].removeprefix("bytes=").split("-"))
        calls.append(start)
        if len(calls) == 2:
            raise ConnectionResetError("reset")  # one dropped connection, retried
        return _Answer(payload[start : end + 1], len(payload))

    monkeypatch.setattr(bdap, "_get", fake_get)
    monkeypatch.setattr(bdap.time, "sleep", lambda s: None)
    out = bdap.download("https://example.invalid/f.zip", tmp_path / "f.zip", chunk=1000)
    assert out.read_bytes() == payload
    assert calls == [0, 1000, 1000, 2000]
    assert bdap.download("https://example.invalid/f.zip", out) == out  # already there


def test_download_retries_a_short_read(tmp_path, monkeypatch):
    import http.client

    payload = b"x" * 300
    state = {"calls": 0}

    def fake_get(url, headers=None, timeout=120.0):
        state["calls"] += 1
        if state["calls"] == 1:
            raise http.client.IncompleteRead(b"x", 10)  # what Piemonte 2016 raised
        start, end = (int(x) for x in headers["Range"].removeprefix("bytes=").split("-"))
        return _Answer(payload[start : end + 1], len(payload))

    monkeypatch.setattr(bdap, "_get", fake_get)
    monkeypatch.setattr(bdap.time, "sleep", lambda s: None)
    assert (
        bdap.download("https://example.invalid/g.zip", tmp_path / "g.zip").read_bytes() == payload
    )


def test_documents_retries_the_listing(monkeypatch):
    listing = b'[{"Name":"Schemi di bilancio","Url":"/Datasets_FET/Rendiconto/2016/a b.zip"}]'
    state = {"calls": 0}

    def fake_get(url, headers=None, timeout=120.0):
        state["calls"] += 1
        if state["calls"] == 1:
            raise ConnectionResetError("reset")  # what lost Basilicata 2016 on the second pass
        return io.BytesIO(listing)

    monkeypatch.setattr(bdap, "_get", fake_get)
    monkeypatch.setattr(bdap.time, "sleep", lambda s: None)
    found = bdap.documents(2016, "Basilicata")
    assert found == {"Schemi di bilancio": bdap.BASE + "/Datasets_FET/Rendiconto/2016/a%20b.zip"}
    assert state["calls"] == 2


def test_harmonise_codes_repairs_stale_sardinian_codes():
    import pandas as pd

    istat = pd.DataFrame(
        {
            "istat_code": ["095044", "091077"],
            "name_it": ["Ruinas", "Orune"],
            "region_code": ["20", "20"],
        }
    )
    frame = pd.DataFrame(
        {
            "istat_code": ["115051", "095044", "999999"],
            "Descrizione Comune": ["RUINAS", "RUINAS", "NOWHERE"],
            "Codice Regione": ["20", "20", "20"],
        }
    )
    out = bdap.harmonise_codes(frame, istat)
    assert out.istat_code.tolist() == ["095044", "095044", "999999"]
    assert out.code_matched.tolist() == [True, True, False]
