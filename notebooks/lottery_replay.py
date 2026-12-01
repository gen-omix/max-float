"""The figures and numbers in README.md's "How the odds work".

    uv run python notebooks/lottery_replay.py

Reads data/applications_cleaned.csv and data/manual/demand.csv, and writes PNGs
to docs/lottery/. Takes a few minutes, most of it the planner comparison.
"""

import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
import matplotlib.dates

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from max_float import config, odds, plan
from max_float.graph import subgraph as sg

OUT = Path("docs/lottery")
NEW, OLD, OTHER = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
RIVER = "Middle Fork Salmon"
EXAMPLES = {
    "Jul 7, 8, 9, 10": ["07-07", "07-08", "07-09", "07-10"],
    "Jun 23, Jul 14, Aug 4, Aug 25": ["06-23", "07-14", "08-04", "08-25"],
    "Jul 7, 8, 9 and Aug 28": ["07-07", "07-08", "07-09", "08-28"],
    "Aug 26, 27, 28, 29": ["08-26", "08-27", "08-28", "08-29"],
}
plt.rcParams.update(
    {
        "font.size": 11,
        "axes.edgecolor": GRID,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.titlecolor": INK,
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 150,
    }
)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def forecast():
    """The fitted choices and the Middle Fork's 2027 launches with their fills."""
    with config.DEMAND_CSV.open() as file:
        tables = odds.tables(csv.DictReader(file))
    choices = odds.fit(tables)
    with config.CLEANED_CSV.open() as file:
        rows = list(csv.DictReader(file))
    found = [
        launch
        for launch in odds.launch_odds(RIVER, odds.history(rows, RIVER), 2027, choices)
        if launch["odds"] is not None
    ]
    for launch in found:
        launch["fills"] = np.array([float(x) for x in launch["fills"].split()])
    return tables, choices, found, rows


def old_odds(launches):
    return 1 - np.prod([1 - launch["share"] for launch in launches])


def new_odds(launches):
    return odds.party_odds([np.array([launch["fills"] for launch in launches])])


def figure_line(found):
    """One replayed draw: where each date runs out, as a share of the line."""
    by_day = {str(launch["date"])[5:]: launch for launch in found}
    days = ["05-29", "06-23", "06-28", "07-04", "07-07", "07-08", "07-09"]
    days += ["07-10", "07-20", "08-04", "08-15", "08-26", "08-28"]
    draw = 7
    fills = [by_day[day]["fills"][draw] * 100 for day in days]
    mine = set(EXAMPLES["Jul 7, 8, 9, 10"])
    fig, ax = plt.subplots(figsize=(8, 4.6))
    labels = [by_day[day]["date"].strftime("%b %-d") for day in days]
    colors = [NEW if day in mine else "#b8b8b8" for day in days]
    ax.barh(labels, fills, color=colors, height=0.6)
    place = 0.9
    ax.axvline(place, color=INK, lw=1.5, ls="--")
    ax.text(place + 0.05, -0.5, "your place in line", color=INK, va="bottom")
    ax.invert_yaxis()
    ax.set_xlabel("How far down the shuffled line each date's last permit goes (%)")
    ax.set_title("One replay of the 2027 Middle Fork draw", pad=22)
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "line.png")


def figure_tickets(found):
    by_day = {str(launch["date"])[5:]: launch for launch in found}
    names = list(EXAMPLES)
    old = [old_odds([by_day[d] for d in EXAMPLES[n]]) * 100 for n in names]
    new = [new_odds([by_day[d] for d in EXAMPLES[n]]) * 100 for n in names]
    fig, ax = plt.subplots(figsize=(8, 4))
    y = np.arange(len(names))
    ax.barh(
        y - 0.19, old, 0.36, color=OLD, label="Each choice as its own ticket (before)"
    )
    ax.barh(y + 0.19, new, 0.36, color=NEW, label="Replaying the draw (now)")
    for row, (a, b) in enumerate(zip(old, new, strict=True)):
        ax.text(a + 0.3, row - 0.19, f"{a:.1f}%", va="center", color=INK, fontsize=10)
        ax.text(b + 0.3, row + 0.19, f"{b:.1f}%", va="center", color=INK, fontsize=10)
    ax.set_yticks(y, [f"Choices: {n}" for n in names])
    ax.invert_yaxis()
    ax.set_xlabel("Chance one application wins a 2027 Middle Fork permit (%)")
    ax.set_title("Four choices aren't four tickets")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.18), ncol=2)
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "tickets.png")
    return dict(zip(names, zip(old, new, strict=True), strict=True))


