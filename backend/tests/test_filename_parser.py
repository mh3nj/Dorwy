import unittest

from dorwy.metadata.filename_parser import parse_filename


class FilenameParserTests(unittest.TestCase):
    def test_extracts_year(self) -> None:
        guess = parse_filename("The.Matrix.1999.1080p.mkv")
        self.assertEqual(guess.year, 1999)

    def test_no_year_found(self) -> None:
        guess = parse_filename("Some Home Video.mp4")
        self.assertIsNone(guess.year)

    def test_extracts_season_and_episode(self) -> None:
        guess = parse_filename("Breaking.Bad.S03E07.mkv")
        self.assertTrue(guess.is_episode)
        self.assertEqual(guess.season, 3)
        self.assertEqual(guess.episode, 7)

    def test_movie_is_not_flagged_as_episode(self) -> None:
        guess = parse_filename("Inception.2010.mkv")
        self.assertFalse(guess.is_episode)
        self.assertIsNone(guess.season)
        self.assertIsNone(guess.episode)

    def test_lowercase_episode_marker(self) -> None:
        guess = parse_filename("show.s01e02.mkv")
        self.assertTrue(guess.is_episode)
        self.assertEqual(guess.season, 1)
        self.assertEqual(guess.episode, 2)


if __name__ == "__main__":
    unittest.main()
