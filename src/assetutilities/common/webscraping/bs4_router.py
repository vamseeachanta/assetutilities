REMOVED_SOURCES = {
    # The listing scraper downloaded a page and returned nothing (#254).
    "loopnet": "the bs4 source 'loopnet' was removed in #254: it downloaded a page and "
    "returned no data. Call BS4Scraper directly for another site.",
}


class BS4Router:
    def __init__(self):
        pass

    def router(self, cfg):
        source = cfg.get("scrape_data", {}).get("source")
        if source in REMOVED_SOURCES:
            raise ValueError(REMOVED_SOURCES[source])
        return cfg
