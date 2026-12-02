import datetime
import re

import pytest
from fastapi.testclient import TestClient

from max_float import config, core, service
from max_float.graph import subgraph as sg

D = datetime.date(2027, 6, 1)


def launch(day=0, flow=(3, 3, 3), river="Salt"):
    return {
        "river": river,
        "code": "SLT",
        "lottery": 1,
        "choices": 3,
        "date": D + datetime.timedelta(day),
        "odds": 0.2,
        "applications": 50,
        "trip_days": 3,
        "flow_years": list(flow),
        "temperature_years": [2, 2, 2],
        "flow_cfs_years": [1500.0, 1800.0, 2000.0],
        "high_f_years": [71.5, 74.0, 78.2],
        "low_f_years": [40.0, 44.0, 39.0],
    }


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        core,
        "rivers",
        lambda: [
            {
                "name": "Salt",
                "code": "SLT",
                "max_trip_days": 3,
                "flow_starts": [200, 400, 1000, 3000, 5500, 10000],
                "season_start": datetime.date(2027, 3, 1),
                "season_end": datetime.date(2027, 5, 15),
                "application_deadline": datetime.date(2027, 1, 31),
            }
        ],
    )
    monkeypatch.setattr(core, "launches", lambda: [launch(), launch(1)])
    return TestClient(service.app)


def flow(**ratings):
    """Flow ratings by step, e.g. flow(s3=2), the rest No."""
    found = [0] * len(config.FLOW_CATEGORIES)
    for name, rating in ratings.items():
        found[int(name[1:])] = rating
    return found


def temperature(**ratings):
    found = [0] * len(config.TEMPERATURE_CATEGORIES)
    for name, rating in ratings.items():
        found[int(name[1:])] = rating
    return found


def body(**changes):
    return {
        "flow": flow(s3=1),
        "temperature": temperature(s2=1),
        "priority": {"odds": 2, "flow": 2, "temperature": 2, "weekday": 2},
        "rivers": {"Salt": {}},
        "away": [],
    } | changes


def test_page_is_served_at_the_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "<h1>max-float</h1>" in response.text


def test_the_faq_is_served_with_its_figures(client):
    response = client.get("/faq")
    assert response.status_code == 200
    assert "<h1>Frequently asked questions</h1>" in response.text
    for figure in re.findall(r'src="(/figures/[^"]+)"', response.text):
        found = client.get(figure)
        assert found.status_code == 200, figure
        assert found.headers["content-type"] == "image/png"


def test_the_page_links_to_the_faq(client):
    assert 'href="/faq"' in client.get("/").text


def test_rivers_gives_the_scales_and_their_ratings(client):
    found = client.get("/api/rivers").json()
    assert found["rivers"][0]["season_start"] == "2027-03-01"
    assert found["flow"] == list(config.FLOW_CATEGORIES)
    assert found["temperature"] == list(config.TEMPERATURE_CATEGORIES)
    assert found["ratings"] == ["No", "OK", "Good", "Ideal"]
    assert found["priority_ratings"] == ["Not", "Some", "More", "Most"]
    assert found["temperature_starts"] == list(config.TEMPERATURE_STARTS)
    assert found["rivers"][0]["flow_starts"][0] == 200
    assert found["rivers"][0]["flow_typical"] == [3, 3]
    assert found["rivers"][0]["temperature_typical"] == [2, 2]
    assert found["weekdays"][0] == "Monday" and len(found["weekdays"]) == 7
    assert found["weekday_start"] == [3] * 7


def test_plan_lists_only_the_launches_to_apply_for(client, monkeypatch):
    many = [launch(day) for day in range(20)]
    monkeypatch.setattr(core, "launches", lambda: many)
    found = client.post("/api/plan", json=body()).json()["launches"]
    assert len(found) == 3
    assert found[0]["flow_typical"] == "normal"
    assert found[0]["code"] == "SLT"


