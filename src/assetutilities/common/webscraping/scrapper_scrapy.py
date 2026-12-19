# Third party imports
import pandas as pd  # noqa
import scrapy
from scrapy import FormRequest

from scrapy.utils.response import (  # noqa useful while program is running
    open_in_browser,
)
import os  # noqa
from collections.abc import Mapping
from io import BytesIO  # noqa
# Standard logging: kept only to stop Scrapy's own records, which it writes
# through the standard module, from reaching the root handlers. This module's
# messages go through loguru like the rest of the library.
import logging

from loguru import logger

logging.getLogger("scrapy").propagate = False


class SpiderScrapy(scrapy.Spider):
    name = "API_well_data"
    start_urls = ["https://www.data.bsee.gov/Well/APD/Default.aspx"]

    def __init__(self, input_item=None, cfg=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.input_item = input_item
        self.cfg = cfg

    def router(self, cfg):
        """Check the configuration. Starting a crawl is not implemented."""
        if not isinstance(cfg.get("input_settings"), Mapping):
            raise ValueError("web_scraping needs an input_settings mapping")
        items = cfg.get("input")
        if not isinstance(items, list) or not all(isinstance(i, Mapping) for i in items):
            raise ValueError("web_scraping needs an input list of mappings")

        # scrapy.Spider has its own ``logger`` attribute; use loguru's here.
        logger.warning(
            "The scrapy workflow only checks its configuration; no crawl was started"
        )

    def parse(self, response):
        first_request_data = self.cfg["form_data"]["first_request"]

        yield FormRequest.from_response(
            response, formdata=first_request_data, callback=self.step2
        )

    def step2(self, response):
        if response.status == 200:
            logger.info("Submitted the form data")
        else:
            logger.error("Failed to submit the form data. Status: {}", response.status)

        second_request_data = self.cfg["form_data"]["second_request"]

        yield FormRequest.from_response(
            response, formdata=second_request_data, callback=self.parse_csv_data
        )

    def parse_csv_data(self, response):
        label = self.input_item["label"]
        output_path = self.input_item["output_dir"]
        file_path = os.path.join(output_path, f"{label}.csv")

        if response.status == 200:
            with open(file_path, "wb") as f:
                f.write(response.body)
                self.scraped_data = pd.read_csv(BytesIO(response.body))
                logger.info("Scraped data for {}:\n{}", label, self.scraped_data)
        else:
            logger.error("Failed to export the CSV file. Status: {}", response.status)

