"""The plan: which applicant applies for which launch, and in what order. A
min-cost flow over the party's subgraph picks the launches, then each application
is put in order and polished against replayed draws.

    source → application → launch → place → river → sink

An application is one applicant in one lottery, and holds as many launches as the
lottery allows. A launch has a place for each applicant free for it, so the whole
party can apply for the same launch. Its first place costs what one application is
worth, and each place after costs what one more adds, which is never more: the
party's own applications share the launch's permits. Every cost is zero or less, so
the cheapest maximum flow fills every application with the launches worth most at
the priority, together where that's worth most. It's solved twice: first at the
party's priority, which sets how many launches each river gets, then at each
river's own priority with that share fixed, so a river's priority changes which
launches it gets, never how many.

The flow counts each choice as if it were drawn on its own. It isn't: a lottery
lines its applications up at random and each takes its first choice with a launch
left, so an application's choices share its one place in line, and it wins if that
place comes before the last of its choices fills (see `odds`). So the flow's
launches are then put in order and polished against the river's replayed draws. A
launch's **worth** is what winning it is worth: its flow, temperature and weekday
matches, each to the power of its share of the priority over odds', times the
party's noise for it. In each draw an application is worth the chance it wins
each of its choices times that choice's worth, added up, and listing its choices
from most worth to least is never worse. A plan is worth one less the mean, over
draws, of the product of one less what each application is worth: with all four
rated the same, the chance of at least one permit in matching conditions. With
odds rated Not, a choice is worth its score whatever its odds. Then, for each
choice in turn, `config.PLAN_SWEEPS` times, it's swapped for the launch on the
same river that adds most to the plan, if any adds more. Nothing here is stored.
"""

import datetime
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from math import log
from typing import NamedTuple

import networkx as nx
import numpy as np

from max_float import config
from max_float.graph import subgraph as sg
from max_float.odds import gains

SOURCE, SINK = "source", "sink"

# A plan's worth is compared to this many decimal places, so that what's left of a
# difference after rounding counts as a tie and a swap needs to add more.
CLOSE = 12

Key = tuple[str, object, int]

# Costs are integers for the solver: the log of one less the launch's value, to a
# trillionth, then its odds to a thousandth and its day of the season, so that ties
# break the way `best` sorts. Values under a trillionth, which a lopsided priority
# can give, tie on the first and are told apart by odds.
SCALE = 10**12
TIES = 1_000
NEARLY_ONE = 1 - 1e-9


class Application(NamedTuple):
    """One of a party's applications: who applies for which launch, as which
    choice on their application."""

    applicant: str
    river: str
    date: datetime.date
    choice: int


def score(launch: sg.Launch, priority: sg.Priority | None = None) -> float:
    """A launch's score at a priority, by default its river's: its odds, flow
    match, temperature match and weekday match, each to the power of its share of
    the priority."""
    odds, flow, temperature, weekday = (
        launch["priority"] if priority is None else priority
    )
    total = odds + flow + temperature + weekday
    return (
        launch["odds"] ** (odds / total)
        * launch["flow_match"] ** (flow / total)
        * launch["temperature_match"] ** (temperature / total)
        * launch.get("weekday_match", 1.0) ** (weekday / total)
    )


def best(launch: sg.Launch, priority: sg.Priority | None = None) -> tuple:
    """Sorts launches best first at a priority: by score, then odds, then date."""
    return (-score(launch, priority), -launch["odds"], launch["date"])


def diluted(launch: sg.Launch, held: int = 1) -> float:
    """The odds of one of a party's `held` applications for a launch. The launch's
    odds are for one application among those expected, and each further one of the
    party's joins them: p · applications / (applications + held − 1). A launch
    with no expected applications keeps its odds."""
    applications = launch.get("applications")
    if held < 2 or not applications:
        return launch["odds"]
    return launch["odds"] * applications / (applications + held - 1)


