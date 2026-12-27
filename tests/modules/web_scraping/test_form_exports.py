"""Offline form submissions and CSV replacement for both scraping clients."""

from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest
from scrapy.http import HtmlResponse

from assetutilities.common.webscraping import scrapper_bs4
from assetutilities.common.webscraping.scrapper_scrapy import SpiderScrapy

FORM = b"""<form method="post">
<input name="__VIEWSTATE" value="state">
<input name="__VIEWSTATEGENERATOR" value="generator">
<input name="__EVENTVALIDATION" value="validation"></form>"""


@pytest.fixture
def config(tmp_path):
    return {
        "input_settings": {"url": "https://example.org/", "output_dir": tmp_path},
        "input": [
            {"label": str(well), "input_box": {"label": "well", "value": well}}
            for well in (101, 102)
        ],
        "form_data": {
            "first_request": {"well": "101", "query": "submit"},
            "second_request": {"well": "101", "export": "csv"},
        },
    }


def fake_session(monkeypatch, body):
    submissions = []

    class Session:
        def get(self, url, timeout):
            return SimpleNamespace(content=FORM, status_code=200)

        def post(self, url, data, timeout):
            submissions.append(data.copy())
            content = body if "export" in data else FORM
            return SimpleNamespace(content=content, status_code=200)

    monkeypatch.setattr(scrapper_bs4.requests, "Session", Session)
    return submissions


@pytest.mark.parametrize("client", ["bs4", "scrapy"])
def test_each_request_uses_current_well_without_mutating_template(
    config, monkeypatch, client
):
    original = deepcopy(config["form_data"])
    if client == "bs4":
        posts = fake_session(monkeypatch, b"depth\n42\n")
        scrapper_bs4.BS4Scraper().input_data(config)
        wells = [post["well"] for post in posts]
    else:
        response = HtmlResponse(url=config["input_settings"]["url"], body=FORM)
        wells = []
        for item in config["input"]:
            spider = SpiderScrapy(input_item=item, cfg=config)
            for step in (spider.parse, spider.step2):
                request = next(step(response))
                wells.append(parse_qs(request.body.decode())["well"][0])
    assert wells == ["101", "101", "102", "102"]
    assert config["form_data"] == original


@pytest.mark.parametrize("client", ["bs4", "scrapy"])
@pytest.mark.parametrize(
    "body", [b"", b"<html>error, retry</html>\n", b"depth\n", b",\n1,2\n"]
)
def test_invalid_export_preserves_existing_csv(
    tmp_path, config, monkeypatch, client, body
):
    path = tmp_path / "101.csv"
    path.write_bytes(b"depth\n45\n")
    item = {**config["input_settings"], **config["input"][0]}
    if client == "bs4":
        fake_session(monkeypatch, body)
        scrapper_bs4.BS4Scraper().get_data(config, item)
    else:
        SpiderScrapy(input_item=item).parse_csv_data(
            SimpleNamespace(status=200, body=body)
        )
    assert path.read_bytes() == b"depth\n45\n"


def test_save_flag_respects_item_override(tmp_path, config, monkeypatch):
    path = tmp_path / "101.csv"
    path.write_bytes(b"depth\n45\n")
    config["input_settings"]["save_csv"] = False
    config["input"][1]["save_csv"] = True
    fake_session(monkeypatch, b"depth\n42\n")
    scrapper_bs4.BS4Scraper().input_data(config)
    assert path.read_bytes() == b"depth\n45\n"
    assert (tmp_path / "102.csv").read_bytes() == b"depth\n42\n"
