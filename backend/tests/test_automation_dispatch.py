import unittest
from datetime import datetime, timedelta

from dorwy.automation import service as automation
from dorwy.library.service import get_media
from dorwy.notifications.service import list_notifications
from dorwy.tags.service import list_tags_for_media
from tests.helpers import insert_media, temp_library


class DispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Test")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_dispatch_runs_matching_enabled_rule(self):
        automation.create_rule(
            self.conn,
            name="Add tag on rating",
            trigger="rating_changed",
            actions=[{"type": "add_tag", "tag_name": "rated"}],
        )
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["matched"])
        names = {t["name"] for t in list_tags_for_media(self.conn, self.media_id)}
        self.assertIn("rated", names)

    def test_disabled_rule_never_runs(self):
        automation.create_rule(
            self.conn,
            name="Disabled",
            trigger="rating_changed",
            actions=[{"type": "add_tag", "tag_name": "rated"}],
            enabled=False,
        )
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(results, [])

    def test_rule_with_unmet_conditions_does_not_run(self):
        automation.create_rule(
            self.conn,
            name="High rated only",
            trigger="rating_changed",
            conditions=[{"field": "rating", "operator": "at_least", "value": 9}],
            actions=[{"type": "add_tag", "tag_name": "masterpiece"}],
        )
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(results, [])

    def test_wrong_trigger_never_matches(self):
        automation.create_rule(
            self.conn, name="On bookmark", trigger="bookmark_created", actions=[{"type": "set_favorite", "value": True}]
        )
        automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertFalse(get_media(self.conn, self.media_id)["favorite"])

    def test_priority_determines_execution_order(self):
        # Both rules set favorite/pinned; run order only observable via
        # automation_rule_runs insertion order.
        automation.create_rule(
            self.conn, name="Low", trigger="rating_changed", actions=[{"type": "add_tag", "tag_name": "low"}],
            priority="low",
        )
        automation.create_rule(
            self.conn, name="Critical", trigger="rating_changed", actions=[{"type": "add_tag", "tag_name": "critical"}],
            priority="critical",
        )
        automation.create_rule(
            self.conn, name="Normal", trigger="rating_changed", actions=[{"type": "add_tag", "tag_name": "normal"}],
            priority="normal",
        )
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual([r["rule_name"] for r in results], ["Critical", "Normal", "Low"])

    def test_sort_order_breaks_ties_within_same_priority(self):
        automation.create_rule(
            self.conn, name="Second", trigger="rating_changed", actions=[], sort_order=2
        )
        automation.create_rule(
            self.conn, name="First", trigger="rating_changed", actions=[], sort_order=1
        )
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual([r["rule_name"] for r in results], ["First", "Second"])

    def test_a_failing_action_does_not_block_other_rules(self):
        automation.create_rule(
            self.conn,
            name="Broken",
            trigger="rating_changed",
            actions=[{"type": "add_collection", "collection_id": 999999}],  # no such collection -> FK error
            priority="critical",
        )
        automation.create_rule(
            self.conn,
            name="Healthy",
            trigger="rating_changed",
            actions=[{"type": "add_tag", "tag_name": "still-works"}],
            priority="low",
        )
        results = automation.dispatch_event(self.conn, "rating_changed", self.media_id)
        self.assertEqual(len(results), 2)
        self.assertIsNotNone(results[0]["error"])
        self.assertIsNone(results[1]["error"])
        names = {t["name"] for t in list_tags_for_media(self.conn, self.media_id)}
        self.assertIn("still-works", names)

    def test_every_run_is_logged_with_the_triggering_event(self):
        rule = automation.create_rule(
            self.conn, name="Log me", trigger="bookmark_created", actions=[{"type": "add_tag", "tag_name": "x"}]
        )
        automation.dispatch_event(self.conn, "bookmark_created", self.media_id)
        runs = automation.list_rule_runs(self.conn, rule_id=rule["id"])
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["triggered_by"], "bookmark_created")
        self.assertEqual(runs[0]["media_id"], self.media_id)

    def test_clear_rule_runs(self):
        automation.create_rule(
            self.conn, name="X", trigger="bookmark_created", actions=[{"type": "add_tag", "tag_name": "x"}]
        )
        automation.dispatch_event(self.conn, "bookmark_created", self.media_id)
        self.assertEqual(len(automation.list_rule_runs(self.conn)), 1)
        cleared = automation.clear_rule_runs(self.conn)
        self.assertEqual(cleared, 1)
        self.assertEqual(automation.list_rule_runs(self.conn), [])


