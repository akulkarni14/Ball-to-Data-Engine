from dataclasses import dataclass, field


@dataclass
class Score:
    runs: int = 0
    wickets: int = 0
    legal_deliveries: int = 0
    batter_stats: dict = field(default_factory=dict)
    bowler_stats: dict = field(default_factory=dict)

    @property
    def overs(self) -> str:
        return f"{self.legal_deliveries // 6}.{self.legal_deliveries % 6}"


def apply_delivery(score: Score, event) -> Score:
    extra_type = event.extra_type
    extra_runs = event.extra_runs
    batter_runs = event.batter_runs
    if extra_type in {"wide", "no_ball"}:
        total = batter_runs + extra_runs + 1
        legal = False
    elif extra_type in {"bye", "leg_bye"}:
        total, legal = extra_runs, True
        batter_runs = 0
    else:
        total, legal = batter_runs, True
    score.runs += total
    score.legal_deliveries += int(legal)
    if event.wicket:
        score.wickets += 1
    batter = score.batter_stats.setdefault(event.striker, {"runs": 0, "balls": 0})
    batter["runs"] += batter_runs
    batter["balls"] += int(legal)
    bowler = score.bowler_stats.setdefault(event.bowler, {"runs": 0, "balls": 0, "wickets": 0})
    bowler["runs"] += total if extra_type not in {"bye", "leg_bye"} else 0
    bowler["balls"] += int(legal)
    bowler["wickets"] += int(bool(event.wicket))
    return score
