from types import SimpleNamespace
from app.services.scoring import Score, apply_delivery


def event(**kwargs):
    values = dict(striker="A", bowler="B", batter_runs=0, extra_type=None, extra_runs=0, wicket=None)
    values.update(kwargs)
    return SimpleNamespace(**values)


def test_runs_and_over_progression():
    score = Score()
    for _ in range(6): apply_delivery(score, event(batter_runs=1))
    assert (score.runs, score.legal_deliveries, score.overs) == (6, 6, "1.0")


def test_wide_is_run_but_not_legal_ball():
    score = Score(); apply_delivery(score, event(extra_type="wide", extra_runs=1))
    assert score.runs == 2 and score.legal_deliveries == 0


def test_no_ball_and_byes():
    score = Score(); apply_delivery(score, event(batter_runs=4, extra_type="no_ball")); apply_delivery(score, event(extra_type="bye", extra_runs=2))
    assert score.runs == 7 and score.legal_deliveries == 1 and score.batter_stats["A"]["runs"] == 4


def test_wicket():
    score = Score(); apply_delivery(score, event(wicket={"kind": "bowled"}))
    assert score.wickets == 1
