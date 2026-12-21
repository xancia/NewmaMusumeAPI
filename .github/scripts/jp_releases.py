"""Add missing release metadata for the JP roster in an UmaGuide checkout."""

import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from refresh_data import records


STATS = {101: "Speed", 105: "Stamina", 102: "Power", 103: "Guts", 106: "Wit"}
SPECIAL = {2: "Pal", 3: "Group"}


def quoted(value: str) -> str:
    """Escape data as a double-quoted JSON or TypeScript string."""
    return json.dumps(value, ensure_ascii=False)


def unbracket(title: str) -> str:
    """Remove only the outer brackets used by the JP dictionary."""
    return title[1:-1] if title.startswith("[") and title.endswith("]") else title


def read_master(path: Path) -> tuple[dict, dict, dict]:
    """Use the first pickup for outfits and include non-banner SSRs by start date."""
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        pickups = dict(db.execute("""
            SELECT ga.card_id, MIN(g.start_date)
            FROM gacha_available ga JOIN gacha_data g ON g.id = ga.gacha_id
            WHERE ga.is_pickup = 1 GROUP BY ga.card_id
        """))
        supports = dict(db.execute("SELECT id, start_date FROM support_card_data"))
        text = {(category, index): value for category, index, value in db.execute(
            'SELECT category, "index", text FROM text_data WHERE category IN (5, 6, 372)'
        )}
    return pickups, supports, text


def release_rows(source: str, array: str, key: str) -> tuple[dict[int, int], int]:
    """Locate existing entries without evaluating TypeScript or rewriting helpers."""
    start = source.index("[\n", source.index(f"export const {array}:")) + 2
    end = source.index("\n];", start - 1) + 1
    positions = {}
    # Entries can span lines. Ignore braces and escaped quotes inside strings.
    row = re.compile(r'^(?:[ \t]*//.*\n)*[ \t]*(\{(?:[^"{}]|"(?:\\.|[^"\\])*")*\},)', re.MULTILINE)
    body = source[start:end]
    for match in row.finditer(body):
        field = re.search(rf'\b{key}:\s*"(\d+)"', match[1])
        if not field or int(field[1]) in positions:
            raise ValueError(f"Missing or duplicate {key} in {array}")
        positions[int(field[1])] = start + match.start()
    if re.sub(r"(?m)^\s*//.*$", "", row.sub("", body)).strip():
        raise ValueError(f"Unexpected entry format in {array}")
    return positions, end


def insert_releases(source: str, positions: dict, end: int, dates: dict,
                    additions: dict, review: dict) -> str:
    """Insert by date without moving existing entries, even curated exceptions."""
    inserts = defaultdict(list)
    for card in sorted(additions, key=lambda key: (dates.get(key) or float("inf"), key), reverse=True):
        date = dates.get(card)
        if date:
            pos = next((pos for old, pos in positions.items()
                        if dates.get(old) and dates[old] < date), end)
        else:
            pos = next(iter(positions.values()), end)
            review["Confirm placement (no release date, added at the top)"].append(card)
        fields = ", ".join(f"{key}: {quoted(value)}" for key, value in additions[card].items())
        inserts[pos].append("  { " + fields + " },\n")
    for pos in sorted(inserts, reverse=True):
        source = source[:pos] + "".join(inserts[pos]) + source[pos:]
    return source


def add_outfit(source: str, catalog: dict, chara: int, card: int,
               japanese: str, english: str, title: str) -> str:
    """Append one raw title, retaining inline and multiline jpumas.json blocks."""
    key = str(chara)
    pair = f'"{card}": {quoted(title)}'
    if key not in catalog:
        catalog[key] = {"name": [japanese, english], "outfits": {str(card): title}}
        pos = len(source[:source.rindex("}")].rstrip())
        block = (f'\n  "{key}": {{\n    "name": [{quoted(japanese)}, {quoted(english)}],'
                 f'\n    "outfits": {{\n      {pair}\n    }}\n  }}')
        return source[:pos] + ("," if len(catalog) > 1 else "") + block + source[pos:]

    outfits = catalog[key]["outfits"]
    start = source.index("{", source.index('"outfits"', source.index(f'"{key}"')))
    current, end = json.JSONDecoder().raw_decode(source, start)
    if current != outfits:
        raise ValueError(f"Cannot locate outfits for character {chara}")
    pos = len(source[:end - 1].rstrip())
    separator = "\n      " if "\n" in source[start:end] else " "
    outfits[str(card)] = title
    return source[:pos] + ("," if current else "") + separator + pair + source[pos:]


