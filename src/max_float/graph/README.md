# graph

What's known about each river's lottery, and each party's plan. Ingest and the service write it; `rivers`, `launches` and `plan` read it. How the page shows it is in [ui/README.md](../ui/README.md).

## Two halves

| | Public | Party |
|---|---|---|
| Written by | ingest | the service, as a party edits |
| Traces to | a `source_url` on every node but Day, which holds only a date | the party's key |
| Read by | `rivers`, `launches`, `plan` | requests carrying the key |

## Schema

`PK` marks a node's key. The public half is written by [load.py](load.py), and the party half by [party.py](party.py), as the service saves each edit.

```mermaid
erDiagram
  Lottery {
    int ridb_id PK
    int year PK
    string name
    date applications_open
    date application_deadline
    int choices_per_application
    int applications_per_person
    string on_trip
    int permits_per_person
    string source_url
  }
  River {
    string name PK
    string code
    string section
    float latitude
    float longitude
    int launches_per_day
    int max_group
    int max_trip_days
    int[] flow_starts
    float[] flow_shares
    float overall_odds
    int overall_odds_season
    float[] day_odds_min_years
    float[] day_odds_q1_years
    float[] day_odds_median_years
    float[] day_odds_q3_years
    float[] day_odds_max_years
    string source_url
  }
  Agency {
    string name PK
    string source_url
  }
  Gauge {
    string id PK
    string name
    string source_url
  }
  WeatherStation {
    string id PK
    string source_url
  }
  Day {
    date date PK
    string weekday
  }
  Launch {
    string river PK
    date date PK
    string name
    float applications
    float permits
    float share
    float odds
    float odds_low
    float odds_high
    int trip_days
    boolean active
    int[] years
    int[] flow_years
    float[] flow_cfs_years
    int[] temperature_years
    float[] high_f_years
    float[] low_f_years
    boolean[] freezing_years
    float[] fills
    float[] odds_years
    string source_url
  }
  Party {
    string key_hash PK
    string key
    string link
    int minimum
    int seed
    datetime locked
    datetime unlocked
    datetime created
    datetime edited
    string ip_hash
  }
  Applicant {
    string party PK
    string name PK
    int[] flow
    int[] temperature
    int[] priority
    int[] weekday
    datetime created
    datetime done
    string[] river_order
  }
  River }o--|| Lottery : "IN {season_start, season_end}"
  Lottery }o--|| Agency : "RUN_BY"
  River }o--|| Gauge : "MEASURED_AT"
  River }o--|| WeatherStation : "NEAR"
  Launch }o--|| River : "OF"
  Launch }o--|| Day : "ON"
  Applicant }o--|| Party : "IN"
  Applicant }o--o{ Day : "AWAY"
  Applicant }o--o{ Launch : "APPLIES {choice, applied}"
  Party }o--o{ River : "CONSIDERS {days}"
  Applicant }o--o{ River : "PREFERS {flow, temperature, priority, weekday, slots}"
```

| Node | What its properties mean |
|---|---|
| Lottery | One draw, with the rules in `config.LOTTERY_RULES` that apply to all of its rivers. A blank rule is one no source states |
| River | Its `code`, three letters from `config.RIVER_CODES`, rules that differ by river, its point, and its flow categories: `flow_starts` is where each category after "not running" starts in cfs, and `flow_shares` is each category's share of lottery-season days. `overall_odds` is its overall odds in `overall_odds_season`, and `day_odds_min_years`, `day_odds_q1_years`, `day_odds_median_years`, `day_odds_q3_years` and `day_odds_max_years` the least, lower quartile, median, upper quartile and most of its lottery launches' odds in each of `config.FLOW_YEARS`, from replays of that season's draw, NaN for a year with none: `load.day_odds` |
| Agency, Gauge, WeatherStation | Where a river's lottery and conditions come from. `id` is the USGS site number or NOAA station ID |
| Day | A date and its weekday |
| Launch | A river on a date: its expected `applications` and `permits`, its `share`, permits over applications, its `odds`, its mean fill, and their interval, its `fills` in each of `config.LOTTERY_DRAWS` replayed draws, and its conditions by year. `odds_years` are each year's permits over applications times `odds` over `share`. See [Conditions](#conditions). `name` is its river's code and date, which the Neo4j console shows as its caption. `active` is false once it's no longer in the data files |
| Party | Its `key`, the team name, and its `link`, `config.SITE` and the key, in plain text; its `minimum`, null for one; the `seed` of its noise; when its applications were `locked` in, if they are, and last `unlocked`, if ever; when it was `created` and `edited`; and `ip_hash` for its first `config.IP_HASH_DAYS` days |
| Applicant | A person in a party, with their ratings for each step on each scale and for odds, flow, temperature and launch weekday, -1 for a row not rated yet, and for each weekday, Monday first, null for one saved before weekdays were rated, which reads as every weekday Ideal, as a list can't hold null, when they joined, and when they were `done`, null if they've changed anything since; and, if they avoid overlapping trips, `river_order`, their rivers from the one to keep first, null if they don't. `party` is the party's `key_hash` |