def test_plan_compares_the_odds_for_all_rivers_then_each(client):
    found = client.post("/api/plan", json=body()).json()["odds"]
    assert [row["river"] for row in found] == [None, "Salt"]
    assert found[0]["recommended"] == pytest.approx(0.2)
    assert found[0]["common"] == found[0]["random"] == pytest.approx(0.2)


def test_the_page_gets_each_rivers_launch_dates(client):
    river = client.get("/api/rivers").json()["rivers"][0]
    assert river["launches"] == ["2027-06-01", "2027-06-02"]


def test_the_page_gets_each_rivers_code(client):
    assert client.get("/api/rivers").json()["rivers"][0]["code"] == "SLT"


def test_days_away_remove_the_launches_they_touch(client):
    away = {"away": ["2027-06-01"]}
    found = client.post("/api/plan", json=body(**away)).json()
    assert [row["date"] for row in found["launches"]] == ["2027-06-02"]


def test_a_rivers_own_priority_is_used(client, monkeypatch):
    better = launch(1) | {"flow_years": [3, 3, 1], "odds": 0.3}
    monkeypatch.setattr(core, "launches", lambda: [launch(), better, launch(2)])
    flow_only = {"odds": 0, "flow": 3, "temperature": 0, "weekday": 0}
    own = {"rivers": {"Salt": {"priority": flow_only}}}
    dates = [
        row["date"]
        for row in client.post("/api/plan", json=body(**own)).json()["launches"]
    ]
    assert dates == ["2027-06-01", "2027-06-03", "2027-06-02"]


def test_a_weekday_rated_no_removes_its_launches(client, monkeypatch):
    no_tuesday = {"weekday": [3, 0, 3, 3, 3, 3, 3]}
    many = [launch(day) for day in range(10)]
    monkeypatch.setattr(core, "launches", lambda: many)
    found = client.post("/api/plan", json=body(**no_tuesday)).json()
    assert "Tuesday" not in {row["weekday"] for row in found["launches"]}
    own = {"rivers": {"Salt": no_tuesday}}
    found = client.post("/api/plan", json=body(**own)).json()
    assert "Tuesday" not in {row["weekday"] for row in found["launches"]}


def test_too_few_launches_widen_to_a_weekday_rated_no_and_mark_it(client):
    no_tuesday = {"weekday": [3, 0, 3, 3, 3, 3, 3]}
    found = client.post("/api/plan", json=body(**no_tuesday)).json()
    assert found["widened"] == {"Salt": {"flow": [], "temperature": [], "weekday": [1]}}
    marked = {row["weekday"]: row["widened"] for row in found["launches"]}
    assert marked == {"Tuesday": True, "Wednesday": False}


def test_a_plans_launches_link_to_their_lottery(client):
    found = client.post("/api/plan", json=body()).json()["launches"][0]
    assert found["lottery_url"] == "https://www.recreation.gov/permits/1"


def test_a_rivers_own_days_are_used_for_days_away(client):
    away = {"away": ["2027-06-03"], "rivers": {"Salt": {"days": 1}}}
    assert len(client.post("/api/plan", json=body(**away)).json()["launches"]) == 2
    away["rivers"] = {"Salt": {}}
    assert client.post("/api/plan", json=body(**away)).json()["unavailable"] == ["Salt"]


def test_a_rivers_own_categories_replace_the_partys(client):
    own = {"rivers": {"Salt": {"flow": flow(s1=1)}}}
    found = client.post("/api/plan", json=body(**own)).json()
    assert found["widened"]["Salt"]["flow"] == [2, 3]


def test_a_river_with_no_matching_launch_is_widened_and_marked(client):
    found = client.post("/api/plan", json=body(flow=flow(s1=1))).json()
    assert found["widened"] == {
        "Salt": {"flow": [2, 3], "temperature": [], "weekday": []}
    }
    assert found["launches"][0]["widened"] is True


