"""Build UmaDrafter's English JP catalogue and the web assets derived from it."""

from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess

from jp_releases import insert_releases, read_master, release_rows, unbracket
from refresh_data import records


# English labels can include Japanese punctuation, e.g. a middle dot.
JAPANESE = re.compile(r"[ぁ-ゖァ-ヺ一-鿿ｦ-ﾝ]")
LOOKUPS = (
    "charaId", "baseSpeed", "baseStamina", "basePower", "baseGuts", "baseWisdom",
    "aptitudeTurf", "aptitudeDirt", "aptitudeShort", "aptitudeMile", "aptitudeMiddle",
    "aptitudeLong", "aptitudeRunner", "aptitudeLeader", "aptitudeBetweener", "aptitudeChaser",
)


def load_rows(source, assets, name):
    """Index the JP export and both app rosters by the API's key, even for *JP.json."""
    raw = source / f"{name}.json"
    dest = assets / "JP" / f"{name}JP.json"
    current, previous, shared = [
        records(raw, path.read_bytes()) for path in (raw, dest, assets / raw.name)
    ]
    if any(type(key) is not int for key in current):
        raise ValueError(f"Expected numeric IDs in {raw}")
    if previous.keys() - current.keys():
        raise ValueError(f"Refusing to remove existing IDs from {dest}")
    return dest, current, previous, shared


def save_rows(path, current, previous):
    if current != previous:
        path.write_text(json.dumps(list(current.values()), ensure_ascii=False, indent=2),
                        encoding="utf-8")


def localized(previous, translated, raw):
    """Keep curated text, but allow a later dictionary update to fill a JP fallback."""
    if previous and not JAPANESE.search(previous):
        return previous
    return translated or raw


def playable(row):
    """Mirror isPlayableCharacterRow in packages/shared/src/data/characters.ts."""
    return row["cardId"] < 9_000_000 and all(row.get(field) is not None for field in LOOKUPS)


def update_skills(source, assets, translations, review):
    path, skills, previous, shared = load_rows(source, assets, "TerumiSimpleSkillData")
    for key, row in skills.items():
        for field in ("skillName", "skillDesc"):
            translation = translations[field].get(str(key)) or shared.get(key, {}).get(field)
            row[field] = localized(previous.get(key, {}).get(field), translation, row[field])
        if JAPANESE.search(row["skillName"]) or JAPANESE.search(row["skillDesc"]):
            review["Translate JP skills"].append(key)
    save_rows(path, skills, previous)


def update_cards(source, assets, translations, text, review):
    path, cards, previous, shared = load_rows(source, assets, "TerumiCharacterData")
    # catalogue.ts shares lookups between regions. Keep JP skills, dates and voice actors.
    for key, row in shared.items():
        if not playable(row):
            continue
        if key not in cards or any(cards[key].get(field) != row[field] for field in LOOKUPS):
            raise ValueError(f"JP lookup fields disagree with Global for card {key}")

    names = {row["charaId"]: row["charaName"] for row in previous.values()}
    for key, row in cards.items():
        chara = row["charaId"]
        if type(chara) is not int or (key in previous and previous[key]["charaId"] != chara):
            raise ValueError(f"Invalid or changed character ID for card {key}")
        if key in previous and playable(previous[key]) and not playable(row):
            raise ValueError(f"JP card {key} is no longer playable")
        if key in shared:
            row["charaName"] = shared[key]["charaName"]
            row["cardTitle"] = shared[key]["cardTitle"]
        else:
            name = translations["charaName"].get(str(chara)) or text.get((372, chara))
            row["charaName"] = localized(names.get(chara), name, row["charaName"])
            row["cardTitle"] = localized(previous.get(key, {}).get("cardTitle"),
                                         translations["charaTitle"].get(str(key)), row["cardTitle"])
        if not row["charaName"].strip():
            raise ValueError(f"Missing name for card {key}")
        if JAPANESE.search(row["charaName"]) or JAPANESE.search(row["cardTitle"] or ""):
            review["Translate JP characters or outfit titles"].append(key)
    save_rows(path, cards, previous)
    return cards, cards.keys() - previous.keys()


def guide_variants(path):
    """Read only the variant strings. Never copy executable TypeScript into Drafter."""
    source = path.read_text(encoding="utf-8")
    positions, end = release_rows(source, "releaseOrder", "outfitId")
    labels = {}
    for card, pos in reversed(positions.items()):
        match = re.search(r'\bvariant:\s*("(?:\\.|[^"\\])*")', source[pos:end])
        if match:
            labels[card] = json.loads(match[1])
        end = pos
    return labels