| Relationship | Properties | Means |
|---|---|---|
| `(River)-[:IN]->(Lottery)` | `season_start`, `season_end` | the lottery covers the river, with its first and last launch dates that year. Gates of Lodore and the Yampa share lottery 250014 |
| `(Lottery)-[:RUN_BY]->(Agency)` | | |
| `(River)-[:MEASURED_AT]->(Gauge)` | | where the river's flow is measured |
| `(River)-[:NEAR]->(WeatherStation)` | | where the river's highs and lows are measured |
| `(Launch)-[:OF]->(River)`, `(Launch)-[:ON]->(Day)` | | a launch is a river on a day |
| `(Party)-[:CONSIDERS]->(River)` | `days` | the trip length the party set for a river, null for the river's longest |
| `(Applicant)-[:PREFERS]->(River)` | `flow`, `temperature`, `priority`, `weekday`, `slots` | a river the applicant applies for, with their preferences for it where they differ from their own, each null where they don't, and where the river shares its lottery with another they chose, which of the application's choices are for it, from 0 |
| `(Applicant)-[:IN]->(Party)` | | |
| `(Applicant)-[:AWAY]->(Day)` | | a day marked off |
| `(Applicant)-[:APPLIES]->(Launch)` | `choice`, `applied` | the team's plan, saved with the party; `applied` once the team has locked its dates in |

Weekday is a property of Day, not a node: it's fixed by the date, and nothing attaches to a weekday that doesn't attach to its days. Days marked off are stored rather than free days, because there are fewer of them.

## Conditions

Flow and temperature are ordinal scales. Each launch stores its category for every past year, so a summary or a match can be computed for any preference without another query.

### Flow

| Step | Category |
|---|---|
| 0 | not running |
| 1 | extra low |
| 2 | low |
| 3 | normal |
| 4 | high |
| 5 | spicy high |
| 6 | extra spicy high |

- Each river's cutoffs are flows in cfs at its gauge, in `config.FLOWS`, and its gauge is in `config.GAUGES`. `rivers.csv` has each category's range and share of lottery-season days.
- A past trip's category comes from the mean of the gauge's daily flows over the trip, as its temperature category comes from the mean high.
- `years` lists the years measured, from `config.FLOW_YEARS`. Every list below is in the same order, so a value's position gives its year.
- `flow_years` lists the launch's step in each of those years, with -1 for a year with no reading. `flow_cfs_years` lists the mean flow behind each step, in cfs, with NaN for a year with no reading.

| Summary | Is |
|---|---|
| `flow_typical` | the median category over the years |
| `flow_runnable_frequency` | the share of years at low or above |
| `flow_good_frequency` | the share of years at normal or above |

### Temperature

| Step | Category | Daily high, °F |
|---|---|---|
| 0 | cold | under 60 |
| 1 | cool | 60–69 |
| 2 | mild | 70–79 |
| 3 | warm | 80–89 |
| 4 | hot | 90–99 |
| 5 | extra hot | 100 and over |

