import unittest

from dorwy.collections.service import create_collection
from dorwy.identity.service import (
    add_alias,
    add_relationship,
    describe_entity,
    entity_exists,
    find_wiki_links,
    get_or_create_uuid,
    list_aliases,
    list_backlinks,
    list_relationships,
    remove_alias,
    remove_relationship,
    repair_broken_references,
    resolve_link,
    resolve_uuid,
    sync_references_from_text,
    validate_references,
)
from dorwy.notes.service import add_note
from dorwy.relationships.service import add_person
from tests.helpers import insert_media, temp_library


class TestPermanentIdentifiers(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Paprika")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_uuid_is_created_once_and_stable(self):
        first = get_or_create_uuid(self.conn, "media", self.media_id)
        second = get_or_create_uuid(self.conn, "media", self.media_id)
        self.assertEqual(first, second)

    def test_different_entities_get_different_uuids(self):
        other_id = insert_media(self.conn, title="Millennium Actress")
        self.assertNotEqual(
            get_or_create_uuid(self.conn, "media", self.media_id),
            get_or_create_uuid(self.conn, "media", other_id),
        )

    def test_resolve_uuid_round_trips(self):
        uuid_value = get_or_create_uuid(self.conn, "media", self.media_id)
        resolved = resolve_uuid(self.conn, uuid_value)
        self.assertEqual(resolved, {"entity_type": "media", "entity_id": self.media_id})

    def test_resolve_unknown_uuid_is_none(self):
        self.assertIsNone(resolve_uuid(self.conn, "not-a-real-uuid"))

    def test_unknown_entity_type_is_rejected(self):
        with self.assertRaises(ValueError):
            get_or_create_uuid(self.conn, "spaceship", 1)

    def test_entity_exists(self):
        self.assertTrue(entity_exists(self.conn, "media", self.media_id))
        self.assertFalse(entity_exists(self.conn, "media", 999999))

    def test_describe_entity_uses_label_column(self):
        self.assertEqual(describe_entity(self.conn, "media", self.media_id), "Paprika")

    def test_describe_entity_falls_back_to_text_excerpt_for_notes(self):
        note = add_note(self.conn, self.media_id, "A" * 100)
        label = describe_entity(self.conn, "note", note["id"])
        self.assertTrue(label.endswith("..."))
        self.assertEqual(len(label), 63)  # 60 chars + "..."


class TestAliases(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="The Lord of the Rings")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_and_list_aliases(self):
        add_alias(self.conn, "media", self.media_id, "LOTR")
        add_alias(self.conn, "media", self.media_id, "The Fellowship")
        self.assertEqual(list_aliases(self.conn, "media", self.media_id), ["LOTR", "The Fellowship"])

    def test_duplicate_alias_is_ignored_not_erroring(self):
        add_alias(self.conn, "media", self.media_id, "LOTR")
        add_alias(self.conn, "media", self.media_id, "LOTR")
        self.assertEqual(list_aliases(self.conn, "media", self.media_id), ["LOTR"])

    def test_remove_alias(self):
        add_alias(self.conn, "media", self.media_id, "LOTR")
        remove_alias(self.conn, "media", self.media_id, "LOTR")
        self.assertEqual(list_aliases(self.conn, "media", self.media_id), [])

    def test_empty_alias_is_rejected(self):
        with self.assertRaises(ValueError):
            add_alias(self.conn, "media", self.media_id, "   ")


class TestWikiLinks(unittest.TestCase):
    def test_find_wiki_links_extracts_every_link(self):
        text = "Reminds me of [[Interstellar]], scored by [[Hans Zimmer]]."
        self.assertEqual(find_wiki_links(text), ["Interstellar", "Hans Zimmer"])

    def test_find_wiki_links_dedupes(self):
        text = "[[Interstellar]] again, still [[Interstellar]]."
        self.assertEqual(find_wiki_links(text), ["Interstellar"])

    def test_no_links_returns_empty_list(self):
        self.assertEqual(find_wiki_links("Just plain text, no brackets."), [])

    def test_empty_text(self):
        self.assertEqual(find_wiki_links(""), [])


class TestResolveLink(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_uuid_is_the_top_priority_match(self):
        media_id = insert_media(self.conn, title="Paprika")
        uuid_value = get_or_create_uuid(self.conn, "media", media_id)
        result = resolve_link(self.conn, uuid_value)
        self.assertTrue(result["exact"])
        self.assertEqual(result["matches"][0], {"entity_type": "media", "entity_id": media_id, "label": "Paprika", "match_kind": "uuid", "uuid": uuid_value})

    def test_exact_title_match_on_media(self):
        media_id = insert_media(self.conn, title="Interstellar")
        result = resolve_link(self.conn, "Interstellar")
        self.assertTrue(result["exact"])
        self.assertEqual(result["matches"][0]["entity_type"], "media")
        self.assertEqual(result["matches"][0]["entity_id"], media_id)

    def test_exact_match_on_person(self):
        media_id = insert_media(self.conn, title="Interstellar")
        add_person(self.conn, media_id, "Hans Zimmer", role="composer")
        result = resolve_link(self.conn, "Hans Zimmer")
        self.assertTrue(result["exact"])
        self.assertEqual(result["matches"][0]["entity_type"], "person")

    def test_exact_match_on_collection(self):
        collection = create_collection(self.conn, "Masterpieces")
        result = resolve_link(self.conn, "Masterpieces")
        self.assertTrue(result["exact"])
        self.assertEqual(result["matches"][0]["entity_id"], collection["id"])

    def test_match_via_original_title(self):
        cursor = self.conn.execute(
            "INSERT INTO media (media_type, title, original_title, sort_title) VALUES ('movie', 'Spirited Away', 'Sen to Chihiro no Kamikakushi', 'spirited away')"
        )
        self.conn.commit()
        result = resolve_link(self.conn, "Sen to Chihiro no Kamikakushi")
        self.assertTrue(result["exact"])
        self.assertEqual(result["matches"][0]["entity_id"], cursor.lastrowid)
        self.assertEqual(result["matches"][0]["match_kind"], "original_title")

    def test_match_via_alias(self):
        media_id = insert_media(self.conn, title="The Lord of the Rings")
        add_alias(self.conn, "media", media_id, "LOTR")
        result = resolve_link(self.conn, "LOTR")
        self.assertTrue(result["exact"])
        self.assertEqual(result["matches"][0]["match_kind"], "alias")

    def test_ambiguous_when_multiple_exact_matches(self):
        media_id = insert_media(self.conn, title="Similar Title")
        create_collection(self.conn, "Similar Title")
        result = resolve_link(self.conn, "Similar Title")
        self.assertFalse(result["exact"])
        self.assertEqual(len(result["matches"]), 2)

    def test_no_match_falls_back_to_partial(self):
        insert_media(self.conn, title="The Matrix Reloaded")
        result = resolve_link(self.conn, "Matrix")
        self.assertFalse(result["exact"])
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(result["matches"][0]["match_kind"], "partial")

    def test_no_match_at_all(self):
        result = resolve_link(self.conn, "Absolutely Nothing Like This Exists")
        self.assertFalse(result["exact"])
        self.assertEqual(result["matches"], [])

    def test_empty_query(self):
        result = resolve_link(self.conn, "   ")
        self.assertEqual(result, {"query": "", "exact": False, "matches": []})


class TestSyncReferencesFromText(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.host_media = insert_media(self.conn, title="My Favorite Films")
        self.target_media = insert_media(self.conn, title="Interstellar")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_creates_a_mentions_edge_for_an_exact_match(self):
        note = add_note(self.conn, self.host_media, "Reminded me of [[Interstellar]] a lot.")
        result = sync_references_from_text(self.conn, "note", note["id"], "Reminded me of [[Interstellar]] a lot.")
        self.assertEqual(len(result["resolved"]), 1)
        self.assertEqual(result["resolved"][0]["entity_id"], self.target_media)

        backlinks = list_backlinks(self.conn, "media", self.target_media)
        self.assertEqual(len(backlinks), 1)
        self.assertEqual(backlinks[0]["source_type"], "note")
        self.assertEqual(backlinks[0]["source_id"], note["id"])

    def test_unresolved_link_is_reported_not_linked(self):
        result = sync_references_from_text(self.conn, "note", 1, "[[Nonexistent Movie]]")
        self.assertEqual(result["unresolved"], ["Nonexistent Movie"])
        self.assertEqual(result["resolved"], [])

    def test_ambiguous_link_is_reported_not_auto_linked(self):
        insert_media(self.conn, title="Twin Title")
        create_collection(self.conn, "Twin Title")
        result = sync_references_from_text(self.conn, "note", 1, "[[Twin Title]]")
        self.assertEqual(len(result["ambiguous"]), 1)
        self.assertEqual(result["resolved"], [])

    def test_resyncing_removes_stale_edges(self):
        sync_references_from_text(self.conn, "note", 1, "[[Interstellar]]")
        self.assertEqual(len(list_backlinks(self.conn, "media", self.target_media)), 1)

        # The note gets edited and the link is removed.
        sync_references_from_text(self.conn, "note", 1, "No links here anymore.")
        self.assertEqual(list_backlinks(self.conn, "media", self.target_media), [])

    def test_resyncing_does_not_touch_custom_relationships(self):
        add_relationship(self.conn, "note", 1, "media", self.target_media, "personal_favorite")
        sync_references_from_text(self.conn, "note", 1, "[[Interstellar]]")
        sync_references_from_text(self.conn, "note", 1, "no links now")

        relationships = list_relationships(self.conn, "note", 1)
        self.assertEqual(len(relationships), 1)
        self.assertEqual(relationships[0]["relationship_type"], "personal_favorite")


class TestCustomRelationshipsAndBacklinks(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.inception = insert_media(self.conn, title="Inception")
        self.paprika = insert_media(self.conn, title="Paprika")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_add_and_list_outgoing_relationship(self):
        add_relationship(self.conn, "media", self.inception, "media", self.paprika, "Similar To")
        relationships = list_relationships(self.conn, "media", self.inception)
        self.assertEqual(len(relationships), 1)
        self.assertEqual(relationships[0]["relationship_type"], "similar_to")
        self.assertEqual(relationships[0]["target_label"], "Paprika")

    def test_backlinks_are_the_reverse_direction(self):
        add_relationship(self.conn, "media", self.inception, "media", self.paprika, "Similar To")
        backlinks = list_backlinks(self.conn, "media", self.paprika)
        self.assertEqual(len(backlinks), 1)
        self.assertEqual(backlinks[0]["source_label"], "Inception")

    def test_mentions_is_a_reserved_relationship_type(self):
        with self.assertRaises(ValueError):
            add_relationship(self.conn, "media", self.inception, "media", self.paprika, "mentions")

    def test_remove_relationship(self):
        add_relationship(self.conn, "media", self.inception, "media", self.paprika, "similar_to")
        remove_relationship(self.conn, "media", self.inception, "media", self.paprika, "similar_to")
        self.assertEqual(list_relationships(self.conn, "media", self.inception), [])


class TestReferenceValidation(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.inception = insert_media(self.conn, title="Inception")
        self.paprika = insert_media(self.conn, title="Paprika")
        add_relationship(self.conn, "media", self.inception, "media", self.paprika, "similar_to")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_no_broken_references_initially(self):
        report = validate_references(self.conn)
        self.assertEqual(report["checked"], 1)
        self.assertEqual(report["broken"], [])

    def test_deleting_the_target_makes_the_edge_broken(self):
        self.conn.execute("DELETE FROM media WHERE id = ?", (self.paprika,))
        self.conn.commit()

        report = validate_references(self.conn)
        self.assertEqual(len(report["broken"]), 1)
        self.assertFalse(report["broken"][0]["target_exists"])

    def test_repair_removes_broken_edges(self):
        self.conn.execute("DELETE FROM media WHERE id = ?", (self.paprika,))
        self.conn.commit()

        result = repair_broken_references(self.conn)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(validate_references(self.conn)["broken"], [])

    def test_repair_is_a_no_op_when_nothing_is_broken(self):
        result = repair_broken_references(self.conn)
        self.assertEqual(result["removed"], 0)


if __name__ == "__main__":
    unittest.main()