@pytest.mark.parametrize(
    "changes",
    [
        {"flow": flow()},
        {"flow": [1]},
        {"flow": flow(s2=4)},
        {"flow": flow(s2=-1, s3=2)},
        {"flow": flow(s3=2)[:-1] + [None]},
        {"temperature": [0, 0, 1, 0, 0, 0, 0]},
        {"priority": {"odds": 4, "flow": 2, "temperature": 2}},
        {"priority": {"odds": -1, "flow": 2, "temperature": 2}},
        {"priority": {"odds": None, "flow": 2, "temperature": 2}},
        {"priority": 5},
        {"rivers": {"Salt": {"days": 0}}},
        {"rivers": {"Salt": {"flow": flow()}}},
        {"away": ["not a date"]},
        {"weekday": [0] * 7},
        {"weekday": [3] * 6},
        {"weekday": [3, 3, 3, 3, 3, 3, None]},
        {"rivers": {"Salt": {"weekday": [0] * 7}}},
    ],
)
def test_bad_requests_are_refused(client, changes):
    assert client.post("/api/plan", json=body(**changes)).status_code == 422


def test_core_plan_uses_the_cached_launches(monkeypatch):
    monkeypatch.setattr(core, "launches", lambda: [launch()])
    party = sg.Party(
        sg.Preferences({3: 1}, {2: 1}),
        {"Salt": sg.Considered()},
        1,
        {"applicant": []},
    )
    assert len(core.plan(party)["launches"]) == 1


KEY = "salty-orange-otters"


def person(**changes):
    return {
        "flow": flow(s3=3, s4=3),
        "temperature": temperature(s2=3),
        "priority": {"odds": 2, "flow": 2, "temperature": 2, "weekday": 2},
        "rivers": {},
        "away": [],
    } | changes


@pytest.fixture
def parties(monkeypatch):
    calls = []

    def record(name, result):
        def call(*args):
            calls.append((name, *args))
            return result() if callable(result) else result

        return call

    monkeypatch.setattr(core, "create_party", record("create", "new-key-of-words"))
    monkeypatch.setattr(
        core, "party_view", lambda key: {"key": key} if key == KEY else None
    )
    monkeypatch.setattr(core, "save_party", record("party", True))
    monkeypatch.setattr(core, "save_applicant", record("applicant", True))
    monkeypatch.setattr(core, "remove_applicant", record("remove", True))
    monkeypatch.setattr(core, "party_plan", record("plan", {"launches": []}))
    monkeypatch.setattr(
        core,
        "lock",
        record("lock", datetime.datetime(2026, 11, 14, tzinfo=datetime.UTC)),
    )
    monkeypatch.setattr(core, "unlock", record("unlock", True))
    return calls


def test_a_partys_link_serves_the_page_and_other_paths_do_not(client):
    assert "<h1>max-float</h1>" in client.get(f"/{KEY}").text
    assert client.get("/favicon.ico").status_code == 404
    assert client.get("/api/party/not-key").status_code == 404


def test_creating_a_party_gives_its_key_and_passes_the_clients_address(client, parties):
    body = {
        "name": " Gen ",
        "minimum": None,
        "rivers": {"Salt": 4},
        "applicant": person(),
    }
    response = client.post(
        "/api/party", json=body, headers={"x-forwarded-for": "203.0.113.9, 10.0.0.1"}
    )
    assert response.status_code == 201
    assert response.json() == {"key": "new-key-of-words"}
    _, ip, minimum, rivers, name, applicant = parties[0]
    assert (ip, minimum, rivers, name) == ("203.0.113.9", None, {"Salt": 4}, "Gen")
    assert applicant.priority == [2, 2, 2, 2]
    assert applicant.flow == flow(s3=3, s4=3)


def test_an_address_past_its_limit_is_told_to_wait(client, monkeypatch):
    def refuse(*args):
        raise service.party.TooManyParties

    monkeypatch.setattr(core, "create_party", refuse)
    body = {"name": "Gen", "rivers": {}, "applicant": person()}
    assert client.post("/api/party", json=body).status_code == 429


