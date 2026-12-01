import datetime
from functools import partial

import numpy as np
import pytest

from max_float import config, odds
from max_float.ingest import seasons
from max_float.odds import (
    Choices,
    history,
    season_odds,
    weekday_effect,
)

# Like the Forest Service's tables: most step a day later, the rest spread out.
CHOICES = Choices(0.7, 0.9, 0.1, (0.9, 0.55, 0.3), (0.98, 0.95, 0.92))
ALONE = Choices(0.0, 0.5, 0.0, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0))
launch_odds = partial(odds.launch_odds, choices=CHOICES, draws=20)


def test_one_choice_wins_if_its_place_comes_before_its_fill():
    assert odds.party_odds([np.array([[0.05, 0.07]])]) == pytest.approx(0.06)


def test_choices_on_one_application_win_with_the_latest_fill_not_each_on_its_own():
    listed = np.array([[0.02, 0.04], [0.03, 0.01], [0.01, 0.05]])
    assert odds.party_odds([listed]) == pytest.approx(np.mean([0.03, 0.05]))
    assert odds.party_odds([listed]) < 1 - (1 - 0.03) * (1 - 0.025) * (1 - 0.03)


def test_an_application_wins_each_choice_by_how_much_later_it_fills():
    listed = np.array([[0.02, 0.04], [0.03, 0.01], [0.01, 0.05]])
    gains = odds.gains(listed)
    assert gains[:, 0] == pytest.approx([0.02, 0.01, 0.0])
    assert gains[:, 1] == pytest.approx([0.04, 0.0, 0.01])
    assert gains.sum(axis=0) == pytest.approx(odds.best_of(listed))


def test_separate_applications_have_their_own_places_in_line():
    one = np.array([[0.1, 0.3]])
    assert odds.party_odds([one, one]) == pytest.approx(
        1 - np.mean([(1 - 0.1) ** 2, (1 - 0.3) ** 2])
    )
    assert odds.party_odds([]) == 0.0


def test_a_launch_that_never_fills_always_wins_and_one_with_no_permits_never_does():
    rng = np.random.default_rng(0)
    field = np.array([[0, 1], [0, 1], [0, 1]])
    assert odds.replay(rng, field, np.array([1, 5, 0])).tolist() == [
        pytest.approx(1 / 3),
        1.0,
        0.0,
    ]


def test_a_replayed_line_gives_every_application_its_first_choice_with_room():
    rng = np.random.default_rng(1)
    field = np.array([[0, 1, -1]] * 4)
    filled = odds.replay(rng, field, np.array([2, 2]))
    assert filled.tolist() == [0.5, 1.0]


def test_a_field_lists_as_many_first_choices_as_expected_and_no_date_twice():
    rng = np.random.default_rng(2)
    first = np.array([50.0, 30.0, 20.0, 0.0, 100.0])
    found = odds.field(rng, first, np.arange(5), CHOICES, 4)
    assert len(found) == 200
    for row in found.tolist():
        listed = [choice for choice in row if choice >= 0]
        assert len(listed) == len(set(listed))
    assert np.bincount(found[:, 0], minlength=5)[3] == 0


def test_predicted_winners_across_the_field_are_the_permits():
    rng = np.random.default_rng(3)
    first = rng.uniform(20, 400, size=40)
    permits = np.full(40, 3.0)
    days = np.arange(40)
    drawn = odds.fills(first, permits, days, CHOICES, 4, 100, seed=4)
    field = odds.field(np.random.default_rng(5), first, days, CHOICES, 4)
    expected = sum(
        odds.best_of(drawn.T[[c for c in row if c >= 0]]).mean()
        for row in field.tolist()
    )
    assert expected == pytest.approx(permits.sum(), rel=0.05)


def test_launches_odds_fall_below_their_shares_once_others_choose_them_later():
    rng = np.random.default_rng(6)
    first = rng.uniform(20, 400, size=30)
    permits = np.full(30, 3.0)
    alone = odds.fills(first, permits, np.arange(30), ALONE, 1, 100, seed=7)
    assert alone.mean(axis=0) == pytest.approx(permits / first, rel=0.15)
    later = odds.fills(first, permits, np.arange(30), CHOICES, 4, 100, seed=7)
    below = later.mean(axis=0) / (permits / first)
    assert below.mean() < 0.85
    assert (below < 1).mean() > 0.8


def table(first, second, third, fourth):
    rows = np.array([first, second, third, fourth], dtype=float)
    return odds.Table("Salt", 2025, np.arange(rows.shape[1]), rows)