class SafetyTests(unittest.TestCase):
    """Part 9: SAFETY — 'Prevent infinite loops. Prevent recursive rules.'"""

    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Test")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_a_rule_cannot_retrigger_itself_via_its_own_action(self):
        # A rule on "tag_added" that adds a (different) tag would, if
        # unguarded, cause tag_added -> add_tag -> tag_added forever.
        automation.create_rule(
            self.conn,
            name="Tag chain",
            trigger="tag_added",
            actions=[{"type": "add_tag", "tag_name": "chained"}],
        )
        # Directly dispatching "tag_added" already recurses once via the
        # rule's own action; it must terminate, not loop forever.
        results = automation.dispatch_event(self.conn, "tag_added", self.media_id)
        self.assertEqual(len(results), 1)  # ran once, refused to re-trigger itself

    def test_max_depth_caps_a_chain_of_different_rules(self):
        # Build a chain: tag_added(a) -> add tag b -> tag_added(b) -> add tag c -> ...
        for i in range(automation.MAX_AUTOMATION_DEPTH + 3):
            automation.create_rule(
                self.conn,
                name=f"Chain {i}",
                trigger="tag_added",
                conditions=[{"field": "tag", "operator": "equals", "value": f"tag{i}"}],
                actions=[{"type": "add_tag", "tag_name": f"tag{i + 1}"}],
            )
        from dorwy.tags.service import tag_media

        tag_media(self.conn, self.media_id, "tag0")
        automation.dispatch_event(self.conn, "tag_added", self.media_id)

        tags = {t["name"] for t in list_tags_for_media(self.conn, self.media_id)}
        # The chain must stop well short of every rule firing.
        self.assertLess(len(tags), automation.MAX_AUTOMATION_DEPTH + 4)

    def test_dispatch_with_no_media_id_is_a_no_op(self):
        self.assertEqual(automation.dispatch_event(self.conn, "rating_changed", None), [])

    def test_set_favorite_action_cascades_only_on_real_change(self):
        automation.create_rule(
            self.conn,
            name="Pin on favorite",
            trigger="favorited",
            actions=[{"type": "set_pinned", "value": True}],
        )
        from dorwy.library.service import set_favorite

        set_favorite(self.conn, self.media_id, True)
        automation.dispatch_event(self.conn, "favorited", self.media_id)
        self.assertTrue(get_media(self.conn, self.media_id)["pinned"])

        # Running it again on an already-favorite/pinned item must not error
        # or double-log.
        automation.dispatch_event(self.conn, "favorited", self.media_id)
        runs = automation.list_rule_runs(self.conn)
        self.assertEqual(len(runs), 2)  # both dispatch_event calls matched once each — no cascade duplication


class ScheduledAutomationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_new_scheduled_rule_is_immediately_due(self):
        rule = automation.create_rule(
            self.conn,
            name="Weekly reminder",
            trigger="schedule",
            actions=[{"type": "create_notification", "title": "Reflect"}],
            trigger_config={"frequency": "weekly"},
        )
        due = automation.list_due_scheduled_rules(self.conn)
        self.assertEqual([r["id"] for r in due], [rule["id"]])

    def test_running_a_due_rule_marks_it_not_due_again_immediately(self):
        automation.create_rule(
            self.conn,
            name="Daily nudge",
            trigger="schedule",
            actions=[{"type": "create_notification", "title": "Log today"}],
            trigger_config={"frequency": "daily"},
        )
        results = automation.run_due_scheduled_rules(self.conn)
        self.assertEqual(len(results), 1)
        self.assertEqual(automation.list_due_scheduled_rules(self.conn), [])

    def test_due_again_after_the_period_elapses(self):
        automation.create_rule(
            self.conn,
            name="Daily nudge",
            trigger="schedule",
            actions=[{"type": "create_notification", "title": "Log today"}],
            trigger_config={"frequency": "daily"},
        )
        automation.run_due_scheduled_rules(self.conn)
        soon = datetime.now() + timedelta(hours=1)
        self.assertEqual(automation.list_due_scheduled_rules(self.conn, now=soon), [])

        next_day = datetime.now() + timedelta(days=1, minutes=1)
        due = automation.list_due_scheduled_rules(self.conn, now=next_day)
        self.assertEqual(len(due), 1)

    def test_scheduled_run_creates_a_notification(self):
        automation.create_rule(
            self.conn,
            name="Reminder",
            trigger="schedule",
            actions=[{"type": "create_notification", "title": "Weekly check-in", "category": "history_events"}],
            trigger_config={"frequency": "weekly"},
        )
        automation.run_due_scheduled_rules(self.conn)
        feed = list_notifications(self.conn)
        self.assertTrue(any(n["title"] == "Weekly check-in" for n in feed))

    def test_disabled_scheduled_rule_is_never_due(self):
        automation.create_rule(
            self.conn,
            name="Off",
            trigger="schedule",
            actions=[{"type": "create_notification", "title": "x"}],
            trigger_config={"frequency": "daily"},
            enabled=False,
        )
        self.assertEqual(automation.list_due_scheduled_rules(self.conn), [])

    def test_event_triggered_rule_is_never_in_due_schedules(self):
        automation.create_rule(
            self.conn, name="Not scheduled", trigger="rating_changed", actions=[{"type": "set_favorite", "value": True}]
        )
        self.assertEqual(automation.list_due_scheduled_rules(self.conn), [])


if __name__ == "__main__":
    unittest.main()
