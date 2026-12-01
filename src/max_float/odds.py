"""Permit odds.

A lottery shuffles its applications into a line, then goes down it: each
application takes its first choice with a launch left. An application's choices
share its one place in line, so it wins if that place comes before the last of
its choices fills. A launch's **fill** is how far down the line that is, as a
share of the line, and its odds are its mean fill over replayed draws: the chance
an application listing it first wins it.

1. Applications vary by weekday. A Poisson model with a level for each week of
   each season and a factor for each weekday separates the two.
2. Each past launch is matched to the same day of the season, its applications
   divided by its weekday's factor, and its applications and permits scaled so
   its season's mean per launch matches the most recent season's.
3. A day of the season is a lottery launch if it was one in at least
   `config.LAUNCH_SHARE` of the river's past seasons, or, for a river in
   `config.OUTFITTER_LAUNCHES`, if it isn't one of its outfitters' days and was a
   lottery launch in any past season. Its expected first-choice applications are
   the day's mean applications times its own weekday's factor, and its permits
   the day's mean permits. Their ratio is its `share`: what its odds would be if
   only those who chose it first could win it.
4. `fit` learns how applications list their later choices from the Forest
   Service's demand tables in `config.DEMAND_CSV`, which count every launch's
   1st, 2nd, 3rd and 4th choices. RIDB counts first choices only.
5. `fills` replays the river's draw `config.LOTTERY_DRAWS` times: a field of
   applications like the expected one, listing later choices as `fit` found,
   shuffled, and its launches' fills recorded. A launch's odds are its mean fill,
   below its share, as some of its permits go to those who chose it later.
6. The odds' interval is the share's, which resamples the day's past seasons,
   times odds over share. The scale is the most recent season's overall odds: its
   permits over its applications.
"""

import csv
import datetime
import random
import sys
import zlib
from collections import defaultdict
from collections.abc import Iterable, Sequence
from statistics import fmean, quantiles
from typing import NamedTuple

import numpy as np

from max_float import config
from max_float.ingest import reservations, seasons

COLUMNS = [
    "date",
    "weekday",
    "river",
    "ridb_id",
    "applications",
    "permits",
    "share",
    "odds",
    "odds_low",
    "odds_high",
]

RANKS = ("first", "second", "third", "fourth")


class Choices(NamedTuple):
    """How applications list their choices after the first. `walkers` is the
    share whose each later choice is a step from the one before: a day later with
    chance `forward`, and each further day with chance `farther`. The rest choose
    each later launch by its first-choice demand to the power of that choice's
    `flatten`, under 1 for a flatter spread. `listed` is the share of applications
    with a 2nd, 3rd and 4th choice."""

    walkers: float
    forward: float
    farther: float
    flatten: tuple[float, ...]
    listed: tuple[float, ...]


class Table(NamedTuple):
    """One river's demand table for one season: its launch days, as days from its
    first, and each one's count of 1st, 2nd, 3rd and 4th choices, one row a rank."""

    river: str
    year: int
    days: np.ndarray
    counts: np.ndarray


def season_odds(rows: Iterable[dict[str, str]]) -> dict[tuple[str, int], float | None]:
    """Overall odds per (river, season) from launch rows like applications.csv.

    Odds are the permits on lottery dates, those with at least one application,
    over the applications. None when a river has no permits on its lottery dates.
    """
    permits: dict[tuple[str, int], int] = defaultdict(int)
    applications: dict[tuple[str, int], float] = defaultdict(float)
    for row in rows:
        if float(row["applications"]) > 0:
            key = row["river"], int(row["date"][:4])
            applications[key] += float(row["applications"])
            permits[key] += int(row["permits"])
    return {
        key: permits[key] / applications[key] if permits[key] else None
        for key in applications
    }


def day(river: str, date: datetime.date) -> int:
    """Days from the river's first lottery launch that year."""
    return (date - seasons.season(river, date.year)[0]).days


def history(
    rows: Iterable[dict[str, str]], river: str
) -> dict[datetime.date, tuple[float, float]]:
    """Applications and permits for the river's past lottery launches: those in
    its season with at least one application."""
    found = {}
    for row in rows:
        date = datetime.date.fromisoformat(row["date"])
        lottery = row["river"] == river and float(row["applications"])
        if lottery and seasons.in_season(river, date):
            found[date] = float(row["applications"]), float(row["permits"])
    return found