def update_order(path, cards, pickups, variants, review):
    source = path.read_text(encoding="utf-8")
    positions, end = release_rows(source, "releaseOrder", "outfitId")
    seen = {cards[key]["charaId"] for key in positions if key in cards}
    additions = {}
    for key in sorted(cards.keys() - positions.keys(), key=lambda k: (pickups.get(k) or float("inf"), k)):
        row = cards[key]
        if not playable(row):
            continue
        variant = variants.get(key, "")
        if not variant and row["charaId"] in seen:
            variant = unbracket(row["cardTitle"] or "") or str(key)
            review["Confirm alternate outfit labels"].append(key)
        additions[key] = {"name": row["charaName"], "variant": variant, "outfitId": str(key)}
        seen.add(row["charaId"])
    if additions:
        path.write_text(insert_releases(source, positions, end, pickups, additions, review),
                        encoding="utf-8")


def check_art(repo, data, cards, added, review):
    mappings = (data / "iconMappings.ts").read_text(encoding="utf-8")
    icons = dict(re.findall(r"^\s*(\d+):\s*(\d+),", mappings, re.MULTILINE))
    public = repo / "apps/web/public"
    for key in added:
        stem = f'{cards[key]["charaId"]}_{icons.get(str(key), key)}'
        if not (public / f"uma/chara_stand_{stem}.webp").is_file():
            review["Check missing portraits and iconMappings.ts"].append(key)
        if not (public / f"uma-icon/chr_icon_{stem}_01.webp").is_file():
            review["Check missing character icons and iconMappings.ts"].append(key)


def update_title_count(web, before, after, added, review):
    """Only advance the app's pinned fallback count for new outfits with Latin titles."""
    old = {int(key) for key, entry in before.items() if not entry.get("title")}
    new = {int(key) for key, entry in after.items() if not entry.get("title")}
    if old == new:
        return
    if not old <= new or not (new - old) <= added:
        raise ValueError("Unexpected title fallbacks in jpDisplayNames.json")
    test = web / "src/features/drafter/i18n/draftText.test.ts"
    source = test.read_text(encoding="utf-8")
    assertion = "expect(names.filter((entry) => !entry.title).length).toBe"
    pin = f"{assertion}({len(old)});"
    if source.count(pin) != 1:
        raise ValueError("Review the existing JP title fallback count in draftText.test.ts")
    test.write_text(source.replace(pin, f"{assertion}({len(new)});"), encoding="utf-8")
    review[f"Check new English title fallbacks ({len(old)} → {len(new)})"].extend(new - old)


def generate(web, script, *args):
    """Report missing IDs without logging the private generators' character labels."""
    try:
        subprocess.run(["node", "--experimental-strip-types", f"scripts/{script}.mjs", *args],
                       cwd=web, check=True, capture_output=True)
    except subprocess.CalledProcessError as error:
        stderr = (error.stderr or b"").decode("utf-8", errors="replace")
        missing = re.findall(r"utx_ico_skill_\d+\.webp", stderr)
        if missing:
            raise RuntimeError("Missing JP skill icons: " + ", ".join(missing)) from error
        raise RuntimeError(f"Run {script}.mjs in apps/web with the updated JP data for details") from error


def update_drafter_jp(api: Path, repo: Path, guide: Path) -> list[str]:
    source = api / "latest-data-jp"
    data = repo / "packages/shared/src/data"
    assets = data / "assets"
    web = repo / "apps/web"
    guide_data = guide / "docs/.vitepress/theme/data"
    translations = json.loads((guide_data / "JP/dictJP.json").read_bytes())
    pickups, _, text = read_master(api / "JP/master.mdb")
    review = defaultdict(list)
    cards, added = update_cards(source, assets, translations, text, review)
    update_skills(source, assets, translations, review)
    update_order(data / "releaseOrder.ts", cards, pickups,
                 guide_variants(guide_data / "releaseorder.ts"), review)
    check_art(repo, data, cards, added, review)

    names = assets / "jpDisplayNames.json"
    before = json.loads(names.read_bytes())
    raw = source / "TerumiCharacterData.json"
    generate(web, "generate-jp-display-names", "--from", raw.resolve())
    raw_cards = records(raw, raw.read_bytes())
    fallback_ok = {key for key in added if raw_cards[key].get("cardTitle")
                   and not JAPANESE.search(raw_cards[key]["cardTitle"])}
    update_title_count(web, before, json.loads(names.read_bytes()), fallback_ok, review)
    generate(web, "generate-broadcast-uma-profiles", "--region", "jp",
             "--icons-from", (guide / "docs/src/public/icon/skill").resolve())
    return [f"- {reason} for " + ", ".join(f"`{key}`" for key in sorted(keys))
            for reason, keys in review.items()]