def figure_backups(tables, choices):
    table = next(t for t in tables if t.river == RIVER)
    first = table.counts[0]
    model = odds.later(first, table.days, choices)
    rank = 3
    total = table.counts[rank].sum()
    same = first / first.sum() * total
    x = table.days
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(x, table.counts[rank], color=NEW, lw=2, label="4th choices, as published")
    ax.plot(x, model[rank] * total, color=OTHER, lw=2, label="Model")
    ax.plot(
        x, same, color=OLD, lw=2, ls="--", label="If 4th choices followed 1st choices"
    )
    ticks = [0, 34, 65, 96]
    ax.set_xticks(ticks, ["May 28", "Jul 1", "Aug 1", "Sep 1"])
    ax.set_ylabel("Applications")
    ax.set_title("Where 2025 Middle Fork applicants put their 4th choice")
    ax.legend(frameon=False)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "backups.png")


def misplaced(tables, choices):
    """Share of 2nd-4th choices on the wrong date, held out by river."""
    out = {}
    for held in tables:
        fitted = odds.fit([t for t in tables if t is not held])
        for name, used in (("model", fitted), ("same as 1st", None)):
            wrong = []
            for rank in range(1, 4):
                actual = held.counts[rank] / held.counts[rank].sum()
                if used is None:
                    guess = held.counts[0] / held.counts[0].sum()
                else:
                    guess = odds.later(held.counts[0], held.days, used)[rank]
                wrong.append(np.abs(actual - guess).sum() / 2)
            out[held.river, name] = float(np.mean(wrong))
    return out


def figure_dates(found):
    dates = [launch["date"] for launch in found]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(
        dates,
        [launch["share"] * 100 for launch in found],
        color=OLD,
        lw=2,
        label="Permits ÷ first choices (before)",
    )
    ax.plot(
        dates,
        [launch["odds"] * 100 for launch in found],
        color=NEW,
        lw=2,
        label="Replayed odds (now)",
    )
    ax.set_ylabel("Odds, listed first (%)")
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b %-d"))
    ax.set_title("Each 2027 Middle Fork date, before and now")
    ax.legend(frameon=False)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "dates.png")


def figure_check(found, choices):
    """Predicted winners over a whole field like the expected one."""
    first = np.array([launch["applications"] for launch in found])
    days = np.array([(launch["date"] - found[0]["date"]).days for launch in found])
    field = odds.field(np.random.default_rng(1), first, days, choices, 4)
    shares = np.array([launch["share"] for launch in found])
    fills = np.array([launch["fills"] for launch in found])
    old = new = 0.0
    for row in field.tolist():
        listed = [c for c in row if c >= 0]
        old += 1 - np.prod(1 - shares[listed])
        new += odds.best_of(fills[listed]).mean()
    permits = sum(launch["permits"] for launch in found)
    fig, ax = plt.subplots(figsize=(8, 3))
    labels = ["Before", "Now", "Permits there are"]
    values = [old, new, permits]
    ax.barh(labels, values, color=[OLD, NEW, "#8a8a8a"], height=0.55)
    for row, value in enumerate(values):
        ax.text(value + 15, row, f"{value:,.0f}", va="center", color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("Winners, adding up every 2027 Middle Fork application's odds")
    ax.set_title("Do the odds add up to the permits?")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "check.png")
    return old, new, permits


PRIORITIES = {
    "even": sg.Priority(1, 1, 1, 1),
    "odds first": sg.Priority(3, 1, 1, 1),
    "conditions first": sg.Priority(1, 3, 3, 0),
    "odds only": sg.Priority(1, 0, 0, 0),
}


def party(rng, found, size, priority):
    """A made-up party: liked flows and temperatures around a random part of the
    season, a few blocked stretches each, and noise."""
    count = len(found)
    flow_at, flow_wide = rng.uniform(0, count), rng.uniform(count / 6, count / 2)
    temp_at, temp_wide = rng.uniform(0, count), rng.uniform(count / 6, count / 2)
    weekday = [rng.choice([1.0, 1 / 3]) for _ in range(7)]
    names = [f"P{i}" for i in range(size)]
    away = {name: set() for name in names}
    for name in names:
        for _ in range(rng.randint(0, 4)):
            start = rng.randrange(count)
            away[name] |= set(range(start, start + rng.randint(3, 15)))
    out = []
    for i, launch in enumerate(found):
        flow = max(0.05, float(np.exp(-(((i - flow_at) / flow_wide) ** 2))))
        temp = max(0.05, float(np.exp(-(((i - temp_at) / temp_wide) ** 2))))
        free = [name for name in names if i not in away[name]]
        if free and flow >= 0.2 and temp >= 0.2:
            out.append(
                {
                    "river": RIVER,
                    "lottery": RIVER,
                    "choices": 4,
                    "per_person": 1,
                    "date": launch["date"],
                    "odds": launch["odds"],
                    "applications": launch["applications"],
                    "fills": list(launch["fills"]),
                    "flow_match": flow,
                    "temperature_match": temp,
                    "weekday_match": weekday[launch["date"].weekday()],
                    "priority": priority,
                    "party_priority": priority,
                    "noise": rng.uniform(0.8, 1.2),
                    "applicants": free,
                }
            )
    return out