def update_releases(data: Path, master: Path) -> list[str]:
    """Fill gaps using only exported IDs. Return review notes for the private JP PR."""
    def roster(name: str) -> dict:
        raw = (data / "JP" / f"{name}JPOriginal.json").read_bytes()
        rows = records(Path(f"{name}.json"), raw)
        if any(type(k) is not int or type(v["charaId"]) is not int for k, v in rows.items()):
            raise ValueError(f"Expected numeric card and character IDs in {name}")
        return rows

    characters = roster("TerumiCharacterData")
    supports = roster("TerumiSupportCardData")
    translations = json.loads((data / "JP/dictJP.json").read_bytes())
    pickups, starts, text = read_master(master)
    paths = [data / name for name in ("releaseorder.ts", "supportreleaseorder.ts", "jpumas.json")]
    originals = [path.read_bytes().decode("utf-8") for path in paths]
    umas, ssrs, raw = [s.replace("\r\n", "\n") for s in originals]
    outfits, uma_end = release_rows(umas, "releaseOrder", "outfitId")
    cards, ssr_end = release_rows(ssrs, "supportReleaseOrder", "supportCardId")
    catalog = json.loads(raw)
    owners = {int(card): int(key) for key, entry in catalog.items() for card in entry["outfits"]}
    review = defaultdict(list)

    def name_for(row: dict, card: int) -> str:
        chara = row["charaId"]
        key = str(chara)
        name = (translations["charaName"].get(key)
                or (catalog[key]["name"][1] if key in catalog else None)
                or text.get((372, chara)))
        if not name:
            review["Translate character names"].append(card)
        return name or row["charaName"]

    new_umas = {}
    # Work oldest-first so a debut and its alternate in one batch are distinct.
    # Launch outfits can have no pickup. Count those already listed as debuts.
    seen = {characters[k]["charaId"] for k in outfits if k in characters and not pickups.get(k)}
    for card in sorted(characters, key=lambda k: (pickups.get(k) or float("inf"), k)):
        row = characters[card]
        chara = row["charaId"]
        if card in owners and owners[card] != chara:
            raise ValueError(f"Outfit {card} belongs to a different character in jpumas.json")
        if card in outfits:
            seen.add(chara)
        if card in owners and card in outfits:
            continue
        name = name_for(row, card)
        title = text.get((5, card)) or row["cardTitle"]
        if card not in owners:
            japanese = text.get((6, chara)) or row["charaName"]
            raw = add_outfit(raw, catalog, chara, card, japanese, name, title)
        if card not in outfits:
            variant = ""
            if chara in seen:
                variant = unbracket(translations["charaTitle"].get(str(card)) or title)
                review["Confirm alternate outfit labels, including seasonal tags"].append(card)
            new_umas[card] = {"name": name, "variant": variant, "outfitId": str(card)}
            seen.add(chara)

    new_ssrs = {}
    for card, row in supports.items():
        if card in cards or row["rarity"] != 3:
            continue
        kind = row["supportCardType"]
        stat = STATS.get(row["commandId"]) if kind == 1 else SPECIAL.get(kind)
        if not stat:
            review["Add SSRs with unknown support types manually"].append(card)
            continue
        title = translations["supportCardTitle"].get(str(card))
        if not title:
            review["Review untranslated SSR titles"].append(card)
        new_ssrs[card] = {
            "name": name_for(row, card), "type": stat,
            "title": unbracket(title or row["supportCardTitle"]), "supportCardId": str(card),
        }

    umas = insert_releases(umas, outfits, uma_end, pickups, new_umas, review)
    ssrs = insert_releases(ssrs, cards, ssr_end, starts, new_ssrs, review)
    if json.loads(raw) != catalog:
        raise ValueError("Unexpected changes to jpumas.json")
    for path, old, new in zip(paths, originals, (umas, ssrs, raw)):
        if "\r\n" in old:
            new = new.replace("\n", "\r\n")
        if old != new:
            path.write_bytes(new.encode("utf-8"))
    return [f"- {reason} for " + ", ".join(f"`{card}`" for card in sorted(ids))
            for reason, ids in review.items()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guide", type=Path, required=True, help="Path to the UmaGuide checkout")
    parser.add_argument("--mdb", type=Path, default=Path(__file__).resolve().parents[2] / "JP/master.mdb")
    args = parser.parse_args()
    for note in update_releases(args.guide / "docs/.vitepress/theme/data", args.mdb):
        print(note)
