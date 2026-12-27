"""Exercise the push and bot-commit comparisons without contacting GitHub."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import refresh_data as refresh
from refresh_data import git


class RefreshTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        git("init", "-q")
        git("config", "user.name", "Data tests")
        git("config", "user.email", "test@example.invalid")
        git("config", "commit.gpgsign", "false")
        git("remote", "add", "origin", ".")
        self.cards = Path("latest-data/TerumiCharacterData.json")
        self.jp = Path("latest-data-jp/TerumiSupportCardData.json")
        self.cards.parent.mkdir()
        self.jp.parent.mkdir()
        self.cards.write_text('[{"cardId":1},{"cardId":2}]')
        self.jp.write_text('[{"supportCardId":1}]')
        self.races = Path("latest-data/TerumiRaceData.json")
        self.schedules = [
            {"instanceId": 593503, "month": 5, "day": 26, "time": 2},
            {"instanceId": 593501, "month": 5, "day": 26, "time": 2},
        ]
        self.races.write_text(json.dumps([{"raceId": 5935, "schedules": self.schedules}]))
        git("add", ".")
        git("commit", "-qm", "before")
        self.before = git("rev-parse", "HEAD")

    def run_push(self, export=None):
        git("add", ".")
        git("commit", "-qm", "input")
        env = {"BEFORE": self.before, "MODE": "push", "GITHUB_OUTPUT": "output"}
        with patch.dict(os.environ, env), patch.object(refresh, "export", side_effect=export) as mock:
            refresh.main()
        outputs = dict(line.split("=", 1) for line in Path("output").read_text().splitlines())
        return json.loads(outputs["targets"]), json.loads(outputs["files"]), mock

    def test_global_export_with_same_data(self):
        refresh.GLOBAL_DB.parent.mkdir()
        refresh.GLOBAL_DB.touch()
        targets, _, mock = self.run_push()
        mock.assert_called_once_with(jp=False)
        self.assertEqual(targets, [])

    def test_combined_direct_change_and_bot_export(self):
        self.cards.write_text('[{"cardId":1},{"cardId":2,"name":"new"}]')
        refresh.JP_DB.parent.mkdir()
        refresh.JP_DB.touch()

        def do_export(jp):
            self.assertTrue(jp)
            self.jp.write_text('[{"supportCardId":1},{"supportCardId":2}]')
            git("add", self.jp)

        targets, files, _ = self.run_push(do_export)
        self.assertEqual(targets, ["umaguide", "drafter", "umaguide-jp"])
        self.assertEqual(files, {"global": [self.cards.name], "jp": [self.jp.name]})

    def test_unchanged_rows_and_unmapped_jp_files(self):
        self.cards.write_text('[ { "cardId": 2 }, { "cardId": 1 } ]')
        Path("latest-data-jp/TerumiFactorData.json").write_text('[{"id":1}]')
        targets, _, mock = self.run_push()
        mock.assert_not_called()
        self.assertEqual(targets, [])

    def test_jp_supports_only_update_guide(self):
        self.jp.write_text('[{"supportCardId":1},{"supportCardId":2}]')
        targets, _, mock = self.run_push()
        mock.assert_not_called()
        self.assertEqual(targets, ["umaguide-jp"])

    def test_jp_skills_update_both_jp_branches(self):
        skills = self.jp.with_name("TerumiSimpleSkillData.json")
        skills.write_text('[{"skillId":1}]')
        targets, files, _ = self.run_push()
        self.assertEqual(targets, ["umaguide-jp", "drafter-jp"])
        self.assertEqual(files, {"global": [], "jp": [skills.name]})

    def test_global_and_jp_characters_get_independent_prs(self):
        self.cards.write_text('[{"cardId":1},{"cardId":2},{"cardId":3}]')
        self.jp.with_name(self.cards.name).write_text('[{"cardId":1}]')
        targets, files, _ = self.run_push()
        self.assertEqual(targets, ["umaguide", "drafter", "umaguide-jp", "drafter-jp"])
        self.assertEqual(files, {"global": [self.cards.name], "jp": [self.cards.name]})

    def test_manual_drafter_backfill_uses_tracked_exports(self):
        env = {"MODE": "drafter-jp", "BEFORE": "", "GITHUB_OUTPUT": "output"}
        with patch.dict(os.environ, env), patch.object(refresh, "export") as export, \
                patch.object(refresh, "sync_jp") as mirror:
            refresh.main()
        export.assert_not_called()
        mirror.assert_not_called()
        self.assertIn('targets=["drafter-jp"]', Path("output").read_text().splitlines())

    def test_reordered_race_schedules_do_not_publish(self):
        self.races.write_text(json.dumps([{"raceId": 5935, "schedules": self.schedules[::-1]}]))
        targets, files, _ = self.run_push()
        self.assertEqual(targets, [])
        self.assertEqual(files["global"], [])

    def test_changed_race_time_still_publishes(self):
        self.schedules[0]["time"] = 3
        self.races.write_text(json.dumps([{"raceId": 5935, "schedules": self.schedules[::-1]}]))
        targets, files, _ = self.run_push()
        self.assertEqual(targets, ["umaguide", "drafter"])
        self.assertEqual(files["global"], [self.races.name])

    def test_lost_ids_fail_closed(self):
        self.cards.write_text('[{"cardId":1}]')
        with self.assertRaisesRegex(ValueError, "lost existing IDs"):
            self.run_push()

    def test_invalid_or_duplicate_records(self):
        for raw in [b"[]", b"{}", b"invalid", b'[{"cardId":1},{"cardId":1}]']:
            with self.assertRaises(ValueError):
                refresh.records(self.cards, raw)


if __name__ == "__main__":
    unittest.main()
