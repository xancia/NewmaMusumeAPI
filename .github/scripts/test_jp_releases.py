"""Exercise the JP release updater with an isolated site and a small JP master."""

import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from jp_releases import release_rows, update_releases
import sync_data


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.jp = self.data / "JP"
        self.jp.mkdir()
        self.master = self.jp / "master.mdb"
        db = sqlite3.connect(self.master)
        db.executescript("""
            CREATE TABLE gacha_data (id, start_date);
            CREATE TABLE gacha_available (gacha_id, card_id, is_pickup);
            CREATE TABLE support_card_data (id, start_date);
            CREATE TABLE text_data (category, "index", text);
            INSERT INTO gacha_data VALUES (1, 100), (2, 200), (3, 300), (4, 400);
            INSERT INTO gacha_available VALUES
                (1, 101, 1), (3, 303, 1), (1, 202, 0), (4, 202, 1), (2, 202, 1),
                (4, 404, 1), (4, 999, 1);
            INSERT INTO support_card_data VALUES (30, 100), (31, 300), (32, 300), (33, 200);
            INSERT INTO text_data VALUES
                (5, 202, '[原文]'), (6, 42, 'テスト'), (372, 42, 'Test Name');
        """)
        db.close()
        self.umas = self.data / "releaseorder.ts"
        self.ssrs = self.data / "supportreleaseorder.ts"
        self.catalog = self.data / "jpumas.json"
        self.umas.write_bytes(b'export const releaseOrder: ReleaseEntry[] = [\r\n'
                              b'  { name: "Curated", variant: "Winter", outfitId: "303" },\r\n'
                              b'  {\r\n    name: "Old", variant: "", outfitId: "101",\r\n  },\r\n'
                              b'];\r\n// keep this helper\r\n')
        self.ssrs.write_bytes(b'export const supportReleaseOrder: SupportReleaseEntry[] = [\n'
                              b'  // Curated exception\n  { supportCardId: "30" },\n];\n')
        self.catalog.write_bytes(b'{\n  "1": { "name": ["A", "Old"], "outfits": { "101": "Keep" } }\n}')
        self.characters = self.jp / "TerumiCharacterDataJPOriginal.json"
        self.characters.write_text(json.dumps([
            {"cardId": card, "charaId": chara, "charaName": "A", "cardTitle": f"[{card}]"}
            for card, chara in [(303, 1), (101, 1), (404, 42), (202, 1)]
        ]))
        self.supports = self.jp / "TerumiSupportCardDataJPOriginal.json"
        self.supports.write_text(json.dumps([
            {"supportCardId": card, "rarity": rarity, "charaId": 1, "charaName": "A",
             "supportCardType": kind, "commandId": 106, "supportCardTitle": "[Raw]"}
            for card, rarity, kind in [(30, 3, 1), (31, 3, 1), (32, 3, 2), (33, 3, 3), (34, 2, 1)]
        ]))
        (self.jp / "dictJP.json").write_text(json.dumps({
            "charaName": {"1": "Translated"}, "charaTitle": {"202": '[A "quote"]'},
            "supportCardTitle": {"31": "[English]"},
        }))

    def snapshot(self):
        return [path.read_bytes() for path in (self.umas, self.ssrs, self.catalog)]

    def test_first_pickup_and_raw_catalog_are_additive(self):
        notes = "\n".join(update_releases(self.data, self.master))
        source = self.umas.read_text()
        order, _ = release_rows(source, "releaseOrder", "outfitId")
        self.assertEqual(list(order), [404, 303, 202, 101])
        self.assertIn('name: "Test Name", variant: ""', source)
        self.assertIn('name: "Translated", variant: "A \\"quote\\""', source)
        self.assertIn('variant: "Winter"', source)
        self.assertTrue(self.umas.read_bytes().endswith(b"// keep this helper\r\n"))
        self.assertNotIn(b"\n", self.umas.read_bytes().replace(b"\r\n", b""))
        self.assertIn("202", notes)
        catalog = json.loads(self.catalog.read_bytes())
        self.assertEqual(catalog["1"]["outfits"], {"101": "Keep", "202": "[原文]", "303": "[303]"})
        self.assertEqual(catalog["42"], {"name": ["テスト", "Test Name"], "outfits": {"404": "[404]"}})
        first = self.snapshot()
        self.assertEqual(update_releases(self.data, self.master), [])
        self.assertEqual(self.snapshot(), first)

    def test_non_pickup_ssrs_special_types_and_ties(self):
        notes = "\n".join(update_releases(self.data, self.master))
        source = self.ssrs.read_text()
        order, _ = release_rows(source, "supportReleaseOrder", "supportCardId")
        self.assertEqual(list(order), [32, 31, 33, 30])
        self.assertIn('type: "Wit", title: "English"', source)
        self.assertIn('type: "Pal", title: "Raw"', source)
        self.assertIn('type: "Group"', source)
        self.assertIn('// Curated exception\n  { supportCardId: "30" }', source)
        self.assertIn("32", notes)
        self.assertNotIn("31", notes)

    def test_direct_json_ahead_of_master(self):
        rows = json.loads(self.characters.read_bytes())
        rows.append({"cardId": 505, "charaId": 42, "charaName": "B", "cardTitle": "[New]"})
        self.characters.write_text(json.dumps(rows))
        notes = update_releases(self.data, self.master)
        self.assertTrue(any("no release date" in line and "505" in line for line in notes))
        self.assertEqual(json.loads(self.catalog.read_bytes())["42"]["outfits"]["505"], "[New]")
        self.assertIn('variant: "New"', self.umas.read_text())

    def test_refuse_unrecognized_format_before_writing(self):
        self.ssrs.write_bytes(self.ssrs.read_bytes().replace(b'  { support', b'  ...custom,\n  { support'))
        first = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Unexpected entry format"):
            update_releases(self.data, self.master)
        self.assertEqual(first, self.snapshot())

    def test_pending_metadata_is_rebuilt_but_unrelated_changes_skip_it(self):
        with patch.object(sync_data, "GUIDE", self.data), patch.object(sync_data, "API", self.data):
            first = self.snapshot()
            self.assertEqual(sync_data.update_jp([], set()), [])
            self.assertEqual(first, self.snapshot())
            self.assertTrue(sync_data.update_jp([], {"releaseorder.ts"}))
            self.assertNotEqual(first, self.snapshot())

    def test_jp_review_notes_go_to_workflow_output(self):
        output = self.data / "output"
        pending = self.data / "pending.txt"
        pending.write_text("docs/.vitepress/theme/data/jpumas.json\n")
        env = {"TARGET": "umaguide-jp", "FILES": '{"jp":[]}', "GITHUB_OUTPUT": str(output)}
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.data)
        with patch.dict(os.environ, env), patch.object(sync_data, "GUIDE", self.data), \
                patch.object(sync_data, "API", self.data):
            sync_data.main()
        body = output.read_text()
        self.assertIn("review<<END_REVIEW\n### JP release review", body)
        self.assertIn("202", body)
        self.assertNotIn("Translated", body)
        self.assertTrue(body.endswith("END_REVIEW\n"))