def value(launch: sg.Launch, priority: sg.Priority, held: int = 1) -> float:
    """What a launch is worth in the plan at a priority with `held` of the party's
    applications: p·f^a·t^b·d^c, with p the party's odds of winning it, f, t and d
    its flow, temperature and weekday matches, and a, b and c their shares of the
    priority over odds', so that 1 − ∏(1 − value) over a plan is its chance of at
    least one permit in matching conditions with all four rated the same. With
    one application it ranks launches as `best` does. With odds rated Not each
    application is worth the score, and odds only break ties. The party's noise
    for the launch multiplies what each application is worth."""
    odds, flow, temperature, weekday = priority
    noise = launch.get("noise", 1.0)
    if odds == 0:
        return 1 - (1 - min(1.0, score(launch, priority) * noise)) ** held
    return (
        (1 - (1 - min(1.0, diluted(launch, held) * noise)) ** held)
        * launch["flow_match"] ** (flow / odds)
        * launch["temperature_match"] ** (temperature / odds)
        * launch.get("weekday_match", 1.0) ** (weekday / odds)
    )


def costs(
    launch: sg.Launch, priority: sg.Priority, first: datetime.date, places: int
) -> list[int]:
    """The cost of each of a launch's places in turn: what one more application
    takes off log(1 − value), scaled to a whole number, with odds and then the date
    breaking ties. Zero or less, and never less than the place before."""
    odds = round(launch["odds"] * (TIES - 1))
    date = max(0, TIES - 1 - (launch["date"] - first).days)
    out, before, least = [], 0.0, None
    for held in range(1, places + 1):
        worth = max(before, min(value(launch, priority, held), NEARLY_ONE))
        adds = round((log(1 - before) - log(1 - worth)) * SCALE)
        least = adds if least is None else min(least, adds)
        out.append(-((least * TIES + odds) * TIES + date))
        before = worth
    return out


def cost(launch: sg.Launch, priority: sg.Priority, first: datetime.date) -> int:
    """The cost of a launch's first place."""
    return costs(launch, priority, first, 1)[0]


def network(
    launches: list[sg.Launch],
    priority_of: Callable[[sg.Launch], sg.Priority],
    shares: Mapping[str, int] | None = None,
) -> nx.DiGraph:
    """The flow network for these launches, costed at `priority_of` each. Each
    river's edge to the sink takes its share, or everything with no shares."""
    graph = nx.DiGraph()
    graph.add_nodes_from([SOURCE, SINK])
    first = min(launch["date"] for launch in launches)
    everything = sum(len(launch["applicants"]) for launch in launches)
    for index, launch in enumerate(launches):
        node = ("launch", index)
        river = ("river", launch["river"])
        if not graph.has_edge(river, SINK):
            share = everything if shares is None else shares.get(launch["river"], 0)
            graph.add_edge(river, SINK, capacity=share, weight=0)
        places = costs(launch, priority_of(launch), first, len(launch["applicants"]))
        for held, weight in enumerate(places, 1):
            place = ("place", index, held)
            graph.add_edge(node, place, capacity=1, weight=weight)
            graph.add_edge(place, river, capacity=1, weight=0)
        choices = launch["choices"] or config.DEFAULT_CHOICES
        holds = choices * (launch.get("per_person") or 1)
        for applicant in launch["applicants"]:
            application = ("application", applicant, launch["lottery"])
            if not graph.has_edge(SOURCE, application):
                graph.add_edge(SOURCE, application, capacity=holds, weight=0)
            # An applicant who said how many of a shared lottery's choices go to
            # each river gets no more than that many on it.
            cap = launch.get("caps", {}).get(applicant)
            if cap is None:
                graph.add_edge(application, node, capacity=1, weight=0)
                continue
            split = ("split", applicant, launch["lottery"], launch["river"])
            if not graph.has_edge(application, split):
                graph.add_edge(application, split, capacity=cap, weight=0)
            graph.add_edge(split, node, capacity=1, weight=0)
    return graph


