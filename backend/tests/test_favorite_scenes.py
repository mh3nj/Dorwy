import unittest

from dorwy.favorite_scenes.service import (
    add_favorite_scene,
    list_favorite_scenes,
    remove_favorite_scene,
)
from tests.helpers import insert_media, temp_library


class FavoriteScenesServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_add_favorite_scene_stores_all_fields(self) -> None:
        scene = add_favorite_scene(
            self.conn,
            self.media_id,
            timestamp_seconds=5400,
            scene_name="The rain scene",
            reason="Perfect use of music",
            personal_notes="Cried both times",
        )
        self.assertEqual(scene["scene_name"], "The rain scene")
        self.assertEqual(scene["reason"], "Perfect use of music")

    def test_list_returns_in_timestamp_order(self) -> None:
        add_favorite_scene(self.conn, self.media_id, timestamp_seconds=200, scene_name="Later")
        add_favorite_scene(self.conn, self.media_id, timestamp_seconds=50, scene_name="Earlier")

        scenes = list_favorite_scenes(self.conn, self.media_id)
        self.assertEqual([s["scene_name"] for s in scenes], ["Earlier", "Later"])

    def test_remove_favorite_scene(self) -> None:
        scene = add_favorite_scene(self.conn, self.media_id, scene_name="Gone soon")
        remove_favorite_scene(self.conn, scene["id"])
        self.assertEqual(list_favorite_scenes(self.conn, self.media_id), [])

    def test_favorite_scene_feeds_the_timeline_distinctly_from_bookmarks(self) -> None:
        add_favorite_scene(self.conn, self.media_id, timestamp_seconds=100, scene_name="Scene")
        event = self.conn.execute(
            "SELECT event_type FROM timeline_events WHERE media_id = ?", (self.media_id,)
        ).fetchone()
        self.assertEqual(event["event_type"], "favorite_scene")

    def test_favorite_scene_notifies(self) -> None:
        from dorwy.notifications.service import list_notifications

        add_favorite_scene(self.conn, self.media_id, scene_name="Great moment")
        feed = list_notifications(self.conn)
        self.assertTrue(any(n["category"] == "favorite_scenes" for n in feed))


if __name__ == "__main__":
    unittest.main()
