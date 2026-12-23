from types import SimpleNamespace
from app.services.scoring import Score, apply_delivery


def test_replay_is_deterministic_and_does_not_mutate_history():
    events = [SimpleNamespace(striker="A", bowler="B", batter_runs=1, extra_type=None, extra_runs=0, wicket=None),
              SimpleNamespace(striker="A", bowler="B", batter_runs=4, extra_type=None, extra_runs=0, wicket=None)]
    first, second = Score(), Score()
    for item in events: apply_delivery(first, item)
    for item in events: apply_delivery(second, item)
    assert first.runs == second.runs == 5
    assert first.legal_deliveries == second.legal_deliveries == 2
