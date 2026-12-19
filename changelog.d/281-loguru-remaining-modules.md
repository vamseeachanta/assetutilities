### Logging: the web scraper logs through loguru

- `common.webscraping.scrapper_scrapy` sends its own messages through loguru, so one loguru sink
  receives them; the standard module is kept only to stop Scrapy's records reaching the root (#281).
- `set_logging`, `logging_setup` and `visualization_components` state in a comment why each keeps
  the standard module; a test fails if a listed library module loses its reason (#281).