def scored(applications, launches, priority, order):
    by_launch = {launch["date"]: launch for launch in launches}
    groups = defaultdict(list)
    for each in applications:
        groups[each.applicant].append(by_launch[each.date])
    groups = {name: order(found) for name, found in groups.items()}
    held = Counter(launch["date"] for found in groups.values() for launch in found)
    held = {(RIVER, date): n for date, n in held.items()}
    won = {name: plan.chances(found, held) for name, found in groups.items()}
    any_permit = plan.plan_worth(rows.sum(axis=0) for rows in won.values())
    worth = plan.plan_worth(
        np.minimum(
            sum(
                plan.worth(launch, priority) * row
                for launch, row in zip(groups[name], rows, strict=True)
            ),
            1 - 1e-9,
        )
        for name, rows in won.items()
    )
    return any_permit, worth


def compare_planners(found, parties=120):
    """The flow as it was, with its choices reordered, and reordered with a swap,
    each scored by the replayed draws."""
    rng = random.Random(0)
    gains = defaultdict(list)
    for _ in range(parties):
        priority = PRIORITIES[rng.choice(list(PRIORITIES))]
        launches = party(rng, found, rng.choice([1, 2, 3, 4, 6]), priority)
        if len(launches) < 6:
            continue
        config.PLAN_SWEEPS = 0
        flow = plan.solve(launches)
        config.PLAN_SWEEPS = 1
        swapped = plan.solve(launches)

        def by_best(found, priority=priority):
            return sorted(found, key=lambda launch: plan.best(launch, priority))

        def by_worth(found, priority=priority):
            return plan.ordered(found, lambda _: priority)

        before = scored(flow, launches, priority, by_best)
        for name, (applications, order) in {
            "Reorder choices": (flow, by_worth),
            "Reorder, then swap once": (swapped, by_worth),
        }.items():
            after = scored(applications, launches, priority, order)
            gains[name, "permit"].append(after[0] / before[0] - 1)
            gains[name, "worth"].append(after[1] / before[1] - 1)
    found = {key: 100 * float(np.mean(values)) for key, values in gains.items()}
    names = ["Reorder choices", "Reorder, then swap once"]
    fig, ax = plt.subplots(figsize=(8, 3.2))
    y = np.arange(len(names))
    permit = [found[name, "permit"] for name in names]
    worth = [found[name, "worth"] for name in names]
    ax.barh(y - 0.19, permit, 0.36, color=NEW, label="Chance of at least one permit")
    ax.barh(
        y + 0.19,
        worth,
        0.36,
        color=OTHER,
        label="Chance of a permit in conditions you like",
    )
    for row, (a, b) in enumerate(zip(permit, worth, strict=True)):
        ax.text(a + 0.3, row - 0.19, f"+{a:.1f}%", va="center", color=INK, fontsize=10)
        ax.text(b + 0.3, row + 0.19, f"+{b:.1f}%", va="center", color=INK, fontsize=10)
    ax.set_yticks(y, names)
    ax.invert_yaxis()
    ax.set_xlabel("Better than the plan as it was, on average over made-up parties (%)")
    ax.set_title("What fixing the plan's order and picks gains")
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.28), ncol=2)
    ax.set_xlim(0, max(worth) * 1.15)
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "planner.png")
    return found, len(gains[names[0], "permit"])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tables, choices, found, _ = forecast()
    print("choices:", choices)
    figure_line(found)
    print("tickets (before, now):", figure_tickets(found))
    figure_backups(tables, choices)
    print("misplaced, held out:", misplaced(tables, choices))
    figure_dates(found)
    shares = np.array([launch["share"] for launch in found])
    print("odds over share, median:", np.median([l["odds"] for l in found] / shares))
    print("winners (before, now, permits):", figure_check(found, choices))
    print("planners:", compare_planners(found))


if __name__ == "__main__":
    main()
