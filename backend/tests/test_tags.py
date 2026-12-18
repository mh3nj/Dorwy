import unittest

from dorwy.identity.service import add_alias, add_relationship, list_backlinks
from dorwy.tags.service import (
    count_media_by_tag,
    get_or_create_tag,
    list_all_tags,
    list_media_by_tag,
    list_tags_for_media,
    merge_tags,
    tag_media,
    untag_media,
)
from tests.helpers import insert_media, temp_library


class TestTags(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Blade Runner")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_tagging_creates_the_tag_on_first_use(self):
        tag_media(self.conn, self.media_id, "Cyberpunk")
        tags = list_tags_for_media(self.conn, self.media_id)
        self.assertEqual([t["name"] for t in tags], ["Cyberpunk"])

    def test_reusing_a_tag_name_reuses_the_same_tag_row(self):
        other_media_id = insert_media(self.conn, title="Ghost in the Shell")
        tag_media(self.conn, self.media_id, "Cyberpunk")
        tag_media(self.conn, other_media_id, "Cyberpunk")

        all_tags = list_all_tags(self.conn)
        self.assertEqual(len(all_tags), 1)
        self.assertEqual(all_tags[0]["usage_count"], 2)

    def test_user_created_tags_behave_like_any_other_tag(self):
        # No "built-in" flag or separate table — every tag is created
        # the same way, per Part 3: "User-created tags should behave
        # exactly like built-in tags."
        tag_media(self.conn, self.media_id, "my-made-up-tag")
        self.assertIn("my-made-up-tag", [t["name"] for t in list_all_tags(self.conn)])

    def test_untagging_removes_the_association_not_the_tag(self):
        tag_media(self.conn, self.media_id, "Cyberpunk")
        untag_media(self.conn, self.media_id, "Cyberpunk")

        self.assertEqual(list_tags_for_media(self.conn, self.media_id), [])
        # The tag itself still exists for reuse.
        self.assertEqual(len(list_all_tags(self.conn)), 1)

    def test_list_media_by_tag(self):
        tag_media(self.conn, self.media_id, "Cyberpunk")
        results = list_media_by_tag(self.conn, "Cyberpunk")
        self.assertEqual([m["id"] for m in results], [self.media_id])

    def test_count_media_by_tag_counts_and_respects_hidden(self):
        other_media_id = insert_media(self.conn, title="Ghost in the Shell")
        hidden_id = insert_media(self.conn, title="Hidden Cut")
        tag_media(self.conn, self.media_id, "Cyberpunk")
        tag_media(self.conn, other_media_id, "Cyberpunk")
        tag_media(self.conn, hidden_id, "Cyberpunk")
        self.conn.execute("UPDATE media SET hidden = 1 WHERE id = ?", (hidden_id,))
        self.conn.commit()

        self.assertEqual(count_media_by_tag(self.conn, "Cyberpunk"), 2)

    def test_empty_tag_name_is_rejected(self):
        with self.assertRaises(ValueError):
            tag_media(self.conn, self.media_id, "   ")


class TestMergeTags(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_a = insert_media(self.conn, title="Movie A")
        self.media_b = insert_media(self.conn, title="Movie B")
        self.source_id = get_or_create_tag(self.conn, "scifi")
        self.target_id = get_or_create_tag(self.conn, "Sci-Fi")
        tag_media(self.conn, self.media_a, "scifi")
        tag_media(self.conn, self.media_b, "Sci-Fi")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_merge_reassigns_tagged_media(self):
        merge_tags(self.conn, self.source_id, self.target_id)
        tagged = {row["id"] for row in list_media_by_tag(self.conn, "Sci-Fi")}
        self.assertEqual(tagged, {self.media_a, self.media_b})

    def test_merge_removes_the_source_tag(self):
        merge_tags(self.conn, self.source_id, self.target_id)
        names = {tag["name"] for tag in list_all_tags(self.conn)}
        self.assertNotIn("scifi", names)
        self.assertIn("Sci-Fi", names)

    def test_merge_does_not_duplicate_media_already_tagged_with_both(self):
        # media_a already has "scifi" (the source) — give it the target too.
        tag_media(self.conn, self.media_a, "Sci-Fi")
        merge_tags(self.conn, self.source_id, self.target_id)
        tags_on_a = [t["name"] for t in list_tags_for_media(self.conn, self.media_a)]
        self.assertEqual(tags_on_a, ["Sci-Fi"])

    def test_merge_repoints_aliases_and_relationships(self):
        add_alias(self.conn, "tag", self.source_id, "sf")
        add_relationship(self.conn, "media", self.media_a, "tag", self.source_id, "categorized_as")

        merge_tags(self.conn, self.source_id, self.target_id)

        backlinks = list_backlinks(self.conn, "tag", self.target_id)
        self.assertTrue(any(b["source_id"] == self.media_a for b in backlinks))

    def test_cannot_merge_a_tag_into_itself(self):
        with self.assertRaises(ValueError):
            merge_tags(self.conn, self.source_id, self.source_id)

    def test_merging_a_nonexistent_tag_fails(self):
        with self.assertRaises(ValueError):
            merge_tags(self.conn, 999999, self.target_id)


if __name__ == "__main__":
    unittest.main()
