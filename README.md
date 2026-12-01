# max-float

Pick the river permit launch dates your team should apply for. The beta opens December 1, 2026, for ten rivers.

```bash
uv sync
uv run pytest
uv run uvicorn max_float.service:app --reload  # the page, at localhost:8000
```

[Roadmap](ROADMAP.md) · [AGENTS.md](AGENTS.md) · [License](LICENSE.md)

Copyright © 2026 Gen-Omix LLC. Free for personal and noncommercial use under PolyForm Strict 1.0.0; commercial use requires a license. Not safety or navigation advice.

Data: USGS, NOAA, Recreation.gov, and managing-agency lottery results.


## How the odds work

### How a lottery draws

Each lottery puts every application in one random line. Then it goes down the line, and each application gets its first choice that still has a permit left. Once an application gets a permit, it's done. Once a date runs out, everyone further back who wanted it moves on to their next choice.

Here's a tiny lottery: ten applications and three dates, with 2, 2 and 3 permits. First, the shuffle puts the applications in line, each with its dates in order.

![Step 1: one shuffled line](src/max_float/ui/figures/replay-1.png)

Then down the line. Place 1 gets July 7. Place 3 takes July 7's last permit, so place 4 falls to its 2nd choice, August 4, and takes its last. Place 5's first two dates are gone, so it gets its 3rd, August 28. Once place 8 takes August 28's last permit, nothing is left.

![Step 2: down the line](src/max_float/ui/figures/replay-2.png)

A date's **fill** is how far down the line its last permit went. An application wins if its place comes before the latest fill among its dates. Place 5, halfway down, is past July 7's and August 4's fills but before August 28's, so it wins August 28.

![Step 3: each date's fill](src/max_float/ui/figures/replay-3.png)

Shuffle again and everything changes. max-float replays each real lottery 200 times. A date's odds are its average fill: the chance an application listing it first wins it.

![Step 4: 200 replays](src/max_float/ui/figures/replay-4.png)

### What was wrong

**Four choices were counted as four separate tickets.** max-float used to take each choice's odds and combine them as if each were its own draw. But all four choices share **one** place in line. If that place is near the back, every popular date is gone, and all four choices lose together. For four choices in a row in July, the old way said 4.2%. Replaying the draw gives 1.0%.

![Four choices aren't four tickets](src/max_float/ui/figures/tickets.png)

**Each date's odds only counted the people who chose it first.** Recreation.gov's data counts each application once, on its first choice. But many of a date's permits go to people who listed it 2nd, 3rd or 4th, after their earlier choices ran out. Those people weren't counted, so each date looked about 1.6 times easier than it is: on the Middle Fork in 2027, a date's odds are typically 62% of what dividing its permits by its first choices gives. The quiet dates at the edges of the season catch the most of these backups, so they were overstated the most.

![Each date, before and now](src/max_float/ui/figures/dates.png)

### Where backup choices go

The Forest Service publishes how many people picked each Middle Fork and Main Salmon date as their 1st, 2nd, 3rd and 4th choice. It shows two habits. Most people pick their backups right next to their first choice, usually the next day. The rest spread their backups across the season more evenly than first choices are spread. max-float learns both habits from those tables, in `odds.fit`: about 7 in 10 applications step to a nearby day, mostly the next one.

![Where 4th choices go](src/max_float/ui/figures/backups.png)

To check this, the habits were learned from one river and used to predict the other's backups. Assuming backups land where first choices do puts 16% of them on the wrong date. The learned habits put 9% on the wrong date. Recreation.gov's data has no backups at all, so every river uses these habits.

### Replaying the draw

For each river, `odds.fills` replays the lottery 200 times. Each time it builds a crowd of applications like the one expected in 2027, with first choices from past seasons and backups from the habits above. It shuffles them into a line and hands out the permits. For every date it records how far down the line its permits lasted.

- A **date's odds** are how far down the line it lasts, on average: the chance an application listing it first wins it.
- An **application's odds** come from its latest-lasting date in each replay, averaged over the replays.
- A **team's odds** treat each person's application as its own place in line.

### Checking that it adds up

There's a simple test any odds must pass. Add up every applicant's chance of winning, and you should get the number of permits there are. With the old way, the 2027 Middle Fork's applications add up to 1,429 winners for 336 permits. Replaying the draw gives 335.

![Do the odds add up?](src/max_float/ui/figures/check.png)

### What changed in the plan

The plan still starts the way it did: a min-cost flow picks which dates each person applies for. Two steps now follow it, both scored against the replayed draws:

1. **Each application lists its best-worth dates first.** You get your first choice still open, so the date you'd most like to win should come first. This alone doesn't change the chance of winning. It changes which date you're likely to win.
2. **Each choice gets one chance to be swapped** for another date on the same river, if that makes the team more likely to win. Swaps tend to replace a date that runs out early with one that lasts longer.

Over 114 made-up teams on the Middle Fork, these two steps raised the chance of at least one permit by 8% on average. They raised the chance of a permit in conditions the team likes by 16%. For example, a team with a 10% chance before has about an 11% chance after.

Here's one made-up person's application at each step. Each bar is split by the date the application wins, darker for dates the person likes more. The flow lists June 12 first for its odds, so the application most likely wins a date the person likes less. Reordering puts June 26 first: the chance of a permit stays at 1.8%, but more of it is on liked dates. The swap replaces June 11, which runs out at about the same point in the line as June 12, with June 4, which lasts longer: 2.2%.

![One application's four choices, at each step](src/max_float/ui/figures/polish.png)

A full rewrite of the planner, tried over seven rivers, gained about the same. It took about five times as long, up to 8 seconds for a team of six, so the flow stays. One swap pass gets nearly everything more passes would, in a third of the time: `config.PLAN_SWEEPS`.

### Limits

- The crowd is expected to look like the most recent season. More or fewer applicants in 2027 would move every date's odds.
- The backup habits come from two rivers in one year: the Middle Fork and the Main Salmon in 2025. The other rivers are assumed to behave alike.
- The Gates of Lodore and the Yampa share one lottery but are replayed separately. The Rio Chama's two draws are replayed as one.
- Each date's permits are the lottery permits people actually claimed, which is a little below the number offered.
- The planner comparison uses made-up teams, with random preferences and days away.

To rebuild the odds and these figures:

```bash
uv run python -m max_float.odds
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/lottery_replay.ipynb
```
