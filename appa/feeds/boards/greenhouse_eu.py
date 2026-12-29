"""EU-hosted Greenhouse boards (job-boards.eu.greenhouse.io/{slug}).

They are served by the same public API as US boards, so appa/feeds/boards/greenhouse.py reads both and its
board_of knows the EU hosts. This module stays only so older imports (`greenhouse_eu.fetch`,
`greenhouse_eu.board_of`, `greenhouse_eu.check_slug`) keep working; it registers nothing new.
"""

from __future__ import annotations

from appa.feeds.boards.greenhouse import API, BOARD, board_of, check_slug, fetch

__all__ = ["API", "BOARD", "board_of", "check_slug", "fetch"]