def test_fit_finds_backups_that_step_a_day_later():
    first = np.array([400.0, 100, 100, 100, 100, 100, 100, 100])
    found = odds.later(first, np.arange(8), CHOICES._replace(walkers=1.0))
    assert found[1][1] > found[1][0]
    stepped = Choices(1.0, 1.0, 0.0, (1.0, 1.0, 1.0), (1.0, 1.0, 1.0))
    counts = odds.later(first, np.arange(8), stepped) * first.sum()
    fitted = odds.fit([table(*counts)])
    assert fitted.walkers == 1.0
    assert fitted.forward == 1.0
    assert fitted.listed == (1.0, 1.0, 1.0)


def test_fit_finds_backups_spread_like_first_choices():
    first = np.array([400.0, 100, 50, 300, 100, 20, 100, 10])
    counts = np.array([first] * 4)
    fitted = odds.fit([table(*counts)])
    assert fitted.walkers == 0.0
    assert fitted.flatten == (1.0, 1.0, 1.0)


def test_tables_keep_days_with_launches():
    rows = [
        {
            "river": "Salt",
            "date": "2025-03-01",
            "first": "5",
            "second": "4",
            "third": "3",
            "fourth": "2",
            "launches": "2",
        },
        {
            "river": "Salt",
            "date": "2025-03-02",
            "first": "0",
            "second": "0",
            "third": "0",
            "fourth": "0",
            "launches": "0",
        },
        {
            "river": "Salt",
            "date": "2025-03-04",
            "first": "1",
            "second": "2",
            "third": "3",
            "fourth": "4",
            "launches": "1",
        },
    ]
    (found,) = odds.tables(rows)
    assert found.days.tolist() == [0, 3]
    assert found.counts[:, 1].tolist() == [1, 2, 3, 4]


def row(date, river, applications, permits):
    return {
        "date": date,
        "river": river,
        "applications": str(applications),
        "permits": str(permits),
    }


def test_season_odds_use_lottery_dates_only():
    rows = [
        row("2025-07-07", "Selway", 100, 1),
        row("2025-07-08", "Selway", 98.5, 1),
        row("2025-10-01", "Selway", 0, 3),
    ]
    assert season_odds(rows) == {("Selway", 2025): pytest.approx(2 / 198.5)}


def test_season_odds_without_permits():
    assert season_odds([row("2025-07-07", "Rogue", 50, 0)]) == {("Rogue", 2025): None}


SALT_FACTORS = {0: 1.5, 1: 1.0, 2: 0.9, 3: 1.0, 4: 1.1, 5: 0.6, 6: 0.9}