def weekday_effect(
    river: str, applications: dict[datetime.date, float], tolerance: float = 1e-10
) -> dict[int, float]:
    """Each weekday's factor on applications (Monday is 0), averaging 1 over the
    launches, with a level for each week of each season."""
    week = {date: (date.year, day(river, date) // 7) for date in applications}
    effect = {date.weekday(): 1.0 for date in applications}
    while True:
        level: dict[tuple[int, int], float] = defaultdict(float)
        weight: dict[tuple[int, int], float] = defaultdict(float)
        for date, count in applications.items():
            level[week[date]] += count
            weight[week[date]] += effect[date.weekday()]
        totals: dict[int, float] = defaultdict(float)
        expected: dict[int, float] = defaultdict(float)
        for date, count in applications.items():
            totals[date.weekday()] += count
            expected[date.weekday()] += level[week[date]] / weight[week[date]]
        new = {weekday: totals[weekday] / expected[weekday] for weekday in effect}
        mean = fmean(new[date.weekday()] for date in applications)
        new = {weekday: factor / mean for weekday, factor in new.items()}
        done = max(abs(new[weekday] - effect[weekday]) for weekday in effect)
        effect = new
        if done < tolerance:
            return effect


def interval(launches: list[tuple[float, float]]) -> tuple[float, float]:
    """`config.INTERVAL` percent bootstrap interval of permits over applications,
    from `config.DRAWS` resamples of the (applications, permits) launches."""
    rng = random.Random(0)
    odds = []
    for _ in range(config.DRAWS):
        sample = rng.choices(launches, k=len(launches))
        odds.append(min(1.0, sum(p for _, p in sample) / sum(a for a, _ in sample)))
    cuts = quantiles(odds, n=100)
    tail = (100 - config.INTERVAL) // 2
    return cuts[tail - 1], cuts[-tail]


def tables(rows: Iterable[dict[str, str]]) -> list[Table]:
    """The demand tables in rows like `config.DEMAND_CSV`'s, one per river and
    season, leaving out days with no launches."""
    found: dict[tuple[str, int], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if int(row["launches"]):
            found[row["river"], int(row["date"][:4])].append(row)
    out = []
    for (river, year), launches in sorted(found.items()):
        dates = sorted(datetime.date.fromisoformat(row["date"]) for row in launches)
        by_date = {row["date"]: row for row in launches}
        counts = np.array(
            [[float(by_date[str(date)][rank]) for date in dates] for rank in RANKS]
        )
        days = np.array([(date - dates[0]).days for date in dates])
        out.append(Table(river, year, days, counts))
    return out


def steps(days: np.ndarray, forward: float, farther: float) -> np.ndarray:
    """Where a step from each launch day goes, one row a day: s days later with
    chance forward·(1 − farther)·farther^(s−1), or earlier with 1 − forward in
    place of forward, out to `config.LONGEST_STEP` days, over the launch days
    there are. A row with none there is all 0."""
    gap = days[None, :] - days[:, None]
    far = np.abs(gap)
    weight = np.where(
        (far >= 1) & (far <= config.LONGEST_STEP),
        (1 - farther) * farther ** np.maximum(far - 1, 0),
        0.0,
    )
    weight *= np.where(gap > 0, forward, 1 - forward)
    total = weight.sum(axis=1, keepdims=True)
    return np.divide(weight, total, out=np.zeros_like(weight), where=total > 0)


def spread(first: np.ndarray, power: float) -> np.ndarray:
    """Where those who don't step choose a later launch: first-choice demand to
    `power`, as shares."""
    found = np.where(first > 0, first, 0.0) ** power
    return found / found.sum()


def walked(first: np.ndarray, move: np.ndarray, ranks: int) -> list[np.ndarray]:
    """The shares of the 1st to `ranks`th choices on each launch among applications
    that step: the first by first-choice demand, then a step at a time. A step
    from a day with nowhere to go stays put, which only the replay corrects."""
    share = first / first.sum()
    out = [share]
    stay = move.sum(axis=1) == 0
    for _ in range(1, ranks):
        share = share @ move + np.where(stay, share, 0.0)
        out.append(share)
    return out


def later(first: np.ndarray, days: np.ndarray, choices: Choices) -> np.ndarray:
    """Expected shares of each rank's choices on each launch, one row a rank from
    the first, from first-choice demand."""
    ranks = len(choices.flatten) + 1
    walk = walked(first, steps(days, choices.forward, choices.farther), ranks)
    rows = [walk[0]] + [
        choices.walkers * walk[rank] + (1 - choices.walkers) * spread(first, power)
        for rank, power in enumerate(choices.flatten, 1)
    ]
    return np.array(rows)


def fit(found: Sequence[Table]) -> Choices:
    """The choices that best explain the tables' 2nd, 3rd and 4th choices from
    their first: the most likely on a grid, where each rank's flatten is fitted on
    its own for each walkers, forward and farther. `listed` is the mean share of
    applications with each later choice."""
    grid = config.CHOICE_GRID
    powers = np.array(grid["flatten"])
    ranks = len(RANKS)
    jumps = [[spread(table.counts[0], power) for power in powers] for table in found]
    best = None
    for forward in grid["forward"]:
        for farther in grid["farther"]:
            walks = [
                walked(table.counts[0], steps(table.days, forward, farther), ranks)
                for table in found
            ]
            for walkers in grid["walkers"]:
                score, flatten = 0.0, []
                for rank in range(1, ranks):
                    each = [
                        sum(
                            float(
                                table.counts[rank]
                                @ np.log(
                                    np.maximum(
                                        walkers * walk[rank] + (1 - walkers) * jump,
                                        1e-12,
                                    )
                                )
                            )
                            for table, walk, jump in zip(
                                found, walks, [js[at] for js in jumps], strict=True
                            )
                        )
                        for at in range(len(powers))
                    ]
                    at = int(np.argmax(each))
                    score += each[at]
                    flatten.append(float(powers[at]))
                if best is None or score > best[0]:
                    best = score, walkers, forward, farther, tuple(flatten)
    _, walkers, forward, farther, flatten = best
    listed = tuple(
        round(
            fmean(table.counts[rank].sum() / table.counts[0].sum() for table in found),
            4,
        )
        for rank in range(1, ranks)
    )
    return Choices(walkers, forward, farther, flatten, listed)


def field(
    rng: np.random.Generator,
    first: np.ndarray,
    days: np.ndarray,
    choices: Choices,
    count: int,
) -> np.ndarray:
    """A field of applications like the expected one: one row each, its choices'
    launch indexes in order, −1 past its last. As many as first-choice
    applications, rounded, each first choice drawn by its demand."""
    size = round(float(first.sum()))
    share = first / first.sum()
    out = np.full((size, count), -1)
    if not size:
        return out
    out[:, 0] = rng.choice(len(first), size=size, p=share)
    walker = rng.random(size) < choices.walkers
    move = np.cumsum(steps(days, choices.forward, choices.farther), axis=1)
    going = np.ones(size, dtype=bool)
    kept = 1.0
    for rank in range(1, count):
        listed = choices.listed[rank - 1]
        going &= rng.random(size) < listed / kept
        kept = listed
        jump = np.cumsum(spread(first, choices.flatten[rank - 1]))
        before = out[:, rank - 1]
        stepped = (move[before] < rng.random(size)[:, None]).sum(axis=1)
        can = walker & (move[before, -1] > 0)
        picked = np.where(can, stepped, np.searchsorted(jump, rng.random(size)))
        for _ in range(config.REDRAWS):
            again = (picked[:, None] == out[:, :rank]).any(axis=1)
            if not again.any():
                break
            picked[again] = np.searchsorted(jump, rng.random(int(again.sum())))
        again = (picked[:, None] == out[:, :rank]).any(axis=1)
        out[:, rank] = np.where(going & ~again, np.minimum(picked, len(first) - 1), -1)
        going &= ~again
    return out


def replay(
    rng: np.random.Generator, applications: np.ndarray, capacity: np.ndarray
) -> np.ndarray:
    """One draw: the applications shuffled, each taking its first choice with a
    launch left. Each launch's fill, the share of the line down to the application
    that took its last launch, 1 if it never filled, or 0 if it had none."""
    size = len(applications)
    left = capacity.astype(int).copy()
    remaining = int(left.sum())
    filled = (left > 0).astype(float)
    if not size:
        return filled
    for place, listing in enumerate(applications[rng.permutation(size)].tolist(), 1):
        for choice in listing:
            if choice < 0:
                break
            if left[choice]:
                left[choice] -= 1
                remaining -= 1
                if not left[choice]:
                    filled[choice] = place / size
                break
        if not remaining:
            break
    return filled


def fills(
    first: np.ndarray,
    permits: np.ndarray,
    days: np.ndarray,
    choices: Choices,
    count: int,
    draws: int,
    seed: int,
) -> np.ndarray:
    """Each launch's fill in each of `draws` replayed draws, one row a draw. Each
    draw has a new field and each launch's permits rounded up or down at random,
    so that on average they're its permits."""
    rng = np.random.default_rng(seed)
    out = np.ones((draws, len(first)))
    whole = np.floor(permits)
    for index in range(draws):
        capacity = whole + (rng.random(len(permits)) < permits - whole)
        out[index] = replay(rng, field(rng, first, days, choices, count), capacity)
    return out


def best_of(listed: np.ndarray) -> np.ndarray:
    """An application's chance of winning in each draw: the latest fill of its
    choices, one row a choice."""
    return np.max(listed, axis=0)


def gains(listed: np.ndarray) -> np.ndarray:
    """The chance an application wins each of its choices, in each draw: how much
    later each fills than every choice before it, or 0, one row a choice in
    order."""
    before = np.maximum.accumulate(listed, axis=0)
    out = listed.copy()
    out[1:] = np.maximum(listed[1:] - before[:-1], 0.0)
    return out


def party_odds(applications: Iterable[np.ndarray]) -> float:
    """The chance at least one of several applications wins, each given as its
    choices' fills, one row a choice in order. Applications have their own places
    in line, so in each draw they win or not independently, but draws of the same
    lotteries are shared. 0 with none."""
    losing = np.ones(1)
    for listed in applications:
        losing = losing * (1 - best_of(np.atleast_2d(listed)))
    return float(1 - losing.mean())


def launch_odds(
    river: str,
    past: dict[datetime.date, tuple[float, float]],
    year: int,
    choices: Choices,
    draws: int = config.LOTTERY_DRAWS,
) -> list[dict[str, object]]:
    """Expected applications, permits, share and odds for each of the river's
    lottery launches in `year`, at the most recent season's level, with the odds'
    interval, `fills` from `draws` replayed draws and `scale_{latest year}`, that
    season's overall odds. All but applications are None when the river's most
    recent season has no permits."""
    effect = weekday_effect(river, {date: a for date, (a, _) in past.items()})
    neutral = {date: (a / effect[date.weekday()], p) for date, (a, p) in past.items()}
    by_year: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for date, launch in neutral.items():
        by_year[date.year].append(launch)
    means = {
        y: (fmean(a for a, _ in launches), fmean(p for _, p in launches))
        for y, launches in by_year.items()
    }
    latest = max(means)
    latest_a, latest_p = means[latest]
    recent = [launch for date, launch in past.items() if date.year == latest]
    total_p = sum(p for _, p in recent)
    scale = total_p / sum(a for a, _ in recent) if total_p else None
    by_day: dict[int, list[tuple[float, float | None]]] = defaultdict(list)
    for date, (a, p) in neutral.items():
        mean_a, mean_p = means[date.year]
        scaled = p * latest_p / mean_p if mean_p else None
        by_day[day(river, date)].append((a * latest_a / mean_a, scaled))
    start, end = seasons.season(river, year)
    outfitters = config.OUTFITTER_LAUNCHES.get(river)
    out = []
    for offset in range((end - start).days + 1):
        date = start + datetime.timedelta(offset)
        launches = by_day[offset]
        if outfitters is None:
            lottery = len(launches) >= config.LAUNCH_SHARE * len(means)
        else:
            lottery = bool(launches) and (date.month, date.day) not in outfitters
        if not lottery or date.weekday() not in effect:
            continue
        factor = effect[date.weekday()]
        applications = factor * fmean(a for a, _ in launches)
        drawn = [(factor * a, p) for a, p in launches if p is not None]
        permits = share = low = high = None
        if latest_p and drawn:
            permits = fmean(p for _, p in drawn)
            share = min(1.0, permits / applications)
            low, high = interval(drawn)
        out.append(
            {
                "date": date,
                "weekday": date.strftime("%A"),
                "river": river,
                "applications": round(applications, 1),
                "permits": None if permits is None else round(permits, 2),
                "share": share,
                "odds": None,
                "odds_low": low,
                "odds_high": high,
                "fills": None,
                f"scale_{latest}": None
                if scale is None
                else round(scale, config.ODDS_DIGITS),
            }
        )
    if latest_p and out:
        rules = config.LOTTERY_RULES.get(river, {})
        count = min(
            rules.get("choices_per_application") or config.DEFAULT_CHOICES,
            len(choices.flatten) + 1,
        )
        drawn = fills(
            np.array([launch["applications"] for launch in out]),
            np.array([launch["permits"] or 0.0 for launch in out]),
            np.array([(launch["date"] - start).days for launch in out]),
            choices,
            count,
            draws,
            zlib.crc32(f"{river} {year}".encode()),
        )
        for launch, filled in zip(out, drawn.T, strict=True):
            if launch["share"] is None:
                continue
            odds = float(filled.mean())
            ratio = odds / launch["share"] if launch["share"] else 0.0
            launch["odds"] = odds
            launch["odds_low"] = min(1.0, launch["odds_low"] * ratio)
            launch["odds_high"] = min(1.0, launch["odds_high"] * ratio)
            launch["fills"] = " ".join(f"{fill:.6g}" for fill in filled)
    for launch in out:
        for key in ("share", "odds", "odds_low", "odds_high"):
            if launch[key] is not None:
                launch[key] = round(launch[key], config.ODDS_DIGITS)
    return out


PAST_COLUMNS = ["date", "weekday", "river", "applications", "permits", "odds"]


def past_odds(
    river: str,
    past: dict[datetime.date, tuple[float, float]],
    choices: Choices,
    draws: int = config.PAST_DRAWS,
) -> list[dict[str, object]]:
    """Each of the river's past lottery launches with its odds that season: its
    mean fill over `draws` replays of that season's own draw, with its own
    first-choice applications and permits, and later choices listed as `fit`
    found."""
    rules = config.LOTTERY_RULES.get(river, {})
    count = min(
        rules.get("choices_per_application") or config.DEFAULT_CHOICES,
        len(choices.flatten) + 1,
    )
    out = []
    for year in sorted({date.year for date in past}):
        dates = sorted(date for date in past if date.year == year)
        first = np.array([past[date][0] for date in dates])
        permits = np.array([past[date][1] for date in dates])
        drawn = fills(
            first,
            permits,
            np.array([day(river, date) for date in dates]),
            choices,
            count,
            draws,
            zlib.crc32(f"{river} {year}".encode()),
        )
        out += [
            {
                "date": date,
                "weekday": date.strftime("%A"),
                "river": river,
                "applications": round(applications, 1),
                "permits": round(permits, 2),
                "odds": round(float(filled.mean()), config.ODDS_DIGITS),
            }
            for date, filled, (applications, permits) in zip(
                dates, drawn.T, (past[date] for date in dates), strict=True
            )
        ]
    return out


def main(year: int = config.YEAR) -> None:
    """Fit how applications list later choices, then write odds for every
    river's lottery launches in `year`, and for its past seasons' launches."""
    with config.CLEANED_CSV.open(newline="") as file:
        rows = list(csv.DictReader(file))
    with config.DEMAND_CSV.open(newline="") as file:
        choices = fit(tables(csv.DictReader(file)))
    print(choices)
    out = [
        launch | {"ridb_id": ridb_id}
        for river, ridb_id in config.RIVERS.items()
        for launch in launch_odds(river, history(rows, river), year, choices)
    ]
    scales = sorted(
        {key for launch in out for key in launch if key.startswith("scale_")}
    )
    reservations.write(out, config.ODDS_CSV, COLUMNS + scales + ["fills"])
    past = [
        launch
        for river in config.RIVERS
        for launch in past_odds(river, history(rows, river), choices)
    ]
    reservations.write(past, config.PAST_ODDS_CSV, PAST_COLUMNS)


if __name__ == "__main__":
    main(*(int(arg) for arg in sys.argv[1:]))
