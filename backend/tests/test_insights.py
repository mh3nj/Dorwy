import unittest

from dorwy.collections.service import add_media_to_collection, create_collection
from dorwy.insights.service import (
    export_insights_report,
    get_activity_timeline,
    get_collection_insights,
    get_learning_insights,
    get_library_insights,
    get_media_profile,
    get_movie_insights,
    get_music_insights,
    get_personal_importance_score,
    get_rating_trend,
    get_tag_insights,
    set_personal_importance_enabled,
)
from dorwy.library.service import set_completed, set_favorite, set_pinned
from dorwy.notes.service import add_note
from dorwy.ratings.service import add_rating
from dorwy.tags.service import tag_media
from dorwy.watch_history.service import record_watch_session
from tests.helpers import insert_media, temp_library


def _child(conn, parent_id, media_type, title, sort_order=0, completed=0):
    cursor = conn.execute(
        "INSERT INTO media (media_type, title, sort_title, parent_media_id, sort_order, completed) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (media_type, title, title.lower(), parent_id, sort_order, completed),
    )
    conn.commit()
    return cursor.lastrowid


class TestMediaProfile(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_profile_of_a_never_opened_item(self):
        media_id = insert_media(self.conn, title="Paprika")
        profile = get_media_profile(self.conn, media_id)
        self.assertEqual(profile["completion_status"], "not_started")
        self.assertIsNone(profile["first_opened"])
        self.assertEqual(profile["watch_count"], 0)

    def test_profile_counts_primary_data(self):
        media_id = insert_media(self.conn, title="Paprika")
        add_note(self.conn, media_id, "A note")
        add_rating(self.conn, media_id, overall=8)
        record_watch_session(self.conn, media_id, "2024-01-01T10:00:00", "2024-01-01T11:30:00", 100)

        profile = get_media_profile(self.conn, media_id)
        self.assertEqual(profile["notes_count"], 1)
        self.assertEqual(len(profile["rating_history"]), 1)
        self.assertEqual(profile["current_rating"], 8)
        self.assertEqual(profile["watch_count"], 1)
        self.assertEqual(profile["completion_status"], "in_progress")

    def test_completed_flag_wins_over_session_presence(self):
        media_id = insert_media(self.conn, title="Paprika")
        record_watch_session(self.conn, media_id, "2024-01-01T10:00:00", "2024-01-01T11:30:00", 40)
        set_completed(self.conn, media_id, True)
        profile = get_media_profile(self.conn, media_id)
        self.assertEqual(profile["completion_status"], "completed")

    def test_series_profile_rolls_up_episode_activity(self):
        series_id = insert_media(self.conn, title="Cowboy Bebop", media_type="tv_series")
        episode_id = _child(self.conn, series_id, "tv_episode", "Asteroid Blues")
        record_watch_session(self.conn, episode_id, "2024-01-01T10:00:00", "2024-01-01T10:25:00", 100)

        profile = get_media_profile(self.conn, series_id)
        self.assertEqual(profile["activity_category"], "watch")
        self.assertEqual(profile["watch_count"], 1)
        self.assertEqual(profile["first_opened"], "2024-01-01T10:00:00")

    def test_unknown_media_raises(self):
        with self.assertRaises(ValueError):
            get_media_profile(self.conn, 999999)

    def test_music_item_reports_listen_count(self):
        song_id = insert_media(self.conn, title="Tank!", media_type="music")
        record_watch_session(self.conn, song_id, "2024-01-01T10:00:00", "2024-01-01T10:03:00", 100)
        profile = get_media_profile(self.conn, song_id)
        self.assertEqual(profile["activity_category"], "listen")
        self.assertEqual(profile["listen_count"], 1)
        self.assertNotIn("watch_count", profile)

    def test_course_reports_learning_sessions(self):
        course_id = insert_media(self.conn, title="Intro to Python", media_type="course")
        record_watch_session(self.conn, course_id, "2024-01-01T10:00:00", "2024-01-01T11:00:00", 100)
        profile = get_media_profile(self.conn, course_id)
        self.assertEqual(profile["activity_category"], "learn")
        self.assertEqual(profile["learning_sessions"], 1)


class TestRatingTrend(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_no_ratings_is_an_empty_trend(self):
        media_id = insert_media(self.conn)
        self.assertEqual(get_rating_trend(self.conn, media_id), [])

    def test_one_point_per_year_using_the_latest_rating_that_year(self):
        media_id = insert_media(self.conn)
        # Two ratings in the same (current) year — the later one should win.
        add_rating(self.conn, media_id, overall=6)
        add_rating(self.conn, media_id, overall=9)
        trend = get_rating_trend(self.conn, media_id)
        self.assertEqual(len(trend), 1)
        self.assertEqual(trend[0]["rating"], 9)

    def test_ratings_with_no_overall_score_are_ignored(self):
        media_id = insert_media(self.conn)
        add_rating(self.conn, media_id, story=7)  # no `overall`
        self.assertEqual(get_rating_trend(self.conn, media_id), [])


class TestPersonalImportanceScore(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_enabled_by_default(self):
        media_id = insert_media(self.conn)
        result = get_personal_importance_score(self.conn, media_id)
        self.assertIsNotNone(result)
        self.assertEqual(result["score"], 0)

    def test_disabling_returns_none(self):
        media_id = insert_media(self.conn)
        set_personal_importance_enabled(self.conn, False)
        self.assertIsNone(get_personal_importance_score(self.conn, media_id))

    def test_re_enabling_restores_scoring(self):
        media_id = insert_media(self.conn)
        set_personal_importance_enabled(self.conn, False)
        set_personal_importance_enabled(self.conn, True)
        self.assertIsNotNone(get_personal_importance_score(self.conn, media_id))

    def test_favoriting_and_pinning_contribute_transparently(self):
        media_id = insert_media(self.conn)
        set_favorite(self.conn, media_id, True)
        set_pinned(self.conn, media_id, True)
        result = get_personal_importance_score(self.conn, media_id)

        by_factor = {row["factor"]: row for row in result["breakdown"]}
        self.assertEqual(by_factor["favorite"]["contribution"], 15)
        self.assertEqual(by_factor["pinned"]["contribution"], 10)
        self.assertEqual(result["score"], 25)

    def test_breakdown_sums_to_the_total_score(self):
        media_id = insert_media(self.conn)
        add_note(self.conn, media_id, "note one")
        record_watch_session(self.conn, media_id, "2024-01-01T10:00:00", "2024-01-01T11:00:00", 100)
        result = get_personal_importance_score(self.conn, media_id)
        self.assertEqual(result["score"], round(sum(row["contribution"] for row in result["breakdown"]), 2))


class TestActivityTimeline(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_library_wide_timeline_with_no_activity(self):
        insert_media(self.conn)  # imported, but never opened
        timeline = get_activity_timeline(self.conn)
        self.assertIsNotNone(timeline["first_imported"])
        self.assertIsNone(timeline["first_viewed"])
        self.assertEqual(timeline["longest_break_days"], 0)

    def test_most_active_year_and_month(self):
        media_id = insert_media(self.conn)
        record_watch_session(self.conn, media_id, "2024-03-01T10:00:00", "2024-03-01T11:00:00", 100)
        record_watch_session(self.conn, media_id, "2024-03-15T10:00:00", "2024-03-15T11:00:00", 100)
        record_watch_session(self.conn, media_id, "2023-01-01T10:00:00", "2023-01-01T11:00:00", 100)

        timeline = get_activity_timeline(self.conn, media_id)
        self.assertEqual(timeline["most_active_year"], 2024)
        self.assertEqual(timeline["most_active_month"], "2024-03")

    def test_longest_break_between_sessions(self):
        media_id = insert_media(self.conn)
        record_watch_session(self.conn, media_id, "2024-01-01T10:00:00", "2024-01-01T11:00:00", 100)
        record_watch_session(self.conn, media_id, "2024-02-01T10:00:00", "2024-02-01T11:00:00", 100)
        timeline = get_activity_timeline(self.conn, media_id)
        self.assertEqual(timeline["longest_break_days"], 31)

    def test_scoped_to_one_media_item_excludes_others(self):
        media_a = insert_media(self.conn, title="A")
        media_b = insert_media(self.conn, title="B")
        record_watch_session(self.conn, media_a, "2024-01-01T10:00:00", "2024-01-01T11:00:00", 100)
        record_watch_session(self.conn, media_b, "2024-06-01T10:00:00", "2024-06-01T11:00:00", 100)

        timeline = get_activity_timeline(self.conn, media_a)
        self.assertEqual(timeline["most_recent_viewing"], "2024-01-01T10:00:00")


class TestLearningInsights(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.course_id = insert_media(self.conn, title="Intro to Python", media_type="course")
        self.lesson1 = _child(self.conn, self.course_id, "course_lesson", "Lesson 1", 0, completed=1)
        self.lesson2 = _child(self.conn, self.course_id, "course_lesson", "Lesson 2", 1, completed=0)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_lessons_completed_and_remaining(self):
        insights = get_learning_insights(self.conn, self.course_id)
        self.assertEqual(insights["lessons_completed"], 1)
        self.assertEqual(insights["lessons_remaining"], 1)

    def test_hours_studied_sums_lesson_sessions(self):
        record_watch_session(self.conn, self.lesson1, "2024-01-01T10:00:00", "2024-01-01T11:30:00", 100)
        record_watch_session(self.conn, self.lesson2, "2024-01-02T10:00:00", "2024-01-02T10:30:00", 50)
        insights = get_learning_insights(self.conn, self.course_id)
        self.assertEqual(insights["hours_studied"], 2.0)
        self.assertEqual(insights["study_sessions"], 2)

    def test_most_reviewed_lessons_ranked_by_session_count(self):
        record_watch_session(self.conn, self.lesson1, "2024-01-01T10:00:00", "2024-01-01T10:30:00", 100)
        record_watch_session(self.conn, self.lesson1, "2024-01-02T10:00:00", "2024-01-02T10:30:00", 100)
        record_watch_session(self.conn, self.lesson2, "2024-01-03T10:00:00", "2024-01-03T10:30:00", 100)

        insights = get_learning_insights(self.conn, self.course_id)
        self.assertEqual(insights["most_reviewed_lessons"][0]["media_id"], self.lesson1)
        self.assertEqual(insights["most_reviewed_lessons"][0]["session_count"], 2)

    def test_study_streak_counts_consecutive_days(self):
        record_watch_session(self.conn, self.lesson1, "2024-01-01T10:00:00", "2024-01-01T10:30:00", 100)
        record_watch_session(self.conn, self.lesson1, "2024-01-02T10:00:00", "2024-01-02T10:30:00", 100)
        record_watch_session(self.conn, self.lesson1, "2024-01-03T10:00:00", "2024-01-03T10:30:00", 100)
        insights = get_learning_insights(self.conn, self.course_id)
        self.assertEqual(insights["longest_streak_days"], 3)


class TestMusicInsights(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_empty_library_has_no_music(self):
        insights = get_music_insights(self.conn)
        self.assertEqual(insights["listen_count"], 0)

    def test_library_wide_favorite_songs_and_play_counts(self):
        song_id = insert_media(self.conn, title="Tank!", media_type="music")
        set_favorite(self.conn, song_id, True)
        record_watch_session(self.conn, song_id, "2024-01-01T10:00:00", "2024-01-01T10:03:00", 100)
        record_watch_session(self.conn, song_id, "2024-01-02T10:00:00", "2024-01-02T10:03:00", 100)

        insights = get_music_insights(self.conn)
        self.assertEqual(insights["listen_count"], 2)
        self.assertEqual(len(insights["favorite_songs"]), 1)
        self.assertEqual(insights["most_played_tracks"][0]["play_count"], 2)

    def test_movies_do_not_count_as_music(self):
        insert_media(self.conn, title="Paprika", media_type="movie")
        insights = get_music_insights(self.conn)
        self.assertEqual(insights["listen_count"], 0)

    def test_scoped_to_one_album_includes_its_tracks(self):
        album_id = insert_media(self.conn, title="Cowboy Bebop OST", media_type="album")
        track_id = _child(self.conn, album_id, "music", "Tank!")
        record_watch_session(self.conn, track_id, "2024-01-01T10:00:00", "2024-01-01T10:03:00", 100)

        insights = get_music_insights(self.conn, album_id)
        self.assertEqual(insights["listen_count"], 1)


class TestMovieInsights(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_watch_count_and_completion_history(self):
        media_id = insert_media(self.conn, title="Paprika")
        record_watch_session(self.conn, media_id, "2024-01-01T10:00:00", "2024-01-01T11:30:00", 100)
        insights = get_movie_insights(self.conn, media_id)
        self.assertEqual(insights["watch_count"], 1)
        self.assertEqual(len(insights["completion_history"]), 1)  # the 100% session auto-completes it


class TestLibraryInsights(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_includes_base_stats_and_storage(self):
        insert_media(self.conn, title="Paprika")
        insights = get_library_insights(self.conn)
        self.assertEqual(insights["total_media"], 1)
        self.assertIn("storage_used_bytes", insights)
        self.assertIn("themes_count", insights)
        self.assertIn("automation_rules_count", insights)
        self.assertEqual(insights["recent_import_runs"], [])


class TestCollectionInsights(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_empty_collection(self):
        collection = create_collection(self.conn, name="Empty")
        insights = get_collection_insights(self.conn, collection["id"])
        self.assertEqual(insights["media_count"], 0)
        self.assertIsNone(insights["average_rating"])

    def test_average_rating_and_favorite_count(self):
        collection = create_collection(self.conn, name="Favorites")
        movie_a = insert_media(self.conn, title="A")
        movie_b = insert_media(self.conn, title="B")
        add_rating(self.conn, movie_a, overall=6)
        add_rating(self.conn, movie_b, overall=10)
        set_favorite(self.conn, movie_a, True)
        add_media_to_collection(self.conn, movie_a, collection["id"])
        add_media_to_collection(self.conn, movie_b, collection["id"])

        insights = get_collection_insights(self.conn, collection["id"])
        self.assertEqual(insights["media_count"], 2)
        self.assertEqual(insights["average_rating"], 8)
        self.assertEqual(insights["favorite_count"], 1)

    def test_watch_time_rolls_up_from_series_episodes(self):
        collection = create_collection(self.conn, name="Anime")
        series_id = insert_media(self.conn, title="Cowboy Bebop", media_type="tv_series")
        episode_id = _child(self.conn, series_id, "tv_episode", "Asteroid Blues")
        record_watch_session(self.conn, episode_id, "2024-01-01T10:00:00", "2024-01-01T10:25:00", 100)
        add_media_to_collection(self.conn, series_id, collection["id"])

        insights = get_collection_insights(self.conn, collection["id"])
        self.assertAlmostEqual(insights["watch_time_hours"], 25 / 60, places=2)

    def test_completion_rate(self):
        collection = create_collection(self.conn, name="Mixed")
        done = insert_media(self.conn, title="Done")
        not_done = insert_media(self.conn, title="Not Done")
        set_completed(self.conn, done, True)
        add_media_to_collection(self.conn, done, collection["id"])
        add_media_to_collection(self.conn, not_done, collection["id"])

        insights = get_collection_insights(self.conn, collection["id"])
        self.assertEqual(insights["completion_rate"], 0.5)

    def test_unknown_collection_raises(self):
        with self.assertRaises(ValueError):
            get_collection_insights(self.conn, 999999)


class TestTagInsights(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_unused_tag_has_zero_usage(self):
        from dorwy.tags.service import get_or_create_tag

        tag_id = get_or_create_tag(self.conn, "Unused")
        insights = get_tag_insights(self.conn, tag_id)
        self.assertEqual(insights["usage_count"], 0)
        self.assertEqual(insights["related_tags"], [])

    def test_related_tags_from_co_occurrence(self):
        movie_id = insert_media(self.conn, title="Paprika")
        tag_a = tag_media(self.conn, movie_id, "Anime")
        tag_media(self.conn, movie_id, "Surreal")

        insights = get_tag_insights(self.conn, tag_a["id"])
        self.assertEqual(insights["usage_count"], 1)
        self.assertEqual(insights["related_tags"][0]["name"], "Surreal")

    def test_average_rating_across_tagged_media(self):
        movie_a = insert_media(self.conn, title="A")
        movie_b = insert_media(self.conn, title="B")
        add_rating(self.conn, movie_a, overall=6)
        add_rating(self.conn, movie_b, overall=10)
        tag = tag_media(self.conn, movie_a, "Rewatch")
        tag_media(self.conn, movie_b, "Rewatch")

        insights = get_tag_insights(self.conn, tag["id"])
        self.assertEqual(insights["average_rating"], 8)

    def test_unknown_tag_raises(self):
        with self.assertRaises(ValueError):
            get_tag_insights(self.conn, 999999)


class TestExportInsightsReport(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self.media_id = insert_media(self.conn, title="Paprika")
        set_favorite(self.conn, self.media_id, True)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_markdown_export(self):
        report = export_insights_report(self.conn, "media_profile", self.media_id, format="markdown")
        self.assertIn("# Media Profile", report)
        self.assertIn("Paprika", report)

    def test_json_export_round_trips(self):
        import json

        report = export_insights_report(self.conn, "media_profile", self.media_id, format="json")
        parsed = json.loads(report)
        self.assertEqual(parsed["title"], "Paprika")

    def test_csv_export_flattens_lists(self):
        report = export_insights_report(self.conn, "media_profile", self.media_id, format="csv")
        self.assertIn("metric,value", report)
        self.assertIn("item(s)", report)  # rating_history, empty list, still gets a row

    def test_library_scope_needs_no_target_id(self):
        report = export_insights_report(self.conn, "library", format="markdown")
        self.assertIn("# Library Insights", report)

    def test_collection_scope_requires_target_id(self):
        with self.assertRaises(ValueError):
            export_insights_report(self.conn, "collection", format="markdown")

    def test_unknown_scope_raises(self):
        with self.assertRaises(ValueError):
            export_insights_report(self.conn, "nonsense", self.media_id)

    def test_unknown_format_raises(self):
        with self.assertRaises(ValueError):
            export_insights_report(self.conn, "media_profile", self.media_id, format="pdf")

    def test_export_to_file_writes_and_returns_path(self):
        import tempfile
        from pathlib import Path

        from dorwy.insights.service import export_insights_report_to_file

        with tempfile.TemporaryDirectory() as tmp_dir:
            target = str(Path(tmp_dir) / "reports" / "paprika.md")
            written_path = export_insights_report_to_file(
                self.conn, "media_profile", target, target_id=self.media_id, format="markdown"
            )
            self.assertEqual(written_path, target)
            self.assertIn("Paprika", Path(target).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
