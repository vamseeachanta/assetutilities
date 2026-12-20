"""The removed bs4 source ``loopnet`` is refused with a clear message (#254); offline."""

import pytest

from assetutilities.common.webscraping.bs4_router import BS4Router
from assetutilities.common.webscraping.web_scraping import WebScraping


def test_removed_loopnet_source_is_refused_by_name():
    cfg = {"web_scrape_engine": "bs4", "scrape_data": {"flag": True, "source": "loopnet"}}
    with pytest.raises(ValueError, match="'loopnet' was removed in #254"):
        WebScraping().router(cfg)


def test_other_bs4_sources_are_returned_unchanged():
    cfg = {"web_scrape_engine": "bs4", "scrape_data": {"flag": True, "source": "BSEE"}}
    assert BS4Router().router(cfg) is cfg
    assert BS4Router().router({"web_scrape_engine": "bs4"}) == {"web_scrape_engine": "bs4"}
