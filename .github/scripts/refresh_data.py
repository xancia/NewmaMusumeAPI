"""Import updated game databases and stage only validated changes on an Actions runner."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile


MIRROR = "repos/y3nly/UmaMusumeMetaMasterMDB"
JP_DB = Path("JP/master.mdb")
GLOBAL_DB = Path("global/master.mdb")
ROW_KEYS = {
    "SuccessionRelation": "relationType",
    "SuccessionRelationMember": "id",
    "TerumiCasualUmaData": "charaId",
    "TerumiCharacterData": "cardId",
    "TerumiFactorData": "id",
    "TerumiRaceData": "raceId",
    "TerumiSimpleSkillData": "skillId",
    "TerumiSupportCardData": "supportCardId",
}
ROSTER = {"TerumiCharacterData", "TerumiSimpleSkillData", "TerumiSupportCardData"}
GUIDE_JP = ROSTER | {"TerumiCasualUmaData", "TerumiRaceData"}
DRAFTER_JP = {"TerumiCharacterData", "TerumiSimpleSkillData"}


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def database_version(path, jp):
    """Check the language and use the latest banner to detect older snapshots."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError(f"{path} failed SQLite validation")
        name = db.execute("SELECT text FROM text_data WHERE category=6 AND `index`=1001").fetchone()
        expected = "スペシャルウィーク" if jp else "Special Week"
        if name != (expected,):
            raise ValueError(f"Unexpected database language in {path}")
        return int(db.execute("SELECT MAX(start_date) FROM gacha_data").fetchone()[0])


def sync_jp():
    """Fetch just the advertised blob. Never execute the mirror's scripts."""
    sha = subprocess.check_output(
        ["gh", "api", f"{MIRROR}/contents/master/master.mdb", "--jq", ".sha"], text=True
    ).strip()
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Invalid JP mirror blob ID")
    if JP_DB.exists() and git("hash-object", JP_DB) == sha:
        print("JP mirror is unchanged.")
        return False

    JP_DB.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=JP_DB.parent) as tmp:
        candidate = Path(tmp) / "master.mdb"
        with candidate.open("wb") as out:
            subprocess.run(
                ["gh", "api", f"{MIRROR}/git/blobs/{sha}", "-H", "Accept: application/vnd.github.raw+json"],
                stdout=out, check=True,
            )
        if git("hash-object", candidate) != sha:
            raise ValueError("Download does not match the JP mirror blob ID")
        version = database_version(candidate, jp=True)
        if JP_DB.exists() and version < database_version(JP_DB, jp=True):
            raise ValueError("JP mirror has older banners than the tracked database")
        candidate.replace(JP_DB)
    print(f"Using {MIRROR} blob {sha}")
    git("add", "--", JP_DB)
    return True


def export(jp):
    suffix = "-jp" if jp else ""
    db = JP_DB if jp else GLOBAL_DB
    if not db.is_file() or not db.stat().st_size:
        raise ValueError(f"Missing or empty database: {db}")
    database_version(db, jp)
    compose = ["docker", "compose", "-p", f"refresh{suffix}", "-f", f"docker-compose{suffix}.yml"]
    try:
        subprocess.run([*compose, "up", "-d", "--wait", "--wait-timeout", "360",
                        f"umamusume-db{suffix}"], check=True)
        subprocess.run([*compose, "run", "--rm", "-T", "--no-deps", f"db-loader{suffix}"], check=True)
        subprocess.run(["docker", "compose", "-f", "docker-compose-export.yml",
                        "run", "--rm", "-T", "--build", "export", *(["--jp"] if jp else [])], check=True)
    except subprocess.CalledProcessError:
        subprocess.run([*compose, "logs", "--tail", "80"])
        raise
    finally:
        subprocess.run([*compose, "down", "-v"], check=True)

    directory = Path("latest-data" + suffix)
    for name in ROW_KEYS:
        path = directory / f"{name}.json"
        if changed(path, "HEAD"):
            git("add", "--", path)


def records(path, raw):
    """Compare by ID so whitespace, object key order and top-level row order don't publish."""
    rows = json.loads(raw)
    key = ROW_KEYS.get(path.stem)
    if not key:
        return rows
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Expected a nonempty array in {path}")
    if path.stem == "TerumiRaceData":
        # Older exports can list same-day instances in any order. Compare by ID
        # without changing the chronological order in the published JSON.
        for race in rows:
            race["schedules"].sort(key=lambda entry: entry["instanceId"])
    indexed = {row[key]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError(f"Duplicate {key} in {path}")
    return indexed


def changed(path, before):
    current = records(path, path.read_bytes())
    if not git("ls-tree", before, "--", path):
        return True
    previous = records(path, subprocess.check_output(["git", "show", f"{before}:{path.as_posix()}"]))
    if path.stem in ROSTER and previous.keys() - current.keys():
        raise ValueError(f"{path} lost existing IDs. Check for stale or incomplete data.")
    return current != previous


def main():
    mode = os.environ["MODE"]
    before = os.environ.get("BEFORE") or "HEAD"
    if mode == "push" and before != "0" * 40:
        git("fetch", "--no-tags", "--depth=1", "origin", before)
        inputs = git("diff", "--name-only", before, "HEAD").splitlines()
        run_global = GLOBAL_DB.as_posix() in inputs
        run_jp = JP_DB.as_posix() in inputs
    else:
        if mode == "push":
            before, mode = "HEAD", "both"
        run_global = mode in ("global", "both")
        run_jp = sync_jp() if mode == "sync-jp" else mode in ("jp", "both")

    if run_global:
        export(jp=False)
    if run_jp:
        export(jp=True)

    # Include both directly pushed files and this run's staged exports.
    paths = git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=AM",
                before, "--", ":(glob)latest-data/*.json", ":(glob)latest-data-jp/*.json")
    updates = {"global": [], "jp": []}
    for filename in paths.splitlines():
        path = Path(filename)
        if changed(path, before):
            if path.parent.name == "latest-data":
                updates["global"].append(path.name)
            elif path.stem in GUIDE_JP:
                updates["jp"].append(path.name)
    targets = []
    if updates["global"]:
        targets.extend(["umaguide", "drafter"])
    if updates["jp"]:
        targets.append("umaguide-jp")
    if mode == "drafter-jp" or any(Path(name).stem in DRAFTER_JP for name in updates["jp"]):
        targets.append("drafter-jp")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"targets={json.dumps(targets)}", file=output)
        print(f"files={json.dumps(updates)}", file=output)
        print(f"exported_global={str(run_global).lower()}", file=output)
    print(f"Downstream changes: {updates}")


if __name__ == "__main__":
    main()