@pytest.mark.parametrize(
    "body",
    [
        {"name": "  ", "rivers": {}, "applicant": person()},
        {"name": "Gen/Sam", "rivers": {}, "applicant": person()},
        {"name": "..", "rivers": {}, "applicant": person()},
        {"name": "Gen", "rivers": {}},
        {"name": "Gen", "rivers": {"Salt": 0}, "applicant": person()},
        {"name": "Gen", "rivers": {}, "applicant": person(flow=flow(s3=4))},
        {"name": "Gen", "rivers": {}, "applicant": person(flow=[None] * 6)},
    ],
)
def test_bad_parties_are_refused(client, parties, body):
    assert client.post("/api/party", json=body).status_code == 422
    assert parties == []


def test_an_applicant_saves_with_rows_not_rated_yet(client, parties):
    blank = person(
        flow=[None] * 7,
        temperature=[0] * 6,
        priority={"odds": None, "flow": 3, "temperature": None, "weekday": None},
    )
    assert client.put(f"/api/party/{KEY}/applicants/Gen", json=blank).status_code == 200
    applicant = parties[-1][3]
    assert applicant.flow == [None] * 7
    assert applicant.priority == [None, 3, None, None]


def test_planning_or_done_before_rating_is_a_conflict(client, parties, monkeypatch):
    def unrated(*_):
        raise core.NotRated

    monkeypatch.setattr(core, "party_plan", unrated)
    monkeypatch.setattr(core, "mark_done", unrated)
    for path in ("/plan", "/applicants/Gen/done"):
        refused = client.post(f"/api/party/{KEY}{path}")
        assert refused.status_code == 409
        assert refused.json()["detail"] == "Rate every row of the preferences first."


def test_reading_a_party(client, parties):
    assert client.get(f"/api/party/{KEY}").json() == {"key": KEY}
    assert client.get("/api/party/some-other-key-words").status_code == 404


def test_saving_the_team_and_an_applicant(client, parties):
    assert (
        client.put(
            f"/api/party/{KEY}", json={"minimum": 2, "rivers": {"Salt": None}}
        ).status_code
        == 200
    )
    own = {"Salt": {"priority": {"odds": 3, "flow": 0, "temperature": 0, "weekday": 0}}}
    response = client.put(
        f"/api/party/{KEY}/applicants/Gen", json=person(rivers=own, away=["2027-06-01"])
    )
    assert response.status_code == 200
    _, key, name, applicant = parties[1]
    assert (key, name) == (KEY, "Gen")
    assert applicant.rivers["Salt"].priority == [3, 0, 0, 0]
    assert applicant.away == [D]
    assert applicant.weekday == [3] * 7
    weekend = person(weekday=[0, 0, 0, 0, 1, 3, 3])
    client.put(f"/api/party/{KEY}/applicants/Gen", json=weekend)
    assert parties[-1][3].weekday == [0, 0, 0, 0, 1, 3, 3]
    parties.pop()
    assert client.delete(f"/api/party/{KEY}/applicants/Gen").status_code == 200
    assert parties[2] == ("remove", KEY, "Gen")


def test_saving_to_a_key_that_opens_nothing_is_not_found(client, monkeypatch):
    monkeypatch.setattr(core, "save_party", lambda *args: False)
    response = client.put("/api/party/some-other-key-words", json={"rivers": {}})
    assert response.status_code == 404


def test_planning_for_the_team_or_one_applicant(client, parties, monkeypatch):
    assert client.post(f"/api/party/{KEY}/plan").json() == {"launches": []}
    assert parties[-1] == ("plan", KEY, None)
    client.post(f"/api/party/{KEY}/plan", params={"applicant": "Gen"})
    assert parties[-1] == ("plan", KEY, "Gen")

    def unknown(key, applicant=None):
        raise KeyError(applicant)

    monkeypatch.setattr(core, "party_plan", unknown)
    assert (
        client.post(f"/api/party/{KEY}/plan", params={"applicant": "Who"}).status_code
        == 404
    )


