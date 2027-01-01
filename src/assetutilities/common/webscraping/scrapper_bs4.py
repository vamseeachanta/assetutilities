import requests
from bs4 import BeautifulSoup
from loguru import logger

from assetutilities.common.webscraping.form_export import parse_export, request_data

# (connect, read) timeout in seconds for all HTTP calls. Without a timeout a
# slow or hung remote stalls the process indefinitely (review 2026-05-23).
HTTP_TIMEOUT = (5, 30)


class BS4Scraper:
    def __init__(self):
        pass

    def router(self, cfg):
        self.input_data(cfg)
        return cfg

    def input_data(self, cfg):
        input_settings = cfg["input_settings"]
        for input_item in cfg["input"]:
            input_item = {**input_settings, **input_item}
            self.get_data(cfg, input_item)

    def get_data(self, cfg, input_item):
        url = input_item["url"]

        session = requests.Session()

        response = session.get(url, timeout=HTTP_TIMEOUT)  # GET request to the form page
        soup = BeautifulSoup(response.content, "html.parser")

        viewstate = soup.find("input", {"name": "__VIEWSTATE"})["value"]
        eventvalidation = soup.find("input", {"name": "__EVENTVALIDATION"})["value"]
        viewstate_generator = soup.find("input", {"name": "__VIEWSTATEGENERATOR"})[
            "value"
        ]

        first_request_data = request_data(cfg, input_item, "first_request")
        first_request_data.update(
            {
                "__VIEWSTATE": viewstate,
                "__VIEWSTATEGENERATOR": viewstate_generator,
                "__EVENTVALIDATION": eventvalidation,
            }
        )

        # Submit the API form
        response = session.post(url, data=first_request_data, timeout=HTTP_TIMEOUT)
        soup = BeautifulSoup(response.content, "html.parser")

        if response.status_code != 200:
            logger.error("Failed to submit the form data. Status: {}", response.status_code)
            return
        logger.info("Submitted the form data")

        viewstate = soup.find("input", {"name": "__VIEWSTATE"})["value"]
        eventvalidation = soup.find("input", {"name": "__EVENTVALIDATION"})["value"]
        viewstate_generator = soup.find("input", {"name": "__VIEWSTATEGENERATOR"})[
            "value"
        ]

        second_request_data = request_data(cfg, input_item, "second_request")
        second_request_data.update(
            {
                "__VIEWSTATE": viewstate,
                "__VIEWSTATEGENERATOR": viewstate_generator,
                "__EVENTVALIDATION": eventvalidation,
            }
        )

        csv_response = session.post(url, data=second_request_data, timeout=HTTP_TIMEOUT)

        if csv_response.status_code == 200:
            df = parse_export(csv_response.content, input_item)
            if df is not None:
                logger.info("Scraped data for {}:\n{}", input_item["label"], df)
        else:
            logger.error("Failed to export the CSV file. Status: {}", csv_response.status_code)
