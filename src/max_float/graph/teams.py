"""`python -m max_float.graph.teams` deletes or resets teams by their team names.

    delete TEAM [TEAM ...]   delete teams, with their applicants and all they hold
    delete --all             delete every team and applicant
    reset TEAM [TEAM ...]    take every applicant out of teams, and unlock them
    reset --all              the same for every team

A team is its team name or its link. Deleting removes the team with its
applicants, their days away, rivers and applications. Resetting keeps the team,
its link and its rivers with their trip lengths and minimum, takes every
applicant out with all they hold, and unlocks it, so it can be joined again.

Before changing anything it saves a backup of every team it will change, as JSON,
to `config.BACKUPS` or to `--backup`, a folder or an `s3://bucket/prefix`. A backup
that fails changes nothing. `--no-backup` skips it. It asks first, unless `--yes`.
It needs the service's `MAX_FLOAT_SECRET`, as a team is matched by its key's hash.
"""

import argparse
import datetime
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from max_float import config, credentials
from max_float.graph import driver, party

Team = dict[str, object]


def team_name(text: str) -> str | None:
    """A team name from what someone typed: the name itself, or a link ending in
    it, in any case, with spaces or underscores for hyphens. None if it isn't one."""
    last = text.strip().lower().split("#")[0].split("?")[0].rstrip("/").split("/")[-1]
    name = re.sub(r"-+", "-", re.sub(r"[\s_,]+", "-", last)).strip("-")
    return name if party.is_key(name) else None


def plain(value: object) -> object:
    """A value as JSON holds it: dates and times as ISO text."""
    found = party.native(value)
    return found.isoformat() if hasattr(found, "isoformat") else str(found)


def backup(found: list[Team], to: str, when: datetime.datetime) -> str:
    """Save the teams as JSON to a folder, readable only by its owner, or to an
    `s3://bucket/prefix`, and return where."""
    body = json.dumps(
        {"saved": when.isoformat(), "teams": found}, default=plain, indent=1
    )
    name = f"teams-{when:%Y%m%dT%H%M%SZ}.json"
    if to.startswith("s3://"):
        bucket, _, prefix = to.removeprefix("s3://").partition("/")
        key = f"{prefix.rstrip('/')}/{name}" if prefix else name
        client = credentials.aws(config.AWS_CREDENTIALS).client("s3")
        client.put_object(
            Bucket=bucket, Key=key, Body=body.encode(), ServerSideEncryption="AES256"
        )
        return f"s3://{bucket}/{key}"
    folder = Path(to).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.touch(mode=0o600)
    path.write_text(body)
    return str(path)


def lines(found: list[Team]) -> list[str]:
    """A line for each team: when it was made, whether it's locked in, and its
    applicants. Never its team name, which only the one who typed it sees."""
    out = []
    for team in found:
        made = party.native(team["party"].get("created"))
        people = [each["applicant"].get("name", "") for each in team["applicants"]]
        out.append(
            "  ".join(
                [
                    f"{made:%Y-%m-%d %H:%M}" if made else "made at an unknown time",
                    "locked in" if team["party"].get("locked") else "planning ",
                    ", ".join(people) or "no applicants",
                ]
            )
        )
    return out


def run(
    arguments: Sequence[str] | None = None,
    confirm: Callable[[str], str] = input,
    now: Callable[[], datetime.datetime] = party.now,
) -> list[str]:
    """Do what the arguments ask and return what to print."""
    parser = argparse.ArgumentParser(
        prog="python -m max_float.graph.teams",
        description="Delete or reset teams by their team names.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("delete", "reset"):
        sub = commands.add_parser(command)
        which = sub.add_mutually_exclusive_group(required=True)
        which.add_argument("teams", nargs="*", default=[], metavar="TEAM")
        which.add_argument("--all", action="store_true", help="every team")
        saved = sub.add_mutually_exclusive_group()
        saved.add_argument(
            "--backup",
            default=str(config.BACKUPS),
            help="a folder, or s3://bucket/prefix (default: %(default)s)",
        )
        saved.add_argument("--no-backup", action="store_true", help="save no backup")
        sub.add_argument("--yes", action="store_true", help="don't ask first")
    asked = parser.parse_args(arguments)
    if not asked.all and not asked.teams:
        parser.error("name at least one team, or --all")
    said: list[str] = []
    names = []
    for text in asked.teams:
        name = team_name(text)
        if name is None:
            said.append(f"Not a team name: {text}")
        else:
            names.append(name)
    if not asked.all and not names:
        return [*said, "Nothing changed."]
    with driver() as connection, connection.session() as session:
        found = party.teams(session, None if asked.all else names)
        if not asked.all:
            there = {team["party"]["key_hash"] for team in found}
            said += [
                f"No team named {name}"
                for name in names
                if party.hashed(name) not in there
            ]
        if not found:
            return [*said, "Nothing changed."]
        people = sum(len(team["applicants"]) for team in found)
        what = (
            f"Delete these {len(found)} teams and their {people} applicants?"
            if asked.command == "delete"
            else f"Take the {people} applicants out of these {len(found)} teams, "
            "and unlock them?"
        )
        if not asked.yes:
            answer = confirm("\n".join([*said, *lines(found), f"{what} [y/N] "]))
            if answer.strip().lower() != "y":
                return ["Nothing changed."]
            said = []
        if not asked.no_backup:
            try:
                where = backup(found, asked.backup, now())
            except Exception as error:  # noqa: BLE001
                return [*said, f"Couldn't save the backup, so nothing changed: {error}"]
            said.append(f"Backup saved to {where}")
        hashes = [team["party"]["key_hash"] for team in found]
        if asked.command == "delete":
            count = party.remove_teams(session, hashes)
            return [*said, f"{count} teams deleted, with their {people} applicants."]
        count = party.empty_teams(session, hashes)
        return [*said, f"{count} teams reset: {people} applicants taken out."]


if __name__ == "__main__":
    print("\n".join(run()))