- A past trip's category comes from the mean of the daily highs over the trip, at the river's station. The trip is the river's `max_trip_days` from the launch day, stored as the launch's `trip_days`.
- `temperature_years` lists that step for each year, with -1 for a year with no reading. `freezing_years` lists whether the trip had a night under 32°F.
- `high_f_years` lists the mean high behind each step, and `low_f_years` the trip's lowest low, both in °F and in the same order, with NaN for a year with no reading.
- `odds_years` lists the launch's odds in each of those years, from past_odds.csv: its mean fill over replays of that season's own draw, with its own applications and permits, on the date that year with the launch's weekday nearest as many days from the season's first launch, as weekdays draw different numbers of applications. NaN for a year with no lottery launch then, which is every year before the data starts in 2019.

| Summary | Is |
|---|---|
| `temperature_typical` | the median category over the years |
| `cold_frequency` | the share of years with a night under 32°F |
| `heat_frequency` | the share of years with a high of 100°F or more |

### Matching preferences

Preferences are ratings, stored as each step's rating in order on each scale, each weekday's from Monday, and the priority's for odds, flow, temperature and launch weekday: 0 to 3, for No, OK, Good and Ideal, or Not, Some, More and Most, from `config.RATINGS` and `config.PRIORITY_RATINGS`. A row's share is its rating over its set's total, `subgraph.shares`, and a priority rated all Not shares equally.

A launch is left out of a party's subgraph when its `flow_typical` or `temperature_typical` has no share. Typical is the test because a launch's categories vary by year: on the typical categories, requiring every past year to have a share would leave the Rio Chama 1 launch and the Salt none, while typical keeps 29 of 30 and 49 of 76.

A launch is also left out when its weekday has no share, so No leaves out every launch on that day, unless the river is widened.

