"""Offline form submissions and CSV replacement for both scraping clients."""

from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import parse_qs

import numpy as np
import pytest
from scrapy.http import HtmlResponse

from assetutilities.common.webscraping import scrapper_bs4
from assetutilities.common.webscraping.form_export import parse_export, request_data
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


@pytest.mark.parametrize(
    "body",
    [
        b"well,depth\n101\n",
        b"well,depth\n101,42\n102\n",
        b"well,depth\n101,42,extra\n",
        b"well,depth\n,\n",
        b"well,depth\n101,\n",
        b"depth\n NaN \n",
        b"depth\ninf\n",
        b" \xef\xbb\xbf<html>\nerror\n",
        b'well,depth\n"  ",NaN\n,\n',
        b'well,depth\n101,"42"junk\n',
    ],
)
def test_bad_records_cannot_replace_saved_measurements(tmp_path, body):
    path = tmp_path / "101.csv"
    original = b"well,depth\n101,45\n"
    path.write_bytes(original)
    frame = parse_export(body, {"label": "101", "output_dir": tmp_path})
    assert path.read_bytes() == original
    assert frame is None


def test_quoted_records_and_an_empty_column_survive_export(tmp_path):
    body = b'\xef\xbb\xbfwell,notes,depth,optional\r\n101,"a,b\r\nc",42,\r\n'
    frame = parse_export(body, {"label": "101", "output_dir": tmp_path})
    assert frame["depth"].tolist() == [42]
    assert frame["optional"].isna().all()
    assert (tmp_path / "101.csv").read_bytes() == body


@pytest.mark.parametrize(
    "box",
    [
        None,
        {},
        {"label": "well"},
        {"label": "", "value": 102},
        {"label": "typo", "value": 102},
        {"value": 102},
        *(
            {"label": "well", "value": value}
            for value in (
                None,
                "",
                "  ",
                "nan",
                "10x",
                True,
                np.bool_(True),
                np.nan,
                np.ma.masked,
                np.timedelta64(1, "ns"),
                np.datetime64("2026-01-01"),
                1 + 2j,
                [102],
            )
        ),
    ],
)
def test_incomplete_well_never_reaches_submission(config, monkeypatch, box):
    posts = fake_session(monkeypatch, b"depth\n42\n")
    item = {**config["input_settings"], "label": "102", "input_box": box}
    with pytest.raises(ValueError, match="input_box"):
        scrapper_bs4.BS4Scraper().get_data(config, item)
    assert posts == []
    assert config["form_data"]["first_request"]["well"] == "101"


def test_missing_box_cannot_reuse_well_on_export_step(config):
    with pytest.raises(ValueError, match="input_box"):
        request_data(config, {"label": "102"}, "second_request")


def test_value_only_well_preserves_leading_zeroes_and_accepts_numpy_integers():
    field = "ASPxFormLayout1$ASPxTextBoxAPI"
    cfg = {"form_data": {"first_request": {field: "101"}}}
    for value in ("00102", np.int32(102)):
        data = request_data(cfg, {"input_box": {"value": value}}, "first_request")
        assert data == {field: str(value)}
    assert cfg["form_data"]["first_request"][field] == "101"


@pytest.mark.parametrize("body", [None, np.nan, b"well,depth\n101,\x00\n"])
def test_invalid_response_is_refused_without_creating_a_file(body, tmp_path):
    assert parse_export(body, {"label": "101", "output_dir": tmp_path}) is None
    assert not (tmp_path / "101.csv").exists()