def salt_season(year, level, permits=4.0, factors=SALT_FACTORS):
    """A Salt season whose applications rise each week, times weekday factors."""
    start, end = seasons.season("Salt", year)
    past = {}
    for offset in range((end - start).days + 1):
        date = start + datetime.timedelta(offset)
        past[date] = level * (1 + offset // 7) * factors[date.weekday()], permits
    return past


def test_weekday_effect_recovers_factors():
    past = salt_season(2024, 50) | salt_season(2025, 80)
    effect = weekday_effect("Salt", {date: a for date, (a, _) in past.items()})
    ratio = {k: effect[k] / SALT_FACTORS[k] for k in effect}
    assert max(ratio.values()) == pytest.approx(min(ratio.values()))


def test_launch_odds_scale_to_the_latest_season():
    past = salt_season(2024, 50, permits=2.0) | salt_season(2025, 100)
    launches = launch_odds("Salt", past, 2025)
    latest = salt_season(2025, 100)
    for launch in launches:
        applications, permits = latest[launch["date"]]
        assert launch["applications"] == pytest.approx(applications, abs=0.05)
        assert launch["permits"] == pytest.approx(permits)
        assert launch["share"] == pytest.approx(permits / applications, abs=1e-4)
        assert 0 < launch["odds"] < launch["share"]
        assert len(launch["fills"].split()) == 20


def test_launch_odds_scale_is_the_latest_seasons_overall_odds():
    past = salt_season(2024, 50) | salt_season(2025, 100)
    past[datetime.date(2025, 3, 1)] = 300.0, 30.0
    latest = [launch for date, launch in past.items() if date.year == 2025]
    overall = sum(p for _, p in latest) / sum(a for a, _ in latest)
    scales = {launch["scale_2025"] for launch in launch_odds("Salt", past, 2027)}
    assert scales == {round(overall, 4)}


def test_launch_odds_interval_closes_when_seasons_agree():
    past = salt_season(2024, 50, permits=2.0) | salt_season(2025, 100)
    for launch in launch_odds("Salt", past, 2025):
        assert launch["odds_low"] == launch["odds"] == launch["odds_high"]


def test_launch_odds_interval_spans_seasons_that_differ():
    past = salt_season(2024, 50) | salt_season(2025, 100)
    past[datetime.date(2024, 3, 1)] = past[datetime.date(2024, 3, 1)][0], 8.0
    launch = launch_odds("Salt", past, 2025)[0]
    assert launch["odds_low"] < launch["odds"] < launch["odds_high"]


def test_launch_odds_moves_to_the_target_years_dates():
    launches = launch_odds("Salt", salt_season(2025, 100), 2027)
    assert launches[0]["date"] == datetime.date(2027, 3, 1)
    assert launches[0]["weekday"] == "Monday"


def test_launch_odds_skip_days_missing_from_most_seasons():
    past = salt_season(2023, 50) | salt_season(2024, 50) | salt_season(2025, 50)
    for year in (2023, 2024):
        del past[datetime.date(year, 3, 10)]
    dates = {launch["date"] for launch in launch_odds("Salt", past, 2025)}
    assert datetime.date(2025, 3, 10) not in dates
    assert datetime.date(2025, 3, 11) in dates


def test_outfitter_days_are_never_lottery_launches(monkeypatch):
    monkeypatch.setitem(config.OUTFITTER_LAUNCHES, "Salt", ((3, 10),))
    past = salt_season(2023, 50) | salt_season(2024, 50) | salt_season(2025, 50)
    dates = {launch["date"] for launch in launch_odds("Salt", past, 2025)}
    assert datetime.date(2025, 3, 10) not in dates


def test_a_river_with_outfitter_days_keeps_a_day_one_season_had(monkeypatch):
    monkeypatch.setitem(config.OUTFITTER_LAUNCHES, "Salt", ((3, 10),))
    past = salt_season(2023, 50) | salt_season(2024, 50) | salt_season(2025, 50)
    for year in (2023, 2024):
        del past[datetime.date(year, 3, 11)]
    dates = {launch["date"] for launch in launch_odds("Salt", past, 2025)}
    assert datetime.date(2025, 3, 11) in dates


def test_selway_has_62_private_launches_and_16_outfitter_days():
    start, end = seasons.season("Selway", 2027)
    assert (end - start).days + 1 - len(config.OUTFITTER_LAUNCHES["Selway"]) == 62
    assert len(set(config.OUTFITTER_LAUNCHES["Selway"])) == 16


def test_launch_odds_round_to_odds_digits(monkeypatch):
    monkeypatch.setattr(config, "ODDS_DIGITS", 2)
    past = salt_season(2024, 50, permits=3.0) | salt_season(2025, 70, permits=3.0)
    for launch in launch_odds("Salt", past, 2025):
        for key in ("share", "odds", "odds_low", "odds_high", "scale_2025"):
            assert launch[key] == round(launch[key], 2)


def test_launch_odds_without_permits():
    launches = launch_odds("Salt", salt_season(2025, 100, permits=0.0), 2025)
    blank = {"permits", "share", "odds", "odds_low", "odds_high", "fills"}
    blank.add("scale_2025")
    assert {launch[key] for launch in launches for key in blank} == {None}


def test_history_keeps_lottery_launches():
    rows = [
        row("2025-03-01", "Salt", 5, 1),
        row("2025-03-02", "Salt", 0, 1),
        row("2025-06-01", "Salt", 5, 1),
        row("2025-03-03", "Selway", 5, 1),
    ]
    assert history(rows, "Salt") == {datetime.date(2025, 3, 1): (5.0, 1.0)}


def test_past_odds_replay_each_season_with_its_own_applications_and_permits():
    start = seasons.season("Salt", 2024)[0]
    past = {
        start: (40.0, 2.0),
        start + datetime.timedelta(1): (4.0, 2.0),
        start + datetime.timedelta(2): (10.0, 0.0),
        seasons.season("Salt", 2025)[0]: (20.0, 1.0),
    }
    found = odds.past_odds("Salt", past, CHOICES, draws=40)
    by_date = {row["date"]: row["odds"] for row in found}
    assert [row["date"].year for row in found] == [2024, 2024, 2024, 2025]
    assert by_date[start + datetime.timedelta(1)] > by_date[start]
    assert by_date[start + datetime.timedelta(2)] == 0.0
    assert 0 < by_date[start] <= 2 / 40
