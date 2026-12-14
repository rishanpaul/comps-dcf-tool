import pytest

import main
from comps_dcf import peers
from comps_dcf.peers import cosine_similarity, rank_by_description, rank_by_size, word_counts
from tests.conftest import make_company


def test_cosine_similarity_basics():
    a = word_counts("quick-service hamburger restaurants franchise")
    assert cosine_similarity(a, a) == pytest.approx(1.0)
    assert cosine_similarity(a, word_counts("toys games dolls")) == 0.0


def test_rank_by_description_prefers_similar_business():
    target = "operates and franchises quick-service hamburger restaurants"
    candidates = {
        "TOY": "designs and sells toys, dolls and board games",
        "BURG": "franchises quick-service hamburger restaurants worldwide",
        "GYM": "operates fitness clubs and gyms",
    }
    assert rank_by_description(target, candidates, n=1) == ["BURG"]


def test_rank_by_size_uses_log_distance():
    weights = {"TGT": 1.0, "HALF": 0.5, "DOUBLE": 2.0, "HUGE": 100.0, "TINY": 0.01}
    assert set(rank_by_size(weights, "TGT", n=2)) == {"HALF", "DOUBLE"}


def test_user_can_accept_or_override_suggestions(monkeypatch):
    monkeypatch.setattr(main, "get_company", lambda t: make_company(t))
    monkeypatch.setattr(main, "suggest_peers", lambda c: ("Restaurants", [("MCD", "McD"), ("YUM", "Yum")]))
    assert main.choose_peers("WEN", auto_accept=False, ask=lambda _: "") == ["MCD", "YUM"]
    assert main.choose_peers("WEN", auto_accept=False, ask=lambda _: "qsr, jack") == ["QSR", "JACK"]
    assert main.choose_peers("WEN", auto_accept=True) == ["MCD", "YUM"]


def test_no_industry_means_no_suggestions():
    assert peers.suggest_peers(make_company("X", industry_key=None)) == (None, [])
