"""Test the Drafter JP branch without a network, private repositories or Node."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import drafter_jp
import sync_data


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")


class DrafterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        self.api = Path("api/latest-data-jp")
        self.guide = Path("guide/docs/.vitepress/theme/data")
        self.assets = sync_data.DRAFTER
        self.web = Path("downstream/apps/web")
        self.cards = self.assets / "JP/TerumiCharacterDataJP.json"
        self.skills = self.assets / "JP/TerumiSimpleSkillDataJP.json"
        self.order = self.assets.parent / "releaseOrder.ts"
        self.names = self.assets / "jpDisplayNames.json"
        self.test = self.web / "src/features/drafter/i18n/draftText.test.ts"

        card = dict.fromkeys(drafter_jp.LOOKUPS, 1)
        card.update(cardId=101, charaName="Global", cardTitle="[Original]", skillIds="10")
        self.raw = [dict(card, cardId=key, charaId=key // 100, charaName="名前",
                         cardTitle="[新]" if key != 202 else "[Latin]", skillIds="11")
                    for key in (101, 102, 201, 202)]
        write(self.api / "TerumiCharacterData.json", self.raw)
        write(self.assets / "TerumiCharacterData.json", [card])
        write(self.cards, [card, dict(card, cardId=102, cardTitle="[Curated]")])
        skill = dict(skillId=10, skillName="Speed", skillDesc="Old", duration=2)
        write(self.assets / "TerumiSimpleSkillData.json", [skill])
        write(self.skills, [dict(skill, skillDesc="Curated")])
        write(self.api / "TerumiSimpleSkillData.json", [
            dict(skill, skillId=key, skillName="速度", skillDesc="新", duration=3) for key in (10, 11, 12)
        ])
        self.dictionary = {"charaName": {}, "charaTitle": {"102": "[Other]", "201": "[New]"},
                           "skillName": {"11": "Fast"}, "skillDesc": {"11": "Now"}}
        write(self.guide / "JP/dictJP.json", self.dictionary)
        self.order.write_text('export const releaseOrder: ReleaseEntry[] = [\n'
                              '  { name: "Global", variant: "Winter", outfitId: "102" },\n'
                              '  { name: "Global", variant: "", outfitId: "101" },\n];\n')
        (self.guide / "releaseorder.ts").write_text('export const releaseOrder: ReleaseEntry[] = [\n'
                                                  '  { variant: "Summer", outfitId: "202" },\n];\n')
        (self.assets.parent / "iconMappings.ts").write_text("  201: 250,\n")
        for art in ("uma/chara_stand_2_250.webp", "uma-icon/chr_icon_2_250_01.webp"):
            path = self.web / "public" / art
            path.parent.mkdir(parents=True)
            path.touch()
        write(self.names, {"101": {"title": "A"}, "102": {"title": "B"}})
        self.test.parent.mkdir(parents=True)
        self.test.write_text("expect(names.filter((entry) => !entry.title).length).toBe(0);\n")
        self.enterContext(patch.dict(os.environ, TARGET="drafter-jp", GITHUB_OUTPUT="output"))
        master = ({101: 1, 102: 2, 201: 3, 202: 4}, {}, {(372, 2): "Debut"})
        self.enterContext(patch.object(drafter_jp, "read_master", return_value=master))
        self.node = self.enterContext(patch.object(subprocess, "run", side_effect=self.generate))

    def generate(self, args, **kwargs):
        self.assertEqual(kwargs["cwd"], self.web)
        self.assertTrue(kwargs["check"])
        if "scripts/generate-jp-display-names.mjs" in args:
            self.assertEqual(args[-2:], ["--from", (self.api / "TerumiCharacterData.json").resolve()])
            write(self.names, {"101": {"title": "A"}, "102": {"title": "B"},
                               "201": {"title": "C"}, "202": {"name": "D"}})
        else:
            self.assertIn("scripts/generate-broadcast-uma-profiles.mjs", args)
            self.assertEqual(args[-4:-1], ["--region", "jp", "--icons-from"])

    def test_paired_refresh_preserves_labels_and_rebuilds_derivatives(self):
        sync_data.main()  # No pending.txt needed for this target.
        cards = json.loads(self.cards.read_bytes())
        skills = json.loads(self.skills.read_bytes())
        self.assertEqual([row["cardTitle"] for row in cards], ["[Original]", "[Curated]", "[New]", "[Latin]"])
        self.assertEqual(cards[0]["skillIds"], "11")
        self.assertEqual(cards[2]["charaName"], "Debut")
        self.assertEqual([row["skillDesc"] for row in skills], ["Curated", "Now", "新"])
        self.assertEqual(skills[0]["duration"], 3)
        order = self.order.read_text()
        self.assertIn('variant: "Summer", outfitId: "202"', order)
        self.assertIn('variant: "", outfitId: "201"', order)
        self.assertIn('variant: "Winter", outfitId: "102"', order)
        self.assertIn("toBe(1)", self.test.read_text())
        self.assertEqual(self.node.call_count, 2)
        review = Path("output").read_text(encoding="utf-8")
        self.assertIn("Translate JP skills", review)
        self.assertIn("12", review)
        self.assertIn("missing portraits", review)
        self.assertIn("202", review)
        self.assertNotIn("201", review)
        self.assertNotIn("Debut", review)
        files = list(Path("downstream").rglob("*.*"))
        snapshot = [p.read_bytes() for p in files]
        sync_data.main()
        self.assertEqual(snapshot, [p.read_bytes() for p in files])
        self.dictionary["skillName"]["12"] = "Later"
        write(self.guide / "JP/dictJP.json", self.dictionary)
        sync_data.main()
        self.assertEqual(json.loads(self.skills.read_bytes())[-1]["skillName"], "Later")

    def test_rejects_lost_ids_and_inconsistent_lookups(self):
        source = self.api / "TerumiCharacterData.json"
        write(source, self.raw[1:])
        with self.assertRaisesRegex(ValueError, "remove existing IDs"):
            sync_data.main()
        write(source, [dict(self.raw[0], baseSpeed=7), *self.raw[1:]])
        with self.assertRaisesRegex(ValueError, "lookup fields"):
            sync_data.main()
        self.node.assert_not_called()

    def test_existing_titles_cannot_silently_lose_their_translation(self):
        with self.assertRaisesRegex(ValueError, "Unexpected title fallbacks"):
            drafter_jp.update_title_count(self.web, {"101": {"title": "A"}}, {"101": {}}, {202}, {})
        self.assertIn("toBe(0)", self.test.read_text())

    def test_generator_failure_blocks_pr(self):
        self.node.side_effect = subprocess.CalledProcessError(
            1, "node", stderr=b"Private label\nMissing icon:\n  utx_ico_skill_302.webp"
        )
        with self.assertRaisesRegex(RuntimeError, "utx_ico_skill_302.webp") as caught:
            sync_data.main()
        self.assertNotIn("Private label", str(caught.exception))
        self.assertFalse(Path("output").exists())
