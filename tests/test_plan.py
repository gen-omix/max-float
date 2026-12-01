import datetime
import random

import numpy as np
import pytest

from max_float import config, plan
from max_float.graph import subgraph as sg

D = datetime.date(2027, 6, 1)
EVEN = sg.Priority(4, 4, 4)
ODDS = sg.Priority(12, 0, 0)
FLOW = sg.Priority(0, 12, 0)


def launch(
    river,
    day,
    odds,
    flow=1.0,
    temperature=1.0,
    priority=EVEN,
    party_priority=EVEN,
    lottery=None,
    choices=4,
    per_person=1,
    applicants=("A",),
):
    return {
        "river": river,
        "code": river[:3].upper(),
        "lottery": lottery or river,
        "choices": choices,
        "per_person": per_person,
        "date": D + datetime.timedelta(day),
        "odds": odds,
        "applications": 100,
        "flow_match": flow,
        "temperature_match": temperature,
        "priority": priority,
        "party_priority": party_priority,
        "applicants": list(applicants),
        "flow_years": [3, 3, 3],
        "temperature_years": [2, 2, 2],
    }


def days(applications):
    return [application.date.day - D.day for application in applications]


def test_score_weighs_each_by_its_share_of_the_priority():
    salt = launch(
        "Salt", 0, 0.2, flow=0.5, temperature=0.8, priority=sg.Priority(6, 6, 0)
    )
    assert plan.score(salt) == pytest.approx((0.2 * 0.5) ** 0.5)
    assert plan.score(salt, ODDS) == pytest.approx(0.2)
    assert plan.score(salt, FLOW) == pytest.approx(0.5)


def test_an_even_priority_ranks_by_odds_times_both_matches():
    found = [
        launch("Salt", 0, 0.4, flow=0.5),
        launch("Salt", 1, 0.3, flow=0.9),
        launch("Salt", 2, 0.5, temperature=0.3),
    ]
    assert [each["date"].day - 1 for each in sorted(found, key=plan.best)] == [1, 0, 2]


def test_value_is_odds_times_the_matches_to_their_shares_over_odds():
    salt = launch("Salt", 0, 0.2, flow=0.5, temperature=0.8)
    assert plan.value(salt, EVEN) == pytest.approx(0.2 * 0.5 * 0.8)
    assert plan.value(salt, sg.Priority(2, 4, 6)) == pytest.approx(
        0.2 * 0.5**2 * 0.8**3
    )
    assert plan.value(salt, FLOW) == pytest.approx(0.5)


def test_cost_orders_launches_as_best_does_and_is_never_positive():
    rng = random.Random(3)
    found = [
        launch(
            "Salt",
            day,
            rng.uniform(0.001, 0.4),
            rng.uniform(0.1, 1),
            rng.uniform(0.1, 1),
        )
        for day in range(40)
    ]
    found += [launch("Salt", 40, 0.1, 0.5, 0.5), launch("Salt", 41, 0.1, 0.5, 0.5)]
    for priority in (EVEN, ODDS, FLOW, sg.Priority(2, 5, 5)):
        by_cost = sorted(found, key=lambda each: plan.cost(each, priority, D))
        by_best = sorted(found, key=lambda each: plan.best(each, priority))
        assert [each["date"] for each in by_cost] == [each["date"] for each in by_best]
        assert all(plan.cost(each, priority, D) <= 0 for each in found)


def test_one_applicant_gets_a_lotterys_choices_numbered_best_first():
    found = [launch("Salt", day, 0.5 - day / 100, choices=3) for day in range(6)]
    chosen = plan.solve(found)
    assert days(chosen) == [0, 1, 2]
    assert [each.choice for each in chosen] == [1, 2, 3]
    assert {each.applicant for each in chosen} == {"A"}


def test_a_river_with_fewer_launches_gets_them_all():
    assert len(plan.solve([launch("Salt", 0, 0.5, choices=3)])) == 1


def test_a_lottery_with_no_stated_choices_uses_the_default():
    found = [launch("Salt", day, 0.5, choices=None) for day in range(9)]
    assert len(plan.solve(found)) == config.DEFAULT_CHOICES


