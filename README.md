# max-float

Pick the river permit launch dates your team should apply for. Live at [maxfloat.gen-omix.com](https://maxfloat.gen-omix.com), for ten rivers in the 2027 lotteries, with an [FAQ](https://maxfloat.gen-omix.com/faq).

[Roadmap](ROADMAP.md) · [AGENTS.md](AGENTS.md) · [License](LICENSE.md)

Copyright © 2026 Gen-Omix LLC. Free for personal and noncommercial use under PolyForm Strict 1.0.0; commercial use requires a license. Not safety or navigation advice.

Data: USGS, NOAA, Recreation.gov, and managing-agency lottery results.

## What it does

1. Each person on a team picks the rivers they'd go on, rates the flows, temperatures and launch weekdays they like, and marks the days they can't go.
2. max-float knows, for every launch date, its expected applications and permits and its typical flow and temperature over 2015–2025.
3. It replays each river's lottery 200 times to work out each date's real odds.
4. It picks which dates each person lists, and in what order, to give the team the best chance of a permit for a trip it will enjoy.

### Replaying the lottery

A lottery puts every application in one shuffled line. Going down the line, each application gets its first date that still has a permit. So an application's choices share one place in line. Here's a tiny lottery of ten applications and three dates:

![Down the line](src/max_float/ui/figures/replay-2.png)

A date's **fill** is how far down the line its last permit went. Over 200 replays of a river's draw, a date's average fill is its odds: the chance an application listing it first wins it. Backup choices are filled in from the Forest Service's tables of 1st to 4th choices, as Recreation.gov's data has only first choices.

![200 replays](src/max_float/ui/figures/replay-4.png)

### Picking the dates

A min-cost flow assigns dates to people, weighing odds against how well each date's past flows, temperatures and weekday match the team's ratings, for the whole team at once. Each application then lists its most-liked dates first and gets one pass of swaps scored against the replays. The settings change the plan a lot:

![Four settings, four plans](src/max_float/ui/figures/settings.png)

The details, with formulas, are in the [FAQ](https://maxfloat.gen-omix.com/faq#statistics), [graph/README.md](src/max_float/graph/README.md) and [ingest/README.md](src/max_float/ingest/README.md).

## Install and run

Needs [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                         # install
uv run uvicorn max_float.service:app --reload   # the page, at localhost:8000
```

The service reads the graph from Neo4j. It needs `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` and `MAX_FLOAT_SECRET`, from the environment or the JSON file at `config.NEO4J_CREDENTIALS`, `~/.ssh/neo4j_float_max_creds.json`. Rivers and launches are read once, so restart it after loading the graph.

Every commit passes these, which also run on every push:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest            # offline: no database or network
```

## Modules

| Module | Does |
|---|---|
| [core.py](src/max_float/core.py) | `rivers`, `launches` and `plan`, the three functions everything else calls, and a team's plan, odds and warnings |
| [plan.py](src/max_float/plan.py) | The min-cost flow, ordering and swaps |
| [odds.py](src/max_float/odds.py) | Forecasts each date's applications and permits, fits how people list backups, and replays each lottery |
| [service.py](src/max_float/service.py) | The FastAPI service: the page, the JSON API and the FAQ |
| [config.py](src/max_float/config.py) | Rivers, rules, years, model settings, sources and file paths |
| [graph/](src/max_float/graph/README.md) | The Neo4j graph: loading the public data (`load`), teams and applicants (`party`), a team's view of the launches (`subgraph`), and maintenance (`teams`, `admin`) |
| [ingest/](src/max_float/ingest/README.md) | Downloads and cleans Recreation.gov, USGS and NOAA data into `data/` |
| [ui/](src/max_float/ui/README.md) | The page, `index.html`, and the FAQ, built from `faq.tex.html` by `faq.py` |
| [notebooks/](notebooks) | Analyses, and the FAQ's figures |

## Rebuilding the data

`data/` isn't in git, except `data/manual/`. `ingest.rivers` needs a Recreation.gov `RIDB_API_KEY`. In order:

```bash
uv run python -m max_float.ingest.reservations   # Recreation.gov applications and permits
uv run python -m max_float.ingest.clean          # cleaned, with the Dinosaur lottery split
uv run python -m max_float.ingest.rivers         # each river's rules, point, gauge and flow categories
uv run python -m max_float.ingest.conditions     # daily flow and weather
uv run python -m max_float.odds                  # each date's odds, this year's and past seasons'
uv run python -m max_float.graph.load            # load it all into Neo4j
```

Then restart the service. The FAQ's figures come from the notebooks, and the FAQ page from its source:

```bash
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/faq.ipynb
uv run jupyter nbconvert --to notebook --execute --inplace notebooks/lottery_replay.ipynb
uv run python -m max_float.faq
```

## Database maintenance

```bash
uv run python -m max_float.graph                                  # check the connection

uv run python -m max_float.graph.teams delete salty-orange-otters # delete a team and everything in it
uv run python -m max_float.graph.teams reset salty-orange-otters  # keep the team, remove its people, unlock it
uv run python -m max_float.graph.teams reset --all                # the same for every team
uv run python -m max_float.graph.teams delete --all               # delete every team

uv run python -m max_float.graph.admin find gen                   # teams with someone whose name contains "gen"
uv run python -m max_float.graph.admin show 203.0.113.9           # teams an address made in the last week
uv run python -m max_float.graph.admin reset 203.0.113.9          # let that address make teams again
uv run python -m max_float.graph.admin clear 203.0.113.9          # delete the teams it made
```

`teams` takes team names or links, asks before changing anything unless `--yes`, and first saves a JSON backup of every team it changes to `data/backups/`, or to `--backup FOLDER` or `--backup s3://bucket/prefix`. `--no-backup` skips it. Loading the graph again is always safe: it updates what's there and never deletes a team's data. More in [graph/README.md](src/max_float/graph/README.md).