def chosen(graph: nx.DiGraph) -> list[tuple[str, int]]:
    """The (applicant, launch index) pairs the cheapest maximum flow uses."""
    flow = nx.max_flow_min_cost(graph, SOURCE, SINK)
    return [
        (node[1], target[1])
        for node, edges in flow.items()
        if isinstance(node, tuple) and node[0] in ("application", "split")
        for target, amount in edges.items()
        if amount and target[0] == "launch"
    ]


def worth(launch: sg.Launch, priority: sg.Priority) -> float:
    """What winning a launch is worth at a priority: f^a·t^b·d^c, with f, t and d
    its flow, temperature and weekday matches and a, b and c their shares of the
    priority over odds', times the party's noise for it. With odds rated Not, its
    score times the noise."""
    odds, flow, temperature, weekday = priority
    noise = launch.get("noise", 1.0)
    if odds == 0:
        return score(launch, priority) * noise
    return (
        launch["flow_match"] ** (flow / odds)
        * launch["temperature_match"] ** (temperature / odds)
        * launch.get("weekday_match", 1.0) ** (weekday / odds)
        * noise
    )


def thinned(launch: sg.Launch, held: int) -> float:
    """What a launch's odds and fills are multiplied by with `held` of the party's
    applications for it: applications / (applications + held − 1), or 1."""
    applications = launch.get("applications")
    if held < 2 or not applications:
        return 1.0
    return applications / (applications + held - 1)


def filled(launch: sg.Launch, held: int = 1) -> np.ndarray:
    """A launch's fill in each replayed draw, for one of the party's `held`
    applications for it. A launch with no fills fills at its odds every time.
    Fills read from the graph are already an array, so they aren't copied."""
    found = launch.get("fills")
    if found is None or len(found) == 0:
        found = [launch["odds"]]
    found = np.asarray(found, dtype=float)
    share = thinned(launch, held)
    return found if share == 1 else found * share


def ordered(
    launches: Iterable[sg.Launch], priority_of: Callable[[sg.Launch], sg.Priority]
) -> list[sg.Launch]:
    """An application's launches in the order to list them: most worth first,
    then as `best` sorts."""
    return sorted(
        launches,
        key=lambda launch: (
            -worth(launch, priority_of(launch)),
            best(launch, priority_of(launch)),
        ),
    )


def chances(
    launches: list[sg.Launch], held: Mapping[tuple[str, object], int]
) -> np.ndarray:
    """The chance an application wins each of its launches, listed in this order,
    in each draw, one row a launch, with `held` of the party's applications for
    each (river, date)."""
    if not launches:
        return np.zeros((0, 1))
    rows = [
        filled(launch, held.get((launch["river"], launch["date"]), 1))
        for launch in launches
    ]
    return gains(np.array(np.broadcast_arrays(*rows)))


def drawn(
    launches: list[sg.Launch],
    priority_of: Callable[[sg.Launch], sg.Priority],
    held: Mapping[tuple[str, object], int],
) -> np.ndarray:
    """What an application with these launches is worth in each draw, listed in
    `ordered` order, at most just under 1: for each choice, its worth times the
    chance it's won, or with odds rated Not for its river, its worth."""
    listed = ordered(launches, priority_of)
    if not listed:
        return np.zeros(1)
    total = sum(
        worth(launch, priority_of(launch))
        * (row if priority_of(launch).odds else np.ones_like(row))
        for launch, row in zip(listed, chances(listed, held), strict=True)
    )
    return np.minimum(total, NEARLY_ONE)


def plan_worth(values: Iterable[np.ndarray]) -> float:
    """What a plan is worth from what each application is worth in each draw: one
    less the mean, over draws, of the product of one less each. With odds counted,
    the chance at least one application wins, weighted by worth."""
    losing = np.ones(1)
    for found in values:
        losing = losing * (1 - found)
    return float(1 - losing.mean())