def test_rivers_sharing_a_lottery_share_its_choices():
    found = [
        launch("Yampa", 0, 0.5, lottery=1, choices=2),
        launch("Yampa", 1, 0.4, lottery=1, choices=2),
        launch("Lodore", 2, 0.45, lottery=1, choices=2),
        launch("Lodore", 3, 0.1, lottery=1, choices=2),
    ]
    chosen = plan.solve(found)
    assert sorted((each.river, each.date.day - 1) for each in chosen) == [
        ("Lodore", 2),
        ("Yampa", 0),
    ]


def test_a_river_priority_changes_its_picks_but_never_any_rivers_count():
    def world(priority):
        return [
            launch("Yampa", 0, 0.5, flow=0.4, priority=priority, lottery=1, choices=2),
            launch("Yampa", 1, 0.25, priority=priority, lottery=1, choices=2),
            launch("Lodore", 2, 0.28, lottery=1, choices=2),
            launch("Lodore", 3, 0.2, lottery=1, choices=2),
        ]

    at_odds = {(each.river, each.date.day - 1) for each in plan.solve(world(ODDS))}
    at_flow = {(each.river, each.date.day - 1) for each in plan.solve(world(FLOW))}
    assert ("Yampa", 0) in at_odds
    assert ("Yampa", 1) in at_flow
    assert len(at_odds) == len(at_flow) == 2


def test_the_party_applies_for_the_same_launches_together():
    found = [
        launch("Salt", day, 0.3 - day / 100, choices=3, applicants=("A", "B"))
        for day in range(10)
    ]
    chosen = plan.solve(found)
    assert len(chosen) == 6
    for name in "AB":
        theirs = [each for each in chosen if each.applicant == name]
        assert days(theirs) == [0, 1, 2]
        assert [each.choice for each in theirs] == [1, 2, 3]


def test_a_launch_few_apply_for_is_shared_less_as_its_odds_are_shared():
    salt = launch("Salt", 0, 0.5)
    assert plan.diluted(salt, 3) == pytest.approx(0.5 * 100 / 102)
    assert plan.filled(salt, 3) == pytest.approx([0.5 * 100 / 102])
    assert plan.diluted(salt | {"applications": None}, 2) == pytest.approx(0.5)
    costs = plan.costs(salt | {"applications": 2}, ODDS, D, 3)
    assert costs == sorted(costs)
    assert all(cost <= 0 for cost in costs)
    found = [
        launch("Salt", day, 0.5, choices=1, applicants=("A", "B")) | {"applications": 2}
        for day in range(2)
    ]
    assert sorted(days(plan.solve(found))) == [0, 1]


def test_noise_reorders_launches_nearly_as_good_and_the_party_stays_together():
    def world(noisy):
        return [
            launch("Salt", day, odds, choices=1, applicants=("A", "B"))
            | {"noise": 1.1 if day == noisy else 0.9}
            for day, odds in enumerate([0.30, 0.29, 0.10])
        ]

    assert days(plan.solve(world(0))) == [0, 0]
    assert days(plan.solve(world(1))) == [1, 1]
    assert days(plan.solve(world(2))) == [0, 0]
    salt = launch("Salt", 0, 0.3)
    assert plan.value(salt | {"noise": 1.1}, ODDS) == pytest.approx(0.33)
    assert plan.diluted(salt | {"noise": 1.1}) == pytest.approx(0.3)
    assert plan.worth(salt | {"noise": 1.1}, ODDS) == pytest.approx(1.1)


def test_with_odds_rated_not_the_party_still_applies_together():
    found = [
        launch(
            "Salt",
            day,
            0.1,
            flow=flow,
            priority=FLOW,
            party_priority=FLOW,
            choices=1,
            applicants=("A", "B"),
        )
        for day, flow in enumerate([0.5, 0.9, 0.7])
    ]
    assert days(plan.solve(found)) == [1, 1]


def test_an_applicant_holds_only_launches_they_are_free_for():
    both = [
        launch("Salt", day, 0.1, choices=3, applicants=("A", "B")) for day in range(3)
    ]
    only_a = [
        launch("Salt", day, 0.5, choices=3, applicants=("A",)) for day in range(3, 6)
    ]
    chosen = plan.solve(both + only_a)
    assert sorted(days(each for each in chosen if each.applicant == "B")) == [0, 1, 2]
    assert sorted(days(each for each in chosen if each.applicant == "A")) == [3, 4, 5]


