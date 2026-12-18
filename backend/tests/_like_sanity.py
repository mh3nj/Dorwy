"""Verification of the normalized-prefix path matching in roots.py.

Run directly:  python tests/_like_sanity.py
(Scratch check, not part of the unittest suite — see
tests/test_library_roots.py for the real tests.)
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dorwy.library.roots import _is_under, _norm  # noqa: E402

BS = chr(92)
SEP = os.sep


def under(path: str, root: str) -> bool:
    root_norm = _norm(root)
    return _is_under(path, root_norm, root_norm.rstrip("\\/") + SEP)


def main() -> None:
    # Own subtree matches, sibling prefix-folder does not (Windows-style paths).
    win_root = "D:" + BS + "Music" + BS + "my_movies"
    assert under("D:" + BS + "Music" + BS + "my_movies" + BS + "a.mp3", win_root)
    assert under(win_root, win_root), "the root itself counts as under"
    assert not under("D:" + BS + "Music" + BS + "my_movies_extra" + BS + "b.mp3", win_root)
    assert not under("D:" + BS + "Music" + BS + "other" + BS + "c.mp3", win_root)

    # Underscore/wildcard characters in names are matched literally.
    weird_root = "D:" + BS + "Music" + BS + "50% off_album (2024)"
    assert under("D:" + BS + "Music" + BS + "50% off_album (2024)" + BS + "x.mp3", weird_root)
    assert not under("D:" + BS + "Music" + BS + "50% off_album (2024) extra" + BS + "y.mp3", weird_root)

    # Case-insensitive on the same platform that stores paths that way.
    if os.name == "nt":
        assert under("d:" + BS + "MUSIC" + BS + "MY_MOVIES" + BS + "a.mp3", win_root)

    # POSIX paths under a POSIX root.
    assert under("/home/user/my_movies/a.mp3", "/home/user/my_movies")
    assert not under("/home/user/my_movies_extra/b.mp3", "/home/user/my_movies")

    print("OK: prefix matching behaves like the filesystem does")


if __name__ == "__main__":
    main()