class Polishing:
    """One lottery's applications, as the flow left them, being polished. Each
    applicant's launches are split, best first, into as many applications as the
    lottery allows a person."""

    def __init__(self, launches: list[sg.Launch], picked: Mapping[str, list]):
        self.launches = launches
        first = launches[0]
        self.slots = first["choices"] or config.DEFAULT_CHOICES
        self.listed: dict[Key, list[sg.Launch]] = {}
        for name, found in picked.items():
            found = sorted(found, key=lambda launch: best(launch, launch["priority"]))
            for index in range(first.get("per_person") or 1):
                key = name, first["lottery"], index
                self.listed[key] = found[index * self.slots : (index + 1) * self.slots]
        self.held = Counter(
            (launch["river"], launch["date"])
            for found in self.listed.values()
            for launch in found
        )
        self.rank = {
            id(launch): place
            for place, launch in enumerate(
                sorted(launches, key=lambda launch: best(launch, launch["priority"]))
            )
        }
        self.values = {key: self.value(key) for key in self.listed}

    def value(self, key: Key) -> np.ndarray:
        return drawn(self.listed[key], lambda launch: launch["priority"], self.held)

    def total(self) -> float:
        return round(plan_worth(self.values.values()), CLOSE)

    def allowed(self, key: Key, launch: sg.Launch, river: str) -> bool:
        """Whether an application can swap in a launch on a river: its applicant
        is free for it and hasn't listed it."""
        name = key[0]
        return (
            launch["river"] == river
            and name in launch["applicants"]
            and not any(
                each is launch
                for other, found in self.listed.items()
                if other[0] == name
                for each in found
            )
        )

    def change(self, key: Key, launch: sg.Launch, by: int) -> None:
        """Add a launch to an application, or with `by` −1 take it off, and
        update what every application listing it is worth."""
        if by > 0:
            self.listed[key].append(launch)
        else:
            self.listed[key] = [each for each in self.listed[key] if each is not launch]
        self.held[launch["river"], launch["date"]] += by
        for other, found in self.listed.items():
            if other == key or any(each is launch for each in found):
                self.values[other] = self.value(other)

    def tried(self, key: Key, launch: sg.Launch) -> tuple[float, int]:
        """The plan's worth with a launch added to an application, then its place
        in the `best` order, for sorting the best first."""
        self.change(key, launch, 1)
        found = self.total()
        self.change(key, launch, -1)
        return found, -self.rank[id(launch)]

    def polish(self) -> None:
        """For each choice in turn, `config.PLAN_SWEEPS` times, swap it for the
        launch on its river that adds the most to the plan, if that's more,
        trying only the `config.PLAN_CANDIDATES` it could swap in that `best`
        ranks highest, as a swap to one ranked lower almost never adds more."""
        for _ in range(config.PLAN_SWEEPS):
            for key, found in self.listed.items():
                for launch in list(found):
                    before = self.total()
                    self.change(key, launch, -1)
                    open_ = sorted(
                        (
                            each
                            for each in self.launches
                            if self.allowed(key, each, launch["river"])
                        ),
                        key=lambda each: self.rank[id(each)],
                    )[: config.PLAN_CANDIDATES]
                    if not any(each is launch for each in open_):
                        open_.append(launch)
                    swap = max(open_, key=lambda each: self.tried(key, each))
                    self.change(key, swap, 1)
                    if swap is not launch and self.total() <= before:
                        self.change(key, swap, -1)
                        self.change(key, launch, 1)

    def applications(self) -> list[Application]:
        """The applications, each one's launches numbered in `ordered` order, an
        applicant's later applications in a lottery after their earlier ones."""
        out = []
        for (name, _, index), found in self.listed.items():
            listed = ordered(found, lambda launch: launch["priority"])
            out += [
                Application(
                    name, launch["river"], launch["date"], index * self.slots + place
                )
                for place, launch in enumerate(listed, 1)
            ]
        return out