def test_applications_per_person_multiply_what_an_applicant_holds():
    found = [launch("Rio Chama", day, 0.2, choices=2, per_person=2) for day in range(6)]
    assert len(plan.solve(found)) == 4


def test_no_launches_or_no_one_free_gives_no_plan():
    assert plan.solve([]) == []
    assert plan.solve([launch("Salt", 0, 0.5, applicants=())]) == []


def test_an_applicants_split_caps_how_many_of_a_shared_lotterys_choices_each_river_gets():
    yampa = [
        launch("Yampa", day, 0.5 - day / 100, lottery=1) | {"caps": {"A": 1}}
        for day in range(4)
    ]
    lodore = [
        launch("Lodore", day, 0.2 - day / 100, lottery=1) | {"caps": {"A": 3}}
        for day in range(4, 8)
    ]
    chosen = plan.solve(yampa + lodore)
    assert sorted(each.river for each in chosen) == ["Lodore"] * 3 + ["Yampa"]
    assert sorted(each.choice for each in chosen) == [1, 2, 3, 4]
    uncapped = [
        {k: v for k, v in each.items() if k != "caps"} for each in yampa + lodore
    ]
    assert {each.river for each in plan.solve(uncapped)} == {"Yampa"}


def test_the_weekday_match_counts_by_its_share_of_the_priority():
    ideal = launch("Salt", 0, 0.2)
    ok = launch("Salt", 1, 0.2) | {"weekday_match": 1 / 3}
    assert plan.value(ok, EVEN) == plan.value(ideal, EVEN)
    weekday = sg.Priority(4, 4, 4, 4)
    assert plan.value(ok, weekday) == pytest.approx(plan.value(ideal, weekday) / 3)
    assert plan.score(ok, weekday) == pytest.approx(
        plan.score(ideal, weekday) * (1 / 3) ** (1 / 4)
    )
    only = sg.Priority(0, 0, 0, 12)
    assert plan.value(ok, only) == pytest.approx(1 / 3)


def test_a_better_weekday_wins_over_slightly_better_odds_once_it_counts():
    weekday = sg.Priority(4, 4, 4, 4)
    worse = launch("Salt", 0, 0.2, priority=weekday, party_priority=weekday)
    better = launch("Salt", 1, 0.18, priority=weekday, party_priority=weekday)
    chosen = plan.solve([worse | {"weekday_match": 1 / 3}, better])
    assert chosen[0].date == better["date"]


def test_worth_is_the_matches_to_their_shares_over_odds():
    salt = launch("Salt", 0, 0.2, flow=0.5, temperature=0.8)
    assert plan.worth(salt, EVEN) == pytest.approx(0.5 * 0.8)
    assert plan.worth(salt, sg.Priority(2, 4, 6)) == pytest.approx(0.5**2 * 0.8**3)
    assert plan.worth(salt, FLOW) == pytest.approx(plan.score(salt, FLOW))


def test_listing_the_most_worth_first_is_never_worse():
    rng = random.Random(4)
    for _ in range(50):
        found = [
            launch("Salt", day, 0.1, flow=rng.uniform(0.1, 1))
            | {"fills": [rng.uniform(0, 0.2) for _ in range(30)]}
            for day in range(4)
        ]
        first = plan.drawn(found, lambda _: EVEN, {}).mean()
        for _ in range(10):
            rng.shuffle(found)
            other = sum(
                plan.worth(each, EVEN) * row
                for each, row in zip(found, plan.chances(found, {}), strict=True)
            ).mean()
            assert first >= other - 1e-12


def test_an_applications_choices_are_numbered_most_worth_first():
    found = [
        launch("Salt", day, 0.3 - day / 100, flow=flow, choices=3)
        for day, flow in enumerate([0.4, 1.0, 0.7, 0.2])
    ]
    chosen = plan.solve(found)
    by_choice = sorted(chosen, key=lambda each: each.choice)
    assert days(by_choice) == [1, 2, 0]


