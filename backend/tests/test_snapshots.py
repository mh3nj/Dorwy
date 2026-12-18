import unittest

from dorwy.bookmarks.service import add_bookmark
from dorwy.collections.service import create_collection
from dorwy.library.service import set_completed
from dorwy.notes.service import add_note
from dorwy.ratings.service import add_rating
from dorwy.snapshots import service as snapshots
from dorwy.tags.service import tag_media
from tests.helpers import insert_media, temp_library


class SnapshotCaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Princess Mononoke")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_manual_snapshot_captures_full_state(self):
        tag_media(self.conn, self.media_id, "favorites")
        add_note(self.conn, self.media_id, "First watch, loved it.")
        add_bookmark(self.conn, self.media_id, timestamp_seconds=600, name="Forest scene")
        add_rating(self.conn, self.media_id, overall=9.0)

        snapshot = snapshots.create_snapshot(self.conn, self.media_id, label="First year")

        self.assertEqual(snapshot["media_id"], self.media_id)
        self.assertEqual(snapshot["snapshot_type"], "manual")
        self.assertEqual(snapshot["label"], "First year")
        self.assertEqual(len(snapshot["state"]["tags"]), 1)
        self.assertEqual(len(snapshot["state"]["notes"]), 1)
        self.assertEqual(len(snapshot["state"]["bookmarks"]), 1)
        self.assertEqual(snapshot["state"]["rating"]["overall"], 9.0)

    def test_rejects_unknown_snapshot_type(self):
        with self.assertRaises(ValueError):
            snapshots.create_snapshot(self.conn, self.media_id, snapshot_type="scheduled")

    def test_rejects_missing_media(self):
        with self.assertRaises(ValueError):
            snapshots.create_snapshot(self.conn, 999999)

    def test_snapshot_is_independent_of_later_changes(self):
        add_rating(self.conn, self.media_id, overall=6.0)
        snapshot = snapshots.create_snapshot(self.conn, self.media_id)
        add_rating(self.conn, self.media_id, overall=10.0)

        frozen = snapshots.get_snapshot(self.conn, snapshot["id"])
        self.assertEqual(frozen["state"]["rating"]["overall"], 6.0)

    def test_list_snapshots_orders_newest_first(self):
        snapshots.create_snapshot(self.conn, self.media_id, label="Older")
        snapshots.create_snapshot(self.conn, self.media_id, label="Newer")
        results = snapshots.list_snapshots(self.conn, self.media_id)
        self.assertEqual([s["label"] for s in results], ["Newer", "Older"])

    def test_snapshot_creation_notifies(self):
        from dorwy.notifications.service import list_notifications

        snapshots.create_snapshot(self.conn, self.media_id, label="Milestone")
        feed = list_notifications(self.conn)
        self.assertTrue(any(n["category"] == "snapshot_created" for n in feed))


class AutomaticSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="The Wind Rises")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_unknown_trigger_creates_nothing(self):
        result = snapshots.maybe_create_automatic_snapshot(self.conn, self.media_id, "opened_app")
        self.assertIsNone(result)
        self.assertEqual(snapshots.list_snapshots(self.conn, self.media_id), [])

    def test_known_trigger_creates_an_automatic_snapshot(self):
        result = snapshots.maybe_create_automatic_snapshot(self.conn, self.media_id, "finished_series")
        self.assertIsNotNone(result)
        self.assertEqual(result["snapshot_type"], "automatic")
        self.assertEqual(result["trigger"], "finished_series")

    def test_completing_media_triggers_an_automatic_snapshot(self):
        set_completed(self.conn, self.media_id, True)
        results = snapshots.list_snapshots(self.conn, self.media_id)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["trigger"], "completed")

    def test_uncompleting_media_does_not_snapshot(self):
        set_completed(self.conn, self.media_id, False)
        self.assertEqual(snapshots.list_snapshots(self.conn, self.media_id), [])


class CompareSnapshotsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Nausicaä")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_compare_reports_rating_and_tag_changes(self):
        add_rating(self.conn, self.media_id, overall=7.0)
        tag_media(self.conn, self.media_id, "rewatch")
        snap_a = snapshots.create_snapshot(self.conn, self.media_id, label="Then")

        add_rating(self.conn, self.media_id, overall=9.5)
        tag_media(self.conn, self.media_id, "favorites")
        snap_b = snapshots.create_snapshot(self.conn, self.media_id, label="Now")

        diff = snapshots.compare_snapshots(self.conn, snap_a["id"], snap_b["id"])
        self.assertEqual(diff["rating_overall"], {"before": 7.0, "after": 9.5})
        self.assertEqual(diff["tags"]["added"], ["favorites"])
        self.assertEqual(diff["tags"]["removed"], [])

    def test_compare_requires_same_media(self):
        other_media_id = insert_media(self.conn, title="Different Movie")
        snap_a = snapshots.create_snapshot(self.conn, self.media_id)
        snap_b = snapshots.create_snapshot(self.conn, other_media_id)
        with self.assertRaises(ValueError):
            snapshots.compare_snapshots(self.conn, snap_a["id"], snap_b["id"])

    def test_compare_requires_both_snapshots_to_exist(self):
        snap_a = snapshots.create_snapshot(self.conn, self.media_id)
        with self.assertRaises(ValueError):
            snapshots.compare_snapshots(self.conn, snap_a["id"], 999999)

    def test_compare_with_no_changes_reports_none(self):
        add_rating(self.conn, self.media_id, overall=8.0)
        snap_a = snapshots.create_snapshot(self.conn, self.media_id)
        snap_b = snapshots.create_snapshot(self.conn, self.media_id)
        diff = snapshots.compare_snapshots(self.conn, snap_a["id"], snap_b["id"])
        self.assertIsNone(diff["rating_overall"])
        self.assertEqual(diff["tags"], {"added": [], "removed": []})


if __name__ == "__main__":
    unittest.main()
