"""Prepare the subset of API data owned by one downstream pull request."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from drafter_jp import update_drafter_jp
from jp_releases import update_releases
from refresh_data import GUIDE_JP, ROSTER, records


API = Path("api")
REPO = Path("downstream")
GUIDE = REPO / "docs/.vitepress/theme/data"
DRAFTER = REPO / "packages/shared/src/data/assets"


def copy_data(source, dest):
    """Leave formatting and row order alone when the destination is already current."""
    data = records(source, source.read_bytes())
    if dest.exists():
        old = records(source, dest.read_bytes())
        if data == old:
            return False
        if source.stem in ROSTER and old.keys() - data.keys():
            raise ValueError(f"Refusing to remove existing IDs from {dest}")
    shutil.copyfile(source, dest)
    return True


def update_jp(files, pending):
    """Refresh changed and pending JP files, then derive metadata from the final roster."""
    source = API / "latest-data-jp"
    dest = GUIDE / "JP"
    translate = set()
    for name in sorted(GUIDE_JP):
        raw = source / f"{name}.json"
        working = dest / f"{name}JP.json"
        original = dest / f"{name}JPOriginal.json"
        if raw.name not in files and working.name not in pending and original.name not in pending:
            continue
        if name in ROSTER:
            if copy_data(raw, original) or not working.exists():
                shutil.copyfile(raw, working)
                translate.add(name)
        else:
            copy_data(raw, working)
    if translate:
        # UmaGuide's translator always rewrites all three working files.
        untouched = [dest / f"{name}JP.json" for name in ROSTER - translate]
        backups = {path: path.read_bytes() for path in untouched}
        subprocess.run(["node", "scripts/translate-data.mjs"], cwd=REPO, check=True)
        for path, previous in backups.items():
            path.write_bytes(previous)
        for name in translate:
            raw = source / f"{name}.json"
            working = dest / f"{name}JP.json"
            if records(raw, raw.read_bytes()).keys() != records(raw, working.read_bytes()).keys():
                raise ValueError(f"Translation changed the IDs in {working}")

    # The bot rebuilds its branch from dev, including on a later skills-only update.
    if translate & {"TerumiCharacterData", "TerumiSupportCardData"} or pending & {
        "releaseorder.ts", "supportreleaseorder.ts", "jpumas.json"
    }:
        return update_releases(GUIDE, API / "JP/master.mdb")
    return []


def update_voices():
    path = GUIDE / "CharacterVoiceLinesData.json"

    def counts():
        return {u["charaId"]: sum(len(c["lines"]) for c in u["categories"])
                for u in json.loads(path.read_bytes())["umas"]}

    previous = counts()
    subprocess.run([sys.executable, "scripts/extract_voice_lines.py", "--mdb",
                    str((API / "global/master.mdb").resolve())], cwd=REPO, check=True)
    current = counts()
    if any(current.get(key, -1) < count for key, count in previous.items()):
        raise ValueError("Voice lines decreased. Check the Global database.")


def write_review(notes):
    if notes:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print("review<<END_REVIEW", "### JP release review", *notes, "END_REVIEW",
                  sep="\n", file=output)


def main():
    target = os.environ["TARGET"]
    if target == "drafter-jp":
        # Rebuild the complete pair, including any unmerged changes from a prior run.
        write_review(update_drafter_jp(API, REPO, Path("guide")))
        return

    files = json.loads(os.environ["FILES"])
    pending = {Path(p).name for p in Path("pending.txt").read_text().splitlines()}
    if target == "umaguide-jp":
        write_review(update_jp(files["jp"], pending))
        return

    dest = GUIDE if target == "umaguide" else DRAFTER
    for source in (API / "latest-data").glob("*.json"):
        if source.name in files["global"] or source.name in pending:
            copy_data(source, dest / source.name)
    if target == "umaguide" and (
        os.environ["EXPORTED_GLOBAL"] == "true" or "CharacterVoiceLinesData.json" in pending
    ):
        update_voices()


if __name__ == "__main__":
    main()
