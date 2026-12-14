import logging

import pytest
from openpyxl import load_workbook

from comps_dcf import data
from comps_dcf.dcf import default_assumptions
from comps_dcf.excel_writer import build_workbook
from tests.conftest import make_company


def test_peer_with_missing_data_is_skipped(monkeypatch, tmp_path, caplog):
    def fake_fetch(ticker):
        if ticker == "BAD":
            return make_company("BAD", price=None)   # no share price
        return make_company(ticker)

    monkeypatch.setattr(data, "_fetch_from_yahoo", fake_fetch)
    with caplog.at_level(logging.WARNING):
        peers = data.get_peers(["GOOD", "BAD"], cache_dir=tmp_path)
    assert [p.ticker for p in peers] == ["GOOD"]
    assert "BAD" in caplog.text


def test_download_error_is_skipped_not_crash(monkeypatch, tmp_path):
    def boom(ticker):
        raise ConnectionError("no internet")

    monkeypatch.setattr(data, "_fetch_from_yahoo", boom)
    assert data.get_peers(["X"], cache_dir=tmp_path) == []


def test_cache_is_used_on_second_call(monkeypatch, tmp_path):
    calls = []

    def fake_fetch(ticker):
        calls.append(ticker)
        return make_company(ticker)

    monkeypatch.setattr(data, "_fetch_from_yahoo", fake_fetch)
    data.get_company("AAA", cache_dir=tmp_path)
    data.get_company("AAA", cache_dir=tmp_path)
    assert calls == ["AAA"]


def test_workbook_has_sheets_and_live_formulas(tmp_path, target, peers):
    a = default_assumptions(target, exit_multiple=10.0)
    path = build_workbook(target, peers, a, tmp_path / "out.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == ["Summary", "Comps", "DCF", "Sensitivity", "Football Field"]
    dcf_ws = wb["DCF"]
    # Key outputs must be formulas, not hard-coded numbers
    assert str(dcf_ws["B28"].value).startswith("=")         # WACC
    assert str(dcf_ws["B59"].value).startswith("=")         # implied price (perpetuity)
    assert str(wb["Sensitivity"]["E13"].value).startswith("=")
    assert len(wb["Football Field"]._charts) == 1
    # Scenario is a dropdown input that drives the projection
    assert dcf_ws["B11"].value == "base"
    assert "B11" in str(dcf_ws.data_validations.dataValidation[0].sqref)
    assert "$J$9" in dcf_ws["C36"].value
