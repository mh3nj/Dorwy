"""Dorwy's own application version — its single home.

Kept as its own module (rather than living in `diagnostics/service.py`,
where it originally lived) so any module can read it without risking a
circular import: `diagnostics/service.py` itself imports
`portability/service.py`, and Part 17's export-format versioning needs
`portability/service.py` to know the current application version too.
One dependency-free constant, imported wherever it's needed.
"""

DORWY_VERSION = "1.0.0"