For a launch that's left, its weekday match d is its weekday's share over the most any weekday has, so 1 for Ideal beside Ideal and a third for OK. The priority weighs it like the flow and temperature matches: see [Priority](#priority). Weekdays start Ideal, `config.DEFAULT_WEEKDAY`, so d is 1 until someone changes them, and they count in the noise's `unlike` like the other sets.

Its flow match f is the mean over past years of the share of that year's flow category, over the most any flow category has, and its temperature match t the same for temperature. So a launch that was in the best rated category every year matches fully, and a year with no reading or in a category rated No counts 0. They're separate so that the priority can weigh them separately, which gives up their correlation year by year: hot years melt out early.

Each applicant rates each row, and only an applicant who has rated every row, with at least one flow, one temperature and one weekday above No, is rated: `core.rated`. Weekdays are never blank, as they start Ideal. Until they are, their tab has no plan, they can't be done, and their ratings don't count in the party's. Each applicant chooses the rivers they apply for, none to start with, and has a PREFERS relationship to each. The party's rivers are the ones any applicant chose. Any preference an applicant changes for one river is stored on their PREFERS relationship to it and replaces their value for that river only. The party's preferences are the means of its rated applicants' shares, category by category and part by part, so each applicant counts the same however many rows they rate highly. With no one rated they're `config.TYPICAL_FLOW`, `TYPICAL_TEMPERATURE` and `TYPICAL_PRIORITY`, which nothing starts at, and the party has no plan to show until someone is. A launch uses its own river's values. An applicant who chose rivers sharing a lottery gives each of its application's choices to one of them, and can't be done until every choice has a river: `core.split`. Once they have, the plan gives each of those rivers no more of their applications than they gave it, through a node for each between their application and the launches: `core.caps` and `plan.network`. An applicant's own plan has their own odds of at least one permit, from only their applications: `core.own_odds`.

## Keys

- An adjective, a color and an animal, some of them mythical, e.g. `salty-orange-otters` or `sparkly-dandelion-cows`: a word from each of `adjectives.txt`, `colors.txt` and `animals.txt`, in `config.KEY_LISTS`. 335 × 184 × 255 ≈ 15.7 million keys, few enough for two parties to draw one, so a new party draws again until its key is one no party has.
- Parties made before have four words from the EFF long wordlist, e.g. `otter-canyon-cobble-ferry`, and those keys still open them.
- The page calls a key the party's team name. The page's URL is `/{key}`. Anyone with the link can edit the plan. No accounts, no passwords. A key has three or four words joined by hyphens, so the route tells one from any other path.
- A party is matched by `HMAC-SHA256(key, server secret)`, its `key_hash`. It also holds its `key` and `link` in plain text, so whoever looks after the graph can open any team from the Neo4j console, and so can anyone with a copy of the database. A party made before parties held them is given them the next time anyone opens it: `party.read`.
- `graph/party.py` is the only module that matches Party or Applicant, every function in it takes the key, and every value reaches Cypher as a parameter. The secret is `MAX_FLOAT_SECRET`, from the environment or the Neo4j credentials file.
- At most `config.NEW_PARTIES_PER_WEEK` new parties a week from one IP. A new Party holds `ip_hash`, `HMAC-SHA256(IP, server secret)`. The limit counts the parties with that hash created in the last 7 days, and `ip_hash` is removed once its party is 7 days old. A week is too long to count in memory, because a restart or deploy would reset the count.

## Saving

- Giving a name on the cover at `/` creates the party and its first applicant. Deleting a tab deletes the applicant with their days away and applications, and isn't allowed while the party's dates are locked in. Each tab saves itself a few seconds after an edit and when it's closed: an applicant's tab saves their ratings, rivers' own ratings and days away, and the Team tab saves the rivers, trip lengths and minimum. A save replaces what was there.
- The team's latest plan is saved with it as APPLIES, `applied` false, and each save replaces it, so the graph always holds the dates the team is looking at.
- **Lock in dates for team** saves the plan with `applied` true and sets the party's `locked`. From then on saves leave the applications alone, until the team unlocks them, which sets `unlocked`. Before a party's first lock-in, with every trip length and the minimum still unset, the page asks the team to check them. Locked applications are the ones that count in other parties' odds.

## Odds

- `data/` isn't in git, except `data/manual/`. Fitted odds reach the service only through the graph.
- A launch's `odds` are its mean fill: how far down the shuffled line its last permit goes, over `config.LOTTERY_DRAWS` replays of its river's draw, with later choices listed as `odds.fit` learned from `config.DEMAND_CSV`. Its `fills` are each replay's, and the plan and its odds use them: an application's choices share its one place in line, so they don't add up like separate tickets. See [ingest/README.md](../ingest/README.md) and [How the odds work](../../../README.md#how-the-odds-work).
- The beta loads ten rivers. The Rogue stays in `config.RIVERS` and the CSVs, and the load skips it until it has permit data.
- `subgraph.read` turns each launch's `fills` into a NumPy array once, as the plan scores them many thousands of times: converting them each time took over a third of a plan's time.
- `launches` and `plan` return odds, rounded to `config.ODDS_DIGITS` decimal places: 4 by default, a hundredth of a percent.
- Given no river, `launches` returns every river's launches, so the page needs one call.
- Expected applications, permits, intervals and weekday factors stay in the graph.

## Other parties

A launch's odds for a party count the other parties' applications for it:

p′ = p · applications / (applications + n)

and each of its fills the same, where n is the number of other parties' applications for that launch marked applied, one for each applicant applying for it, so three applicants locked in on one launch add 3. An application counts from the moment it's marked applied, so a plan that's still being edited doesn't move anyone else's odds, and abandoned plans count for nothing. A party's own applications are never in n: the plan shares the launch's odds among them itself, as below. Other parties' applications aren't in the forecast, because it was fitted on years before max-float existed. On the Middle Fork, May 29, 2027 is expected to draw 54 first-choice applications, and its odds are 2.03%. With 10 applications from other parties they're 1.71%: `core.against`. Popular launches barely change. Launches with few applications, which is where the planner sends people, change the most.

Only counts reach a party. Nothing shows which party applied.

## Plan as a flow

`plan` builds a flow network in memory from the graph for each call. The network isn't stored.

### A party's subgraph

Nothing a party does changes the public graph. For each call, `subgraph.for_party` reads the active launches of the rivers the party is considering, and builds the party's own subgraph in memory: the launches its applicants and preferences leave, each with its flow and temperature matches, its river's priority and the applicants free for it. The flow is built from that subgraph, and both are gone when the call ends.

So "left out" and "widened" only ever apply to one party's subgraph. Two parties with different preferences read the same launches, and a launch one leaves out stays available to the other.

### The network

```
source → application → launch → place → river → sink
```

| Edge | Exists when | Capacity | Cost |
|---|---|---|---|
| source → application | an application is one applicant in one lottery | the lottery's choices per application, times its applications per person | 0 |
| application → launch | the applicant applies for the launch's river, they and at least `minimum` of its applicants have no AWAY day in the trip, and the launch is in the party's subgraph | 1 | 0 |
| launch → place | one place for each applicant free for the launch who applies for its river | 1 | what the party's k-th application for the launch adds to log(1 − w·f^a·t^b·d^c) |
| place → river | | 1 | 0 |
| river → sink | | the river's share of the plan: unlimited in the first solve, fixed in the second | 0 |

f, t and d are the launch's flow, temperature and weekday matches, and a, b and c come from the priority. w is the party's odds of winning the launch with k applications for it. Each of them has odds of p′ · applications / (applications + k − 1), since the party's own applications join the others in the draw, `plan.diluted`, and w = 1 − (1 − that)^k. `plan.value` is w·f^a·t^b·d^c, or 1 − (1 − score)^k when odds are rated Not. `plan.costs` scales what each place adds to log(1 − value) to a whole number for `networkx.max_flow_min_cost`, with odds and then the date breaking ties the way `best` sorts. A place never adds more than the one before it, so the flow fills a launch's places in order.

Each party has a `seed`, drawn when it's made, or at its next plan if it was made before parties had them. `subgraph.noise` turns the seed and a launch into a number from 1 − size to 1 + size, always the same for that party and launch, and `plan.value` multiplies each application's odds by it, and `plan.worth` what winning the launch is worth. The size depends on how far the river's preferences are from the typical ones, since parties near them all want the same launches and parties far from them already differ. `subgraph.unlike` adds up how much of the flow shares, the temperature shares, the priority and the weekday shares have moved from the typical ones, up to 1, and the size runs from `config.PLAN_NOISE`, 0.2, at 0 down to `config.PLAN_NOISE_LEAST`, 0.01, at 1. Rating only high and spicy high above No is 0.5, which gives 0.105. Only odds above Not is 0.75, which gives 0.06. Both give 0.01. Days away, rivers and trip lengths don't count. The odds shown and returned are never changed. Launches nearly as good as each other come out in a different order for each party, so the first parties to lock in don't all take the same best launches, and the same party always gets the same plan from the same settings. Two parties with the typical preferences differed in 16 of 63 launches.

So applicants share a launch where that's worth most: three applications for the best launch can beat one each for the best three, as a teammate on a launch many people apply for barely lowers the others' odds. Where launches are nearly as good, the plan splits applicants across them, and an applicant who isn't free for the party's launches gets others. Sharing costs most on a launch so few people apply for that a second application of the party's own mostly competes with its first. A party of four with the typical Middle Fork preferences lists the best launch first on all four applications, then splits into pairs for the next six. The odds carry wide intervals with errors in common, and applying together leans on the point estimates more than spreading would. Nothing joins one lottery's network to another's, so each lottery is solved on its own. Every cost is zero or less, so the cheapest maximum flow gives the highest odds at that priority. Launches left out of the subgraph have no edge rather than a high cost, because a maximum flow would still use a costly edge to fill spare choices. Days away, and weekdays rated No, decide which edges exist. A weekday's match is in the costs, through d. A node joins the flow only when it carries a capacity or a cost.

Neo4j runs no algorithms: AuraDB Free has no Graph Data Science, and the flow is small enough to solve in Python.

### Priority

`priority` is the shares of odds, flow, temperature and launch weekday, O, F, T and W, adding up to 1. A launch's score at its river's priority is p^O·f^F·t^T·d^W. Launches are ranked by score, then odds, then date.

With odds above Not, ranking by score is ranking by p·f^a·t^b·d^c, where a = F/O, b = T/O and c = W/O, which is what the flow's costs use. With all four rated the same that's p·f·t·d, so the flow maximizes the chance of at least one permit in matching conditions, 1 − ∏(1 − p′·f·t·d), counting each choice as its own draw. Other splits give up some of that chance to lean toward odds, flow, temperature or weekday. With odds rated Not, the flow's costs are log(1 − f^F·t^T·d^W), and odds only break ties. With the weekday rated Not, weekdays matter only where one is rated No.

A priority saved before it had a part for the weekday reads with that part not rated yet, so its applicant isn't rated until they rate it: `party.with_weekday`. A river's own priority saved then takes the applicant's weekday part once they've rated it, and follows theirs until they have: `party.own_priority`.

`plan` also returns `odds`: the odds of at least one permit with the recommended applications, with each application's launches on a river swapped for as many of the river's most common launches, those with the most applications, and the mean over `config.RANDOM_PICKS` picks of as many at random: `core.compared`. Each is worked out from the replayed draws, as in [Order and swaps](#order-and-swaps). The first row is for all rivers, with each river's draws independent of every other's, and then one row for each river with launches recommended. Rivers sharing a lottery are replayed apart, so each counts on its own.

### Order and swaps

The flow counts each choice as if it were drawn on its own. It isn't: the lottery lines its applications up at random, and each takes its first choice with a permit left, so an application's choices share its one place in line. In each replayed draw, an application wins its first choice if its place is before that launch's fill, and each later choice if its place is between the fills of every choice before it and its own: `odds.gains`. The party's own applications for a launch thin its fills, as they do its odds: `plan.filled`.

So once the flow has picked each application's launches, `plan.Polishing`:

1. Lists each application's launches most worth first, `plan.ordered`. A launch's worth is what winning it is worth, f^a·t^b·d^c times the party's noise, or its score with odds rated Not: `plan.worth`. Listing them that way is never worse.
2. For each choice in turn, `config.PLAN_SWEEPS` times, swaps it for the launch on the same river, which its applicant is free for and hasn't listed, that adds most to the plan, if that's more, trying the `config.PLAN_CANDIDATES` it could swap in that `best` ranks highest, 50, which gained exactly what trying them all did over the made-up parties in `notebooks/lottery_replay.ipynb`.

In each draw, an application is worth the chance it wins each choice times that choice's worth, added up, `plan.drawn`, and a plan is worth one less the mean over draws of the product of one less each application's, `plan.plan_worth`. With all four parts of the priority rated the same, that's the chance of at least one permit in matching conditions. The plan's `odds` are the same with every worth 1. Nothing here is stored.

### A river's share

A river's own priority changes which launches it gets, never how many. Weighting one river's launches differently would otherwise move applications to other rivers, so `plan` solves the flow twice:

1. Every river at the party's priority. The number of applications each river gets is its share.
2. Each river at its own priority, with river → sink capped at its share.

The first solve's flow fits inside the second's capacities, so the second places the same total and fills every share exactly. The party's priority and a river's ratings can still change the shares, because they change the launches every river competes with.

### Widened rivers

A river is widened when it has launches the party is free for, but its rated categories keep fewer than an application can list: its lottery's choices times its applications per person, or, for a lottery it shares, the most choices any applicant gave it, `subgraph.enough`. It's also widened when they leave any one of its applicants fewer than that among the launches that applicant is free for, as one free for few launches would otherwise leave choices empty while the river has plenty for everyone else: `subgraph.widened_for_each`. So no choice goes unused, as an unused choice is odds given away. Each of the launches the party is free for is scored by the steps from its `flow_typical` and `temperature_typical` to the nearest categories rated above No, added together, and one more if its weekday is rated No. Starting from the lowest score, a score at a time, each launch's typical categories, and any between those and the rated ones, and its weekday, are added for that river, each with a third of the share of the river's best rated category, as OK is beside Ideal, until enough launches are kept or none are left to add. A launch in a rated category still matches best, so the plan takes one only where it's worth more than the widened ones. A river short of enough with nothing nearer to add keeps the launches it has, unwidened.

This happens before the first solve, so a widened river competes for its share like any other. The added categories and weekdays count in the matches. They aren't stored: `plan` works them out on each call and returns each widened river with the categories and weekdays added, so the page, the API and the MCP tools all report the same warning. Each row of the plan is `widened` when its launch's typical flow or temperature, or its weekday, is among those added, so it's in the plan only because of the widening: `core.added`. A river with no free launches isn't widened, and `plan` returns the reason instead. A river that keeps its launches but gets no applications isn't widened.

With only normal or better flow and mild or warmer temperature rated above No, the Salt has no launches left. Widening adds low flow, which leaves 34.

Widening adds categories and weekdays, never days. An applicant free for fewer launches than their application can list, or left too few by the minimum or by avoiding overlapping trips, still lists fewer than they can. `plan` returns each such applicant and river as `short`, with how many launches the application lists and could, worked out from the applications, so it holds for locked-in dates too: `core.short`.

### Overlapping trips

An applicant can avoid overlapping trips: they rank their rivers, stored as the Applicant's `river_order`, and can't be done until every river they apply for is in it, `core.ordered`. Each launch in the subgraph carries its river's trip length, `trip`. After each lottery is solved, while such an applicant has two launches on different rivers whose trips share a day, every launch on the river ranked lower whose trip overlaps the higher one is taken off the launches they can apply for, all at once, and each lottery that changed is solved again: `plan.blocked` and `plan.solve`. Taking one date off at a time made the next solve pick the date beside it, which overlapped too: a team of six all avoiding overlap took 92 solves and 13 seconds, against 3 or 4 rounds and well under a second in batches. Each round takes at least one off, so it ends. Their other applications fill with the best dates left, which are worth less, so it's off unless they turn it on.

### Minimum

`minimum` is how many of a river's applicants must be free for a launch, or all of them on a river with fewer. It starts at one, so the plan takes the launches worth most to the party even when someone can't make one, and an applicant who isn't free for one of the party's launches gets the best ones they are free for. A launch more of them are free for takes more of their applications, so it's worth more. Set higher, launches too few of the river's applicants can make are left out.

`core.party_plan(key)` gives the party's plan, with an application for each applicant in each lottery. `core.party_plan(key, applicant)` gives the same plan with only the launches that applicant applies for. The page and the MCP tool both pass the same argument.

## Looking after parties

`python -m max_float.graph.admin` works on parties by the address that made them. The graph holds an address only as a hash, and only for a party's first `config.IP_HASH_DAYS` days, so it can't show IPs: `find` gives each party's address hash, and every other command takes an IP or one of those hashes. It needs the service's `MAX_FLOAT_SECRET`, as an IP's hash depends on it. It never shows a key, though the graph now holds them.

```bash
uv run python -m max_float.graph.admin find gen           # parties with an applicant whose name contains "gen"
uv run python -m max_float.graph.admin show 203.0.113.9   # parties an address made in the last week
uv run python -m max_float.graph.admin reset 203.0.113.9  # let it make parties again, keeping them
uv run python -m max_float.graph.admin clear 203.0.113.9  # delete them, after asking
```

Each line is when the party was made, its address hash, whether it's locked in, and its applicants. `reset` takes the hash off the address's parties, so the weekly limit counts none of them. `clear` deletes the parties with their applicants, days away and applications. A party older than a week has forgotten its address, so `show`, `reset` and `clear` don't reach it.

`python -m max_float.graph.teams` deletes or resets teams by their team names, typed or pasted as links, or every team with `--all`:

```bash
uv run python -m max_float.graph.teams delete salty-orange-otters    # the team, its applicants and all they hold
uv run python -m max_float.graph.teams reset salty-orange-otters     # keep the team, take its applicants out, unlock it
uv run python -m max_float.graph.teams reset --all                   # every team, emptied and unlocked
uv run python -m max_float.graph.teams delete --all --backup s3://bucket/max-float
```

- Deleting removes the Party with its CONSIDERS, and each of its Applicants with their AWAY, PREFERS and APPLIES. Resetting keeps the Party, with its key, link, seed, rivers, trip lengths and minimum, removes its Applicants the same way, and unlocks it. Day, Launch and River nodes are public and stay.
- First it saves a backup of every team it will change, as JSON: each Party's properties and rivers, and each Applicant's properties, days away, rivers and applications. It goes to `config.BACKUPS`, `data/backups/`, readable only by its owner, or to `--backup`, a folder or an `s3://bucket/prefix`, encrypted at rest, with the AWS credentials in `config.AWS_CREDENTIALS`. A backup that fails changes nothing, and `--no-backup` skips it.
- It lists the teams it will change, by when they were made, whether they're locked in and their applicants, never their team names, and asks first, unless `--yes`. A name that isn't a team is said, and changes nothing.
- Like `admin`, it needs the service's `MAX_FLOAT_SECRET`, as a team is matched by its key's hash, and the queries are in `party.py`: `party.teams`, `party.remove_teams` and `party.empty_teams`.

## Loading

```bash
uv run python -m max_float.graph        # check the connection
uv run python -m max_float.graph.load   # load the public half and print the counts
```

Build `rivers.csv`, `odds.csv` and `conditions.csv` first. See [ingest/README.md](../ingest/README.md).

| Function | Does |
|---|---|
| `graph.neo4j_config()` | Finds Neo4j's URI, username and password in the environment, `config.NEO4J_CREDENTIALS` or AWS |
| `graph.driver()` | Opens a driver for that instance |
| `graph.check()` | Signs in, and returns the server's address and version |
| `load.load()` | Reads the data files, makes the constraints, writes everything in one transaction, and returns `counts` |
| `load.tables(rivers, odds, conditions)` | Turns the data files' rows into the rows for each statement. Needs no database |
| `load.past_trips(river, launch, days, trip_days)` | Works out a launch's `flow_years`, `temperature_years` and `freezing_years` |
| `load.write(tx, rows)` | Runs each statement in `load.STATEMENTS` with its rows |
| `load.counts(session)` | Counts the nodes and relationships of each kind |
| `subgraph.for_party(session, party)` | Builds a party's subgraph from the public graph, without writing to it |
| `subgraph.subgraph(party, launches)` | Applies a party's preferences, days away and `minimum` to launches, and widens any river left with fewer launches than an application can list. Needs no database |
| `subgraph.read(session, rivers)` | Reads the active launches of some rivers, with their codes and lotteries |

- Loading again updates what's there: every statement merges on a node's key, and a failed load changes nothing.
- Nothing is deleted. A launch that's no longer in the data files stays in the graph with `active` false, keeping any party's applications for it, and subgraphs don't read it.
- A river is loaded only if it has odds, which leaves out the Rogue until it has permit data.

## Storage

AuraDB Free allows 200,000 nodes and 400,000 relationships, pauses after 72 hours idle, deletes a database paused for 30 days, and keeps no backups.

| | Nodes | Relationships |
|---|---|---|
| Public, 10 rivers | 1,143 | 1,815 |
| One party of 6, 30 days away each | ~7 | ~200 |

That leaves room for about 2,000 parties. Daily flows and temperatures stay in `data/conditions.csv`. They'd fill the graph as nodes, and each launch only needs its categories and readings by year.

Every night the party half is exported to S3. If the instance is ever deleted, the public half is rebuilt by ingest and the party half is restored from the latest export. Parties are kept until the 2027 results are scored, then deleted. The instance has to stay awake through the beta, as a pause would take every party's plan offline.

## Checks

Tests run offline against a fake driver, as in `test_graph.py`. `plan` is tested on plain data without the graph, including that changing one river's priority never changes any river's share, that widening adds only the nearest categories, and that listing an application's launches most worth first is never worse.

## Open questions

- What are the San Juan's and Rio Chama's choices per application, and each lottery's limits per launch? These set the flow's capacities. What's known is in `config.LOTTERY_RULES`.
- Which years go in `config.FLOW_YEARS`? Dam operations changed on some rivers, so older years may not count.
- Should temperature follow each party's trip length, rather than each river's `max_trip_days` as it does now?
- Are weather stations near a river close enough to the canyon floor, or do they need correcting for elevation?
- Should an applicant be able to mark an application won, so plans can be scored after the draw?