def test_a_later_choice_adds_only_what_fills_after_the_choices_before_it():
    steady = launch("Salt", 0, 0.02, choices=2) | {"fills": [0.02, 0.02]}
    close = launch("Salt", 1, 0.019, choices=2) | {"fills": [0.019, 0.019]}
    apart = launch("Salt", 2, 0.015, choices=2) | {"fills": [0.0, 0.03]}
    assert sorted(days(plan.solve([steady, close, apart]))) == [0, 2]
    listed = [plan.drawn([steady, apart], lambda _: ODDS, {})]
    assert plan.plan_worth(listed) == pytest.approx(0.025)


def test_a_plans_worth_is_the_chance_at_least_one_application_wins():
    one = plan.drawn([launch("Salt", 0, 0.2)], lambda _: ODDS, {})
    assert plan.plan_worth([one, one]) == pytest.approx(1 - 0.8**2)
    assert plan.plan_worth([]) == 0.0


def overlapping():
    return [
        launch("Salt", 0, 0.3, choices=1) | {"trip": 4},
        launch("Selway", 2, 0.3, choices=1) | {"trip": 4},
        launch("Selway", 9, 0.1, choices=1) | {"trip": 4},
    ]


def test_applicants_may_apply_for_overlapping_trips_unless_they_avoid_them():
    assert days(plan.solve(overlapping())) == [0, 2]


def test_an_applicant_avoiding_overlap_keeps_the_river_first_in_their_order():
    salt_first = plan.solve(overlapping(), {"A": ["Salt", "Selway"]})
    assert days(salt_first) == [0, 9]
    selway_first = plan.solve(
        [launch("Salt", 4, 0.1, choices=1) | {"trip": 4}, *overlapping()],
        {"A": ["Selway", "Salt"]},
    )
    # Both of the Salt's trips overlap the Selway's best, so it gets none.
    assert [(each.river, each.date) for each in selway_first] == [
        ("Selway", D + datetime.timedelta(2))
    ]


def test_avoiding_overlap_leaves_the_subgraph_as_it_was():
    found = overlapping()
    plan.solve(found, {"A": ["Salt", "Selway"]})
    assert all(each["applicants"] == ["A"] for each in found)


def test_trips_overlap_when_they_share_a_day():
    first = launch("Salt", 0, 0.1) | {"trip": 3}
    assert plan.overlaps(first, launch("Selway", 2, 0.1) | {"trip": 3})
    assert not plan.overlaps(first, launch("Selway", 3, 0.1) | {"trip": 3})


def test_overlaps_are_taken_off_in_one_round_not_one_date_at_a_time(monkeypatch):
    found = [launch("Salt", 0, 0.3, choices=1) | {"trip": 4}]
    found += [
        launch("Selway", day, 0.3 - day / 100, choices=1) | {"trip": 4}
        for day in range(1, 4)
    ]
    found.append(launch("Selway", 9, 0.1, choices=1) | {"trip": 4})
    solves = []
    solving = plan.lottery_plan

    def counted(launches):
        solves.append(launches[0]["lottery"])
        return solving(launches)

    monkeypatch.setattr(plan, "lottery_plan", counted)
    assert days(plan.solve(found, {"A": ["Salt", "Selway"]})) == [0, 9]
    assert sorted(solves) == ["Salt", "Selway", "Selway"]


def test_fills_read_as_an_array_are_used_as_they_are():
    fills = np.array([0.1, 0.2])
    one = launch("Salt", 0, 0.1) | {"fills": fills}
    assert plan.filled(one) is fills
    assert plan.filled(one, 2) == pytest.approx(fills * 100 / 101)
    assert plan.filled(launch("Salt", 0, 0.1) | {"fills": np.array([])}) == [0.1]


def test_with_no_candidates_to_swap_in_the_flows_launches_stay(monkeypatch):
    found = [launch("Salt", day, 0.1 + day / 100, choices=2) for day in range(6)]
    monkeypatch.setattr(config, "PLAN_SWEEPS", 0)
    unpolished = plan.solve([dict(each) for each in found])
    monkeypatch.setattr(config, "PLAN_SWEEPS", 1)
    monkeypatch.setattr(config, "PLAN_CANDIDATES", 0)
    assert plan.solve([dict(each) for each in found]) == unpolished