def test_locking_and_unlocking(client, parties):
    assert client.post(f"/api/party/{KEY}/lock").json() == {
        "locked": "2026-11-14T00:00:00Z"
    }
    assert client.post(f"/api/party/{KEY}/unlock").status_code == 200
    assert [call[0] for call in parties] == ["lock", "unlock"]


def test_locking_a_plan_with_no_launches_is_a_conflict(client, parties, monkeypatch):
    def nothing(key):
        raise core.NothingToLock

    monkeypatch.setattr(core, "lock", nothing)
    assert client.post(f"/api/party/{KEY}/lock").status_code == 409


def test_locking_before_everyone_is_done_is_a_conflict(client, parties, monkeypatch):
    def waiting(key):
        raise core.NotDone(["Sam", "Kit"])

    monkeypatch.setattr(core, "lock", waiting)
    refused = client.post(f"/api/party/{KEY}/lock")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Not done yet: Sam, Kit."


def test_removing_an_applicant_while_locked_in_is_a_conflict(
    client, parties, monkeypatch
):
    def locked(key, name):
        raise core.Locked

    monkeypatch.setattr(core, "remove_applicant", locked)
    assert client.delete(f"/api/party/{KEY}/applicants/Gen").status_code == 409


def test_done_marks_an_applicant_or_says_why_not(client, parties, monkeypatch):
    when = datetime.datetime(2026, 11, 17, tzinfo=datetime.UTC)
    answers = {"Gen": when, "Sam": core.NoRivers, "Kit": core.Locked}

    def mark(key, name):
        if key != KEY or name not in answers:
            raise KeyError(name)
        if isinstance(answers[name], type):
            raise answers[name]
        return answers[name]

    monkeypatch.setattr(core, "mark_done", mark)
    done = client.post(f"/api/party/{KEY}/applicants/Gen/done")
    assert done.status_code == 200
    assert done.json() == {"done": "2026-11-17T00:00:00Z"}
    no_rivers = client.post(f"/api/party/{KEY}/applicants/Sam/done")
    assert no_rivers.status_code == 409 and "river" in no_rivers.json()["detail"]
    assert client.post(f"/api/party/{KEY}/applicants/Kit/done").status_code == 409
    assert client.post(f"/api/party/{KEY}/applicants/Who/done").status_code == 404
    monkeypatch.setattr(core, "mark_done", lambda key, name: None)
    assert client.post(f"/api/party/{KEY}/applicants/Gen/done").status_code == 404


def test_done_before_splitting_a_shared_lottery_is_a_conflict(
    client, parties, monkeypatch
):
    def unsplit(*_):
        raise core.NotSplit

    monkeypatch.setattr(core, "mark_done", unsplit)
    refused = client.post(f"/api/party/{KEY}/applicants/Gen/done")
    assert (
        refused.status_code == 409 and "shared application" in refused.json()["detail"]
    )


def test_done_before_ordering_rivers_to_avoid_overlap_is_a_conflict(
    client, parties, monkeypatch
):
    def unordered(*_):
        raise core.NotOrdered

    monkeypatch.setattr(core, "mark_done", unordered)
    refused = client.post(f"/api/party/{KEY}/applicants/Gen/done")
    assert refused.status_code == 409 and "in order" in refused.json()["detail"]


def test_an_applicant_saves_which_shared_choices_each_river_gets(client, parties):
    own = {"Yampa": {"slots": [2, 0]}, "Green - Gates of Lodore": {"slots": [1, 3]}}
    saved = client.put(f"/api/party/{KEY}/applicants/Gen", json=person(rivers=own))
    assert saved.status_code == 200
    assert parties[-1][3].rivers["Yampa"].slots == [0, 2]
    twice = {"Yampa": {"slots": [1, 1]}}
    assert (
        client.put(
            f"/api/party/{KEY}/applicants/Gen", json=person(rivers=twice)
        ).status_code
        == 422
    )
