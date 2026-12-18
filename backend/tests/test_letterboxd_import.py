import tempfile
import unittest
import zipfile
from pathlib import Path

from dorwy.collections.service import list_collection_media, list_collections
from dorwy.importers import letterboxd
from dorwy.ratings.service import get_rating_history
from dorwy.watch_history.service import get_watch_history
from tests.helpers import insert_media, temp_library

RATINGS_CSV = "Date,Name,Year,Letterboxd URI,Rating\n"
DIARY_CSV = "Date,Name,Year,Letterboxd URI,Rating,Rewatch,Tags,Watched Date\n"
WATCHED_CSV = "Date,Name,Year,Letterboxd URI\n"
REVIEWS_CSV = "Date,Name,Year,Letterboxd URI,Rating,Rewatch,Review,Tags,Watched Date\n"
WATCHLIST_CSV = "Date,Name,Year,Letterboxd URI\n"
LIKES_CSV = "Date,Name,Year,Letterboxd URI\n"


class LetterboxdImportTests(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path, self._tmp = temp_library()
        self._pkg_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()
        self._pkg_dir.cleanup()

    def _write_export(self, **files: str) -> Path:
        export_path = Path(self._pkg_dir.name) / "export.zip"
        with zipfile.ZipFile(export_path, "w") as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return export_path

    def _insert_media(self, title: str, year: int) -> int:
        media_id = insert_media(self.conn, title=title, media_type="movie")
        self.conn.execute("UPDATE media SET release_date = ? WHERE id = ?", (str(year), media_id))
        self.conn.commit()
        return media_id

    # -- basic matching & backdating --------------------------------------

    def test_rating_matches_existing_media_by_title_and_year(self):
        media_id = insert_media(self.conn, title="Parasite", media_type="movie")
        self.conn.execute("UPDATE media SET release_date = '2019-05-30' WHERE id = ?", (media_id,))
        self.conn.commit()
        export = self._write_export(
            **{"ratings.csv": RATINGS_CSV + "2020-01-15,Parasite,2019,https://boxd.it/x,5\n"}
        )
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["ratings_imported"], 1)
        self.assertEqual(result["media_created"], 0)
        history = get_rating_history(self.conn, media_id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["overall"], 10.0)  # 5 stars * 2 = Dorwy's 0-10 scale

    def test_rating_is_backdated_not_stamped_with_import_time(self):
        media_id = self._insert_media("Whiplash", 2014)
        export = self._write_export(
            **{"ratings.csv": RATINGS_CSV + "2018-06-01,Whiplash,2014,https://boxd.it/x,4.5\n"}
        )
        letterboxd.import_letterboxd(self.conn, export)
        row = self.conn.execute(
            "SELECT created_at FROM history WHERE media_id = ? AND action = 'rated'", (media_id,)
        ).fetchone()
        self.assertEqual(row["created_at"], "2018-06-01 00:00:00")

    def test_unmatched_film_becomes_a_file_less_media_row(self):
        export = self._write_export(
            **{"ratings.csv": RATINGS_CSV + "2020-01-15,Totally New Movie,2021,https://boxd.it/x,3\n"}
        )
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["media_created"], 1)
        media = self.conn.execute("SELECT * FROM media WHERE title = 'Totally New Movie'").fetchone()
        self.assertIsNotNone(media)
        self.assertEqual(media["release_date"], "2021")  # bare year, nothing fabricated
        files = self.conn.execute("SELECT * FROM media_files WHERE media_id = ?", (media["id"],)).fetchall()
        self.assertEqual(files, [])

    def test_same_title_different_years_does_not_cross_match(self):
        dune_1984 = insert_media(self.conn, title="Dune", media_type="movie")
        self.conn.execute("UPDATE media SET release_date = '1984-12-14' WHERE id = ?", (dune_1984,))
        self.conn.commit()
        export = self._write_export(
            **{"ratings.csv": RATINGS_CSV + "2021-11-01,Dune,2021,https://boxd.it/x,4\n"}
        )
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["media_created"], 1)  # a *new* Dune (2021), not merged into the 1984 one
        rated = self.conn.execute(
            "SELECT media_id FROM history WHERE action = 'rated'"
        ).fetchone()
        self.assertNotEqual(rated["media_id"], dune_1984)

    # -- watch history: diary.csv takes priority over watched.csv --------

    def test_diary_csv_used_when_present(self):
        media_id = self._insert_media("Arrival", 2016)
        export = self._write_export(**{
            "diary.csv": DIARY_CSV + "2020-01-14,Arrival,2016,https://boxd.it/x,4,,,2020-01-14\n",
            "watched.csv": WATCHED_CSV + "2020-01-14,Arrival,2016,https://boxd.it/x\n",
        })
        result = letterboxd.import_letterboxd(self.conn, export)
        # Only one session, not one per file — diary.csv wins, watched.csv is ignored.
        self.assertEqual(result["watch_sessions_imported"], 1)
        self.assertEqual(len(get_watch_history(self.conn, media_id)), 1)

    def test_watched_csv_used_as_fallback_when_no_diary(self):
        media_id = self._insert_media("Arrival", 2016)
        export = self._write_export(
            **{"watched.csv": WATCHED_CSV + "2020-01-14,Arrival,2016,https://boxd.it/x\n"}
        )
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["watch_sessions_imported"], 1)
        sessions = get_watch_history(self.conn, media_id)
        self.assertEqual(sessions[0]["started_at"], "2020-01-14 00:00:00")

    def test_watch_session_is_backdated(self):
        media_id = self._insert_media("Arrival", 2016)
        export = self._write_export(**{
            "diary.csv": DIARY_CSV + "2020-01-15,Arrival,2016,https://boxd.it/x,4,,,2020-01-14\n",
        })
        letterboxd.import_letterboxd(self.conn, export)
        row = self.conn.execute(
            "SELECT created_at FROM history WHERE media_id = ? AND action = 'watched'", (media_id,)
        ).fetchone()
        self.assertEqual(row["created_at"], "2020-01-14 00:00:00")

    # -- reviews, likes, watchlist -----------------------------------------

    def test_review_becomes_a_journal_entry_with_the_real_watched_date(self):
        media_id = self._insert_media("Portrait of a Lady on Fire", 2019)
        export = self._write_export(**{
            "reviews.csv": REVIEWS_CSV
            + '2019-12-01,Portrait of a Lady on Fire,2019,https://boxd.it/x,5,,"Devastating and gorgeous.",,2019-11-28\n',
        })
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["reviews_imported"], 1)
        entry = self.conn.execute(
            "SELECT content, entry_date FROM journal_entries WHERE media_id = ?", (media_id,)
        ).fetchone()
        self.assertEqual(entry["content"], "Devastating and gorgeous.")
        self.assertEqual(entry["entry_date"], "2019-11-28")

    def test_rows_with_no_review_text_are_skipped_not_imported_blank(self):
        self._insert_media("No Review Here", 2019)
        export = self._write_export(**{
            "reviews.csv": REVIEWS_CSV + "2019-12-01,No Review Here,2019,https://boxd.it/x,3,,,,2019-11-28\n",
        })
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["reviews_imported"], 0)
        self.assertEqual(result["skipped"], 1)

    def test_liked_film_becomes_a_favorite(self):
        media_id = self._insert_media("Moonlight", 2016)
        export = self._write_export(**{"likes/films.csv": LIKES_CSV + "2020-01-01,Moonlight,2016,https://boxd.it/x\n"})
        letterboxd.import_letterboxd(self.conn, export)
        media = self.conn.execute("SELECT favorite FROM media WHERE id = ?", (media_id,)).fetchone()
        self.assertEqual(media["favorite"], 1)

    def test_watchlist_creates_a_collection_and_does_not_mark_as_watched(self):
        media_id = self._insert_media("Dune Part Two", 2024)
        export = self._write_export(
            **{"watchlist.csv": WATCHLIST_CSV + "2020-01-01,Dune Part Two,2024,https://boxd.it/x\n"}
        )
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["watchlist_added"], 1)
        collections = list_collections(self.conn)
        self.assertEqual(len(collections), 1)
        self.assertEqual(collections[0]["name"], letterboxd.WATCHLIST_COLLECTION_NAME)
        members = list_collection_media(self.conn, collections[0]["id"])
        self.assertEqual([m["id"] for m in members], [media_id])
        self.assertEqual(get_watch_history(self.conn, media_id), [])  # watchlist != watched

    def test_watchlist_reuses_the_same_collection_across_films(self):
        self._insert_media("Film One", 2020)
        self._insert_media("Film Two", 2021)
        export = self._write_export(**{
            "watchlist.csv": WATCHLIST_CSV
            + "2020-01-01,Film One,2020,https://boxd.it/x\n2020-01-02,Film Two,2021,https://boxd.it/y\n",
        })
        letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(len(list_collections(self.conn)), 1)

    # -- dry run -------------------------------------------------------------

    def test_dry_run_writes_nothing(self):
        export = self._write_export(
            **{"ratings.csv": RATINGS_CSV + "2020-01-15,Brand New Film,2021,https://boxd.it/x,4\n"}
        )
        preview = letterboxd.preview_letterboxd_import(self.conn, export)
        self.assertEqual(preview["dry_run"], True)
        self.assertEqual(preview["media_created"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) c FROM media").fetchone()["c"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) c FROM ratings").fetchone()["c"], 0)

    def test_dry_run_does_not_double_count_the_same_unmatched_film_across_files(self):
        export = self._write_export(**{
            "ratings.csv": RATINGS_CSV + "2020-01-15,Brand New Film,2021,https://boxd.it/x,4\n",
            "diary.csv": DIARY_CSV + "2020-01-14,Brand New Film,2021,https://boxd.it/x,4,,,2020-01-14\n",
        })
        preview = letterboxd.preview_letterboxd_import(self.conn, export)
        self.assertEqual(preview["media_created"], 1)
        self.assertEqual(len(preview["created_media"]), 1)

    def test_real_import_of_the_same_overlap_also_creates_only_one_media_row(self):
        export = self._write_export(**{
            "ratings.csv": RATINGS_CSV + "2020-01-15,Brand New Film,2021,https://boxd.it/x,4\n",
            "diary.csv": DIARY_CSV + "2020-01-14,Brand New Film,2021,https://boxd.it/x,4,,,2020-01-14\n",
        })
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["media_created"], 1)
        count = self.conn.execute("SELECT COUNT(*) c FROM media WHERE title = 'Brand New Film'").fetchone()["c"]
        self.assertEqual(count, 1)

    # -- reading the export ---------------------------------------------------

    def test_accepts_an_already_extracted_folder_not_only_a_zip(self):
        folder = Path(self._pkg_dir.name) / "extracted"
        folder.mkdir()
        (folder / "ratings.csv").write_text(
            RATINGS_CSV + "2020-01-15,Folder Film,2021,https://boxd.it/x,4\n", encoding="utf-8"
        )
        result = letterboxd.import_letterboxd(self.conn, folder)
        self.assertEqual(result["ratings_imported"], 1)

    def test_missing_files_in_the_export_are_silently_skipped(self):
        export = self._write_export(**{"ratings.csv": RATINGS_CSV})  # no other files at all
        result = letterboxd.import_letterboxd(self.conn, export)
        self.assertEqual(result["files_found"], ["ratings.csv"])
        self.assertEqual(result["watch_sessions_imported"], 0)
        self.assertEqual(result["reviews_imported"], 0)

    def test_not_a_letterboxd_export_raises(self):
        not_an_export = Path(self._pkg_dir.name) / "not_real.zip"
        not_an_export.write_text("nope", encoding="utf-8")
        with self.assertRaises(ValueError):
            letterboxd.import_letterboxd(self.conn, not_an_export)


if __name__ == "__main__":
    unittest.main()
