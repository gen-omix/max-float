import datetime
import json
import stat

import pytest

from max_float import credentials
from max_float.graph import party, teams

WHEN = datetime.datetime(2026, 12, 1, 9, 30, tzinfo=datetime.UTC)
NAME = "sparkly-purple-cows"


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv(party.SECRET, "a server secret")


def team(name, people=("Gen", "Sam"), locked=None):
    return {
        "party": {
            "key_hash": party.hashed(name),
            "key": name,
            "created": WHEN,
            "locked": locked,
        },
        "considers": [{"river": "Salt", "days": 5}],
        "applicants": [
            {
                "applicant": {"name": person, "created": WHEN},
                "away": [datetime.date(2027, 3, 4)],
                "prefers": [{"river": "Salt", "slots": None}],
                "applies": [{"river": "Salt", "date": WHEN.date(), "choice": 1}],
            }
            for person in people
        ],
    }


class Connection:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def session(self):
        return self


@pytest.fixture
def graph(monkeypatch):
    stored = {NAME: team(NAME), "wild-teal-yaks": team("wild-teal-yaks", (), WHEN)}
    calls = []

    def found(session, keys=None):
        calls.append(("teams", keys))
        return [each for name, each in stored.items() if keys is None or name in keys]

    def changed(name):
        def call(session, hashes):
            calls.append((name, sorted(hashes)))
            return len(hashes)

        return call

    monkeypatch.setattr(teams, "driver", Connection)
    monkeypatch.setattr(party, "teams", found)
    monkeypatch.setattr(party, "remove_teams", changed("remove"))
    monkeypatch.setattr(party, "empty_teams", changed("empty"))
    return calls


def run(*arguments, answer="y", tmp_path=None):
    asked = []

    def confirm(text):
        asked.append(text)
        return answer

    extra = ["--backup", str(tmp_path)] if tmp_path is not None else []
    said = teams.run([*arguments, *extra], confirm, lambda: WHEN)
    return said, asked


def test_a_team_is_its_name_or_link_in_any_case():
    assert teams.team_name("Sparkly-Purple-Cows") == NAME
    assert teams.team_name("sparkly purple cows") == NAME
    assert teams.team_name(f"https://maxfloat.gen-omix.com/{NAME}/#created") == NAME
    assert teams.team_name("hello") is None


def test_delete_asks_first_backs_up_then_deletes_the_team(graph, tmp_path):
    said, asked = run("delete", NAME, tmp_path=tmp_path)
    assert "Gen, Sam" in asked[0] and NAME not in asked[0]
    assert "Delete these 1 teams and their 2 applicants?" in asked[0]
    assert graph[-1] == ("remove", [party.hashed(NAME)])
    saved = tmp_path / "teams-20261201T093000Z.json"
    assert said == [
        f"Backup saved to {saved}",
        "1 teams deleted, with their 2 applicants.",
    ]
    backed = json.loads(saved.read_text())
    assert backed["teams"][0]["party"]["key"] == NAME
    assert backed["teams"][0]["applicants"][1]["away"] == ["2027-03-04"]
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600


def test_declining_changes_nothing_and_saves_nothing(graph, tmp_path):
    said, _ = run("delete", NAME, answer="n", tmp_path=tmp_path)
    assert said == ["Nothing changed."]
    assert [call[0] for call in graph] == ["teams"]
    assert not list(tmp_path.iterdir())


def test_reset_all_empties_and_unlocks_every_team_without_asking(graph):
    said, asked = run("reset", "--all", "--yes", "--no-backup")
    assert asked == []
    assert graph == [
        ("teams", None),
        ("empty", sorted([party.hashed(NAME), party.hashed("wild-teal-yaks")])),
    ]
    assert said == ["2 teams reset: 2 applicants taken out."]


def test_a_failed_backup_changes_nothing(graph, tmp_path):
    taken = tmp_path / "a file"
    taken.write_text("")
    said, _ = run("delete", NAME, "--yes", "--backup", str(taken))
    assert said[-1].startswith("Couldn't save the backup, so nothing changed")
    assert [call[0] for call in graph] == ["teams"]


def test_a_backup_can_go_to_s3(graph, monkeypatch):
    sent = {}

    class Client:
        def put_object(self, **fields):
            sent.update(fields)

    class Session:
        def client(self, name):
            assert name == "s3"
            return Client()

    monkeypatch.setattr(credentials, "aws", lambda path: Session())
    said, _ = run("delete", NAME, "--yes", "--backup", "s3://backups/max-float/")
    assert sent["Bucket"] == "backups"
    assert sent["Key"] == "max-float/teams-20261201T093000Z.json"
    assert json.loads(sent["Body"])["teams"][0]["party"]["key"] == NAME
    assert (
        said[0] == "Backup saved to s3://backups/max-float/teams-20261201T093000Z.json"
    )


def test_unknown_names_are_said_and_change_nothing(graph):
    said, _ = run("delete", "quiet-gray-owls", "hello", "--yes", "--no-backup")
    assert said == [
        "Not a team name: hello",
        "No team named quiet-gray-owls",
        "Nothing changed.",
    ]
    assert [call[0] for call in graph] == ["teams"]


def test_teams_and_all_cant_be_given_together(graph):
    with pytest.raises(SystemExit):
        teams.run(["delete", NAME, "--all"])
    with pytest.raises(SystemExit):
        teams.run(["reset"])
