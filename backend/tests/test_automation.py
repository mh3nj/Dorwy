import unittest

from dorwy.automation import service as automation
from dorwy.relationships.service import add_genre
from dorwy.tags.service import tag_media
from tests.helpers import insert_media, temp_library


class RuleCrudTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_create_rule_round_trips_conditions_and_actions(self):
        rule = automation.create_rule(
            self.conn,
            name="Masterpieces",
            trigger="rating_changed",
            conditions=[{"field": "rating", "operator": "at_least", "value": 9}],
            actions=[{"type": "add_collection", "collection_id": 1}],
        )
        self.assertEqual(rule["conditions"], [{"field": "rating", "operator": "at_least", "value": 9}])
        self.assertEqual(rule["actions"], [{"type": "add_collection", "collection_id": 1}])
        self.assertTrue(rule["enabled"])
        self.assertEqual(rule["priority"], "normal")

    def test_unknown_trigger_is_rejected(self):
        with self.assertRaises(ValueError):
            automation.create_rule(self.conn, name="x", trigger="nonsense", actions=[])

    def test_unknown_priority_is_rejected(self):
        with self.assertRaises(ValueError):
            automation.create_rule(self.conn, name="x", trigger="rating_changed", actions=[], priority="urgent")

    def test_unknown_action_type_is_rejected(self):
        with self.assertRaises(ValueError):
            automation.create_rule(
                self.conn, name="x", trigger="rating_changed", actions=[{"type": "delete_everything"}]
            )

    def test_unknown_condition_field_is_rejected(self):
        with self.assertRaises(ValueError):
            automation.create_rule(
                self.conn,
                name="x",
                trigger="rating_changed",
                actions=[],
                conditions=[{"field": "vibes", "operator": "equals", "value": "good"}],
            )

    def test_schedule_trigger_only_allows_notification_actions(self):
        with self.assertRaises(ValueError):
            automation.create_rule(
                self.conn,
                name="x",
                trigger="schedule",
                actions=[{"type": "set_favorite", "value": True}],
                trigger_config={"frequency": "weekly"},
            )
        # But a notification action is fine.
        rule = automation.create_rule(
            self.conn,
            name="Weekly reminder",
            trigger="schedule",
            actions=[{"type": "create_notification", "title": "Time to journal"}],
            trigger_config={"frequency": "weekly"},
        )
        self.assertEqual(rule["trigger"], "schedule")

    def test_list_rules_filters_by_group_and_enabled(self):
        automation.create_rule(self.conn, name="A", trigger="rating_changed", actions=[], group_name="Movies")
        automation.create_rule(
            self.conn, name="B", trigger="rating_changed", actions=[], group_name="Music", enabled=False
        )
        movies_only = automation.list_rules(self.conn, group_name="Movies")
        self.assertEqual([r["name"] for r in movies_only], ["A"])

        enabled_only = automation.list_rules(self.conn, enabled_only=True)
        self.assertEqual([r["name"] for r in enabled_only], ["A"])

    def test_update_rule_changes_only_given_fields(self):
        rule = automation.create_rule(self.conn, name="Original", trigger="rating_changed", actions=[])
        updated = automation.update_rule(self.conn, rule["id"], name="Renamed", priority="high")
        self.assertEqual(updated["name"], "Renamed")
        self.assertEqual(updated["priority"], "high")
        self.assertEqual(updated["trigger"], "rating_changed")

    def test_enable_disable_rule(self):
        rule = automation.create_rule(self.conn, name="X", trigger="rating_changed", actions=[], enabled=False)
        self.assertFalse(rule["enabled"])
        enabled = automation.enable_rule(self.conn, rule["id"])
        self.assertTrue(enabled["enabled"])
        disabled = automation.disable_rule(self.conn, rule["id"])
        self.assertFalse(disabled["enabled"])

    def test_delete_rule(self):
        rule = automation.create_rule(self.conn, name="X", trigger="rating_changed", actions=[])
        automation.delete_rule(self.conn, rule["id"])
        self.assertIsNone(automation.get_rule(self.conn, rule["id"]))

    def test_duplicate_rule_starts_disabled(self):
        original = automation.create_rule(
            self.conn,
            name="Original",
            trigger="rating_changed",
            actions=[{"type": "set_favorite", "value": True}],
            enabled=True,
        )
        duplicate = automation.duplicate_rule(self.conn, original["id"])
        self.assertEqual(duplicate["name"], "Original (copy)")
        self.assertFalse(duplicate["enabled"])
        self.assertEqual(duplicate["actions"], original["actions"])
        self.assertNotEqual(duplicate["id"], original["id"])

    def test_export_then_import_recreates_an_equivalent_disabled_rule(self):
        original = automation.create_rule(
            self.conn,
            name="Shareable",
            trigger="tag_added",
            conditions=[{"field": "tag", "operator": "equals", "value": "rewatch"}],
            actions=[{"type": "create_notification", "title": "Rewatch tagged"}],
            priority="high",
        )
        exported = automation.export_rule(self.conn, original["id"])
        self.assertNotIn("id", exported)

        imported = automation.import_rule(self.conn, exported)
        self.assertNotEqual(imported["id"], original["id"])
        self.assertFalse(imported["enabled"])
        self.assertEqual(imported["conditions"], original["conditions"])
        self.assertEqual(imported["actions"], original["actions"])
        self.assertEqual(imported["priority"], "high")


class ConditionEvaluationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Spirited Away", media_type="movie")
        self.conn.execute(
            "UPDATE media SET current_rating = 9.2, release_date = '2001-07-20', runtime_seconds = 7500, "
            "language = 'ja', country = 'JP', favorite = 1 WHERE id = ?",
            (self.media_id,),
        )
        self.conn.commit()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _media(self):
        from dorwy.library.service import get_media

        return get_media(self.conn, self.media_id)

    def test_media_type_condition(self):
        rule = {"conditions": [{"field": "media_type", "operator": "equals", "value": "movie"}]}
        self.assertTrue(automation.rule_matches(self.conn, rule, self._media()))
        rule["conditions"][0]["value"] = "album"
        self.assertFalse(automation.rule_matches(self.conn, rule, self._media()))

    def test_rating_at_least_and_at_most(self):
        at_least = {"conditions": [{"field": "rating", "operator": "at_least", "value": 9}]}
        self.assertTrue(automation.rule_matches(self.conn, at_least, self._media()))
        at_most = {"conditions": [{"field": "rating", "operator": "at_most", "value": 5}]}
        self.assertFalse(automation.rule_matches(self.conn, at_most, self._media()))

    def test_genre_condition_checks_real_relationship(self):
        add_genre(self.conn, self.media_id, "Fantasy")
        rule = {"conditions": [{"field": "genre", "operator": "equals", "value": "Fantasy"}]}
        self.assertTrue(automation.rule_matches(self.conn, rule, self._media()))
        rule["conditions"][0]["value"] = "Horror"
        self.assertFalse(automation.rule_matches(self.conn, rule, self._media()))

    def test_tag_condition(self):
        tag_media(self.conn, self.media_id, "favorites")
        rule = {"conditions": [{"field": "tag", "operator": "equals", "value": "favorites"}]}
        self.assertTrue(automation.rule_matches(self.conn, rule, self._media()))

    def test_year_condition_parses_release_date(self):
        rule = {"conditions": [{"field": "year", "operator": "at_least", "value": 2000}]}
        self.assertTrue(automation.rule_matches(self.conn, rule, self._media()))
        rule = {"conditions": [{"field": "year", "operator": "at_least", "value": 2010}]}
        self.assertFalse(automation.rule_matches(self.conn, rule, self._media()))

    def test_boolean_condition(self):
        rule = {"conditions": [{"field": "favorite", "operator": "equals", "value": True}]}
        self.assertTrue(automation.rule_matches(self.conn, rule, self._media()))

    def test_multiple_conditions_are_anded(self):
        rule = {
            "conditions": [
                {"field": "media_type", "operator": "equals", "value": "movie"},
                {"field": "rating", "operator": "at_least", "value": 9},
                {"field": "favorite", "operator": "equals", "value": False},  # this one fails
            ]
        }
        self.assertFalse(automation.rule_matches(self.conn, rule, self._media()))

    def test_missing_rating_never_matches_numeric_condition(self):
        media_id = insert_media(self.conn, title="Unrated")
        from dorwy.library.service import get_media

        rule = {"conditions": [{"field": "rating", "operator": "at_least", "value": 0}]}
        self.assertFalse(automation.rule_matches(self.conn, rule, get_media(self.conn, media_id)))


class RuleTestingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Test")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_dry_run_never_executes_actions(self):
        rule = automation.create_rule(
            self.conn,
            name="Would favorite",
            trigger="rating_changed",
            actions=[{"type": "set_favorite", "value": True}],
        )
        result = automation.test_rule(self.conn, rule["id"], self.media_id)
        self.assertTrue(result["would_match"])
        self.assertEqual(result["would_perform"], rule["actions"])

        from dorwy.library.service import get_media

        self.assertFalse(get_media(self.conn, self.media_id)["favorite"])  # unchanged

    def test_dry_run_reports_no_match_when_conditions_fail(self):
        rule = automation.create_rule(
            self.conn,
            name="High rated only",
            trigger="rating_changed",
            conditions=[{"field": "rating", "operator": "at_least", "value": 9}],
            actions=[{"type": "set_favorite", "value": True}],
        )
        result = automation.test_rule(self.conn, rule["id"], self.media_id)
        self.assertFalse(result["would_match"])
        self.assertEqual(result["would_perform"], [])


if __name__ == "__main__":
    unittest.main()