def lottery_plan(launches: list[sg.Launch]) -> list[Application]:
    """The plan for one lottery's launches: solved at the party's priority for each
    river's share, then at each river's own priority with that share fixed, then
    put in order and polished."""
    first = chosen(network(launches, lambda launch: launch["party_priority"]))
    shares = Counter(launches[index]["river"] for _, index in first)
    second = chosen(network(launches, lambda launch: launch["priority"], shares))
    held: dict[str, list[sg.Launch]] = defaultdict(list)
    for applicant, index in second:
        held[applicant].append(launches[index])
    polishing = Polishing(launches, held)
    polishing.polish()
    return polishing.applications()


def overlaps(first: sg.Launch, second: sg.Launch) -> bool:
    """Whether two launches' trips share a day, each as long as the party set for
    its river."""

    def ends(launch: sg.Launch) -> datetime.date:
        days = launch.get("trip") or launch.get("trip_days") or 1
        return launch["date"] + datetime.timedelta(days)

    return first["date"] < ends(second) and second["date"] < ends(first)


def blocked(
    plans: Mapping[object, list[Application]],
    by_launch: Mapping[tuple[str, object], sg.Launch],
    river_order: Mapping[str, Sequence[str]],
) -> list[tuple[str, sg.Launch]]:
    """For each applicant in `river_order` with two launches on different rivers
    whose trips overlap, every launch on the river later in their order, or the
    later date's where neither is in it, that they can still apply for and whose
    trip overlaps the earlier one. Taking them all off at once keeps the next
    solve from picking the date beside the one taken off."""
    out: dict[tuple[str, int], tuple[str, sg.Launch]] = {}
    for name, order in sorted(river_order.items()):
        rank = {river: index for index, river in enumerate(order)}
        theirs = sorted(
            (
                by_launch[each.river, each.date]
                for found in plans.values()
                for each in found
                if each.applicant == name
            ),
            key=lambda launch: (rank.get(launch["river"], len(rank)), launch["date"]),
        )
        for index, first in enumerate(theirs):
            for later in theirs[index + 1 :]:
                if later["river"] == first["river"] or not overlaps(first, later):
                    continue
                for launch in by_launch.values():
                    if (
                        launch["river"] == later["river"]
                        and name in launch["applicants"]
                        and overlaps(first, launch)
                    ):
                        out[name, id(launch)] = name, launch
    return list(out.values())


def solve(
    launches: list[sg.Launch],
    river_order: Mapping[str, Sequence[str]] | None = None,
) -> list[Application]:
    """The plan over a party's subgraph: each applicant's launches in each lottery,
    numbered in the order to list them. Nothing joins one lottery's network to
    another's, so each is solved on its own. Then, while an applicant in
    `river_order` has two launches on different rivers whose trips overlap,
    every launch on the river later in their order that overlaps the earlier one
    is taken off what they can apply for, and each lottery that changed is solved
    again. Each round takes at least one off, so it ends, and it takes them in
    batches, so it ends in a few rounds."""
    if river_order:
        launches = [
            dict(launch, applicants=list(launch["applicants"])) for launch in launches
        ]
    by_lottery: dict[object, list[sg.Launch]] = defaultdict(list)
    for launch in launches:
        by_lottery[launch["lottery"]].append(launch)
    plans = {lottery: lottery_plan(found) for lottery, found in by_lottery.items()}
    if river_order:
        by_launch = {(launch["river"], launch["date"]): launch for launch in launches}
        while found := blocked(plans, by_launch, river_order):
            changed = set()
            for name, launch in found:
                launch["applicants"].remove(name)
                changed.add(launch["lottery"])
            for lottery in changed:
                plans[lottery] = lottery_plan(by_lottery[lottery])
    out = [application for found in plans.values() for application in found]
    return sorted(
        out,
        key=lambda application: (
            application.applicant,
            application.river,
            application.choice,
        ),
    )
