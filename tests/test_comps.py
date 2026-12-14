import pytest

from comps_dcf import comps
from tests.conftest import M, make_company


def test_enterprise_value_bridge(target):
    # EV = market cap (20 x 100mm) + debt 500 - cash 100 = 2,400mm
    assert target.ev == pytest.approx(2400 * M)


def test_multiples(target):
    m = comps.compute_multiples(target)
    assert m["EV/Revenue"] == pytest.approx(2.4)
    assert m["EV/EBITDA"] == pytest.approx(12.0)
    assert m["P/E"] == pytest.approx(2000 / 80)


def test_negative_earnings_are_not_meaningful():
    loss_maker = make_company(net_income=-50 * M, ebitda=-10 * M)
    m = comps.compute_multiples(loss_maker)
    assert m["P/E"] is None
    assert m["EV/EBITDA"] is None
    assert m["EV/Revenue"] is not None


def test_peer_stats_and_quartiles(peers):
    s = comps.peer_stats(peers)["EV/EBITDA"]
    assert s["mean"] == pytest.approx(10.0)
    assert s["median"] == pytest.approx(10.0)
    # Same interpolation as Excel's QUARTILE / QUARTILE.INC
    assert s["p25"] == pytest.approx(9.0)
    assert s["p75"] == pytest.approx(11.0)


def test_stats_skip_nm_peers(peers):
    peers.append(make_company("BAD", ebitda=-5 * M))
    assert comps.peer_stats(peers)["EV/EBITDA"]["median"] == pytest.approx(10.0)


def test_implied_price(target):
    # 10x target EBITDA (200) = EV 2,000; less debt 500, plus cash 100 = equity 1,600; / 100mm shares = $16
    assert comps.implied_share_price(target, "EV/EBITDA", 10.0) == pytest.approx(16.0)
    # P/E goes straight to equity: 25x * 80 / 100 = $20
    assert comps.implied_share_price(target, "P/E", 25.0) == pytest.approx(20.0)
