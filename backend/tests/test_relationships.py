import unittest

from dorwy.relationships.service import (
    add_genre,
    add_person,
    list_genres_for_media,
    list_media_by_genre,
    list_media_by_person,
    list_people_for_media,
    merge_people,
    remove_genre,
    remove_person,
)
from tests.helpers import insert_media, temp_library


class TestRelationships(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Heat")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_person_creates_person_on_first_use(self):
        add_person(self.conn, self.media_id, "Michael Mann", role="director")
        people = list_people_for_media(self.conn, self.media_id)
        self.assertEqual([(p["name"], p["role"]) for p in people], [("Michael Mann", "director")])

    def test_same_person_can_hold_multiple_roles(self):
        add_person(self.conn, self.media_id, "Clint Eastwood", role="director")
        add_person(self.conn, self.media_id, "Clint Eastwood", role="actor", character_name="Walt")

        people = list_people_for_media(self.conn, self.media_id)
        self.assertEqual({p["role"] for p in people}, {"director", "actor"})

    def test_reusing_a_person_name_reuses_the_same_row(self):
        other_media_id = insert_media(self.conn, title="Collateral")
        add_person(self.conn, self.media_id, "Michael Mann", role="director")
        add_person(self.conn, other_media_id, "Michael Mann", role="director")

        results = list_media_by_person(self.conn, "Michael Mann")
        self.assertEqual({m["id"] for m in results}, {self.media_id, other_media_id})

    def test_remove_person_only_removes_that_role(self):
        add_person(self.conn, self.media_id, "Clint Eastwood", role="director")
        add_person(self.conn, self.media_id, "Clint Eastwood", role="actor")
        remove_person(self.conn, self.media_id, "Clint Eastwood", role="director")

        people = list_people_for_media(self.conn, self.media_id)
        self.assertEqual([p["role"] for p in people], ["actor"])

    def test_add_genre_and_list_for_media(self):
        add_genre(self.conn, self.media_id, "Crime")
        add_genre(self.conn, self.media_id, "Thriller")
        genres = {g["name"] for g in list_genres_for_media(self.conn, self.media_id)}
        self.assertEqual(genres, {"Crime", "Thriller"})

    def test_list_media_by_genre(self):
        add_genre(self.conn, self.media_id, "Crime")
        results = list_media_by_genre(self.conn, "Crime")
        self.assertEqual([m["id"] for m in results], [self.media_id])

    def test_remove_genre(self):
        add_genre(self.conn, self.media_id, "Crime")
        remove_genre(self.conn, self.media_id, "Crime")
        self.assertEqual(list_genres_for_media(self.conn, self.media_id), [])


class TestMergePeople(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Inception")
        add_person(self.conn, self.media_id, "Chris Nolan", role="director")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_merge_reassigns_credits(self):
        target = add_person(self.conn, self.media_id, "Christopher Nolan", role="writer")
        source_id = [p for p in list_people_for_media(self.conn, self.media_id) if p["name"] == "Chris Nolan"][0]["id"]

        merge_people(self.conn, source_id, target["id"])

        credits = list_people_for_media(self.conn, self.media_id)
        names = {c["name"] for c in credits}
        self.assertNotIn("Chris Nolan", names)
        roles_for_target = {c["role"] for c in credits if c["name"] == "Christopher Nolan"}
        self.assertEqual(roles_for_target, {"director", "writer"})

    def test_cannot_merge_a_person_into_themself(self):
        source_id = [p for p in list_people_for_media(self.conn, self.media_id) if p["name"] == "Chris Nolan"][0]["id"]
        with self.assertRaises(ValueError):
            merge_people(self.conn, source_id, source_id)


if __name__ == "__main__":
    unittest.main()
