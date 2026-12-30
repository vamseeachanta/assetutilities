"""Offline form submissions and CSV replacement for both scraping clients."""

import os
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import numpy as np
import pytest
import yaml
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
            exporting = "export" in data or data.get("__EVENTARGUMENT") == "Click"
            content = body if exporting else FORM
            return SimpleNamespace(content=content, status_code=200)

    monkeypatch.setattr(scrapper_bs4.requests, "Session", Session)
    return submissions


def test_supplied_bs4_form_exports_the_selected_well(monkeypatch, tmp_path):
    source = Path(__file__).with_name("web_scraping_bs4.yml")
    cfg = yaml.safe_load(source.read_text(encoding="utf-8"))
    cfg["input_settings"]["output_dir"] = tmp_path
    original = deepcopy(cfg["form_data"])
    body = b"depth\n42\n"
    posts = fake_session(monkeypatch, body)
    scrapper_bs4.BS4Scraper().input_data(cfg)

    query, export = posts
    field = "ASPxFormLayout1$ASPxTextBoxAPI"
    assert query[field] == str(cfg["input"][0]["input_box"]["value"])
    assert field not in export
    assert export["__EVENTTARGET"] == "ASPxFormLayout2$btnCsvExport"
    assert export["__EVENTARGUMENT"] == "Click"
    assert (tmp_path / "well_data_1.csv").read_bytes() == body
    assert cfg["form_data"] == original

    for box in ({}, {"value": np.timedelta64(1, "ns")}, {"label": "typo", "value": 1}):
        with pytest.raises(ValueError, match="input_box"):
            request_data(cfg, {"input_box": box}, "second_request")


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
        b"API,Depth,\n101,42,\n101,43,extra\n",
        b"API,Depth,\n101,42\n",
        b"API,,Depth\n101,,42\n",
        b"API,Depth,\n101,,\n",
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


def test_trailing_commas_preserve_measurements_and_original_bytes(tmp_path):
    body = b"API,Depth,\r\n00101,42,\r\n00101,43,\r\n"
    item = {"label": "sample", "output_dir": tmp_path, "input_box": {"value": "00101"}}
    frame = parse_export(body, item)
    assert frame.columns.tolist() == ["API", "Depth"]
    assert frame["API"].tolist() == ["00101", "00101"]
    assert frame["Depth"].tolist() == [42, 43]
    assert (tmp_path / "sample.csv").read_bytes() == body


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
@pytest.mark.parametrize("existing_mode", [None, 0o640])
def test_csv_permissions_follow_umask_or_existing_file(
    tmp_path, existing_mode, monkeypatch
):
    path = tmp_path / "sample.csv"
    if existing_mode is not None:
        path.touch()
        path.chmod(existing_mode)

    # Observe the real staging directory before TemporaryDirectory removes it.
    replace = Path.replace
    staging_modes = []

    def observe_replace(pending, target):
        assert target == path
        assert pending.parent.parent == tmp_path
        staging_modes.append(pending.parent.stat().st_mode & 0o777)
        return replace(pending, target)

    monkeypatch.setattr(Path, "replace", observe_replace)
    previous = os.umask(0o002)
    try:
        parse_export(b"depth\n42\n", {"label": "sample", "output_dir": tmp_path})
    finally:
        os.umask(previous)
    assert staging_modes == [0o700]
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == b"depth\n42\n"
    assert path.stat().st_mode & 0o777 == (existing_mode or 0o664)


def test_quoted_records_and_an_empty_column_survive_export(tmp_path):
    body = b'\xef\xbb\xbfwell,notes,depth,optional\r\n101,"a,b\r\nc",42,\r\n'
    frame = parse_export(body, {"label": "101", "output_dir": tmp_path})
    assert frame["depth"].tolist() == [42]
    assert frame["optional"].isna().all()
    assert (tmp_path / "101.csv").read_bytes() == body


@pytest.mark.parametrize(
    "body",
    [
        b"API,depth\n101,\n",
        b"well_id,depth\n101,\n",
        b"API Well Number,depth\n101,\n",
        b" Well ID ,api_number,depth\n101,101,\n",
        b"well,depth\n101, N/A \n",
        b"well,depth\n101, #n/a \n101, <NA> \n",
    ],
)
def test_only_identifiers_or_missing_tokens_preserve_file(tmp_path, body):
    path = tmp_path / "101.csv"
    original = b"well,depth\n101,45\n"
    path.write_bytes(original)
    assert parse_export(body, {"label": "101", "output_dir": tmp_path}) is None
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "body",
    [
        b"well,depth\n102,42\n",
        b"API,depth\n101,42\n102,43\n",
        b"well,API Well Number,depth\n101,102,42\n",
        b"well_id,depth\n,42\n",
        b"well,depth\n00101,42\n",
        b"well,well,depth\n101,102,42\n",
    ],
)
def test_every_returned_identifier_must_match_the_request(tmp_path, body):
    item = {
        "label": "101",
        "output_dir": tmp_path,
        "input_box": {"label": "well", "value": np.int32(101)},
    }
    path = tmp_path / "101.csv"
    original = b"well,depth\n101,45\n"
    path.write_bytes(original)
    assert parse_export(body, item) is None
    assert path.read_bytes() == original


def test_configured_identifier_is_compared_as_text_before_csv_inference(tmp_path):
    item = {
        "label": "sample",
        "output_dir": tmp_path,
        "input_box": {"label": "permit", "value": "00101"},
    }
    original = b"Permit,depth,optional\n00101,42,\n"
    frame = parse_export(original, item)
    assert frame["depth"].tolist() == [42]
    assert frame["optional"].isna().all()
    assert parse_export(b"Permit,depth\n101,45\n", item) is None
    assert parse_export(b"Permit,depth\n00101,\n", item) is None
    assert (tmp_path / "sample.csv").read_bytes() == original


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
        1 + 2j,
        "1_01",
        0,
        "000",
        101.0,
    ],
)
def test_invalid_request_cannot_authorize_an_export(tmp_path, bad):
    item = {"label": "101", "output_dir": tmp_path, "input_box": {"value": bad}}
    assert parse_export(b"depth\n42\n", item) is None
    assert not (tmp_path / "101.csv").exists()


@pytest.mark.parametrize("field", ["label", "save_csv", "output_dir"])
def test_invalid_export_settings_do_not_write(tmp_path, field):
    item = {"label": "101", "output_dir": tmp_path}
    for bad in (None, True if field != "save_csv" else "false", np.nan, np.ma.masked):
        assert parse_export(b"depth\n42\n", {**item, field: bad}) is None
    assert not list(tmp_path.iterdir())


def test_request_needs_a_named_form_step(config):
    item = config["input"][0]
    for step in (None, "next", np.timedelta64(1, "ns"), np.ma.masked):
        with pytest.raises(ValueError, match="step"):
            request_data(config, item, step)
    with pytest.raises(ValueError, match="form_data"):
        request_data({"form_data": None}, item, "first_request")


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


@pytest.mark.parametrize("client", ["bs4", "scrapy"])
@pytest.mark.parametrize(
    "body",
    [
        b"API Well Number,Well Name,Water Depth (feet)\n608164024500,A007,\n",
        b"API Well Number,Well Name Suffix,depth\n608164024500,01,\n",
        b"API Well Number;Water Depth (feet)\n608164025800;42\n",
        b"well\tdepth\n608164025800\t42\n",
        b"well|depth\n608164025800|42\n",
    ],
)
def test_incomplete_or_misdelimited_export_preserves_depth(
    config, tmp_path, monkeypatch, client, body
):
    item = {
        **config["input_settings"],
        "label": "sample",
        "input_box": {"label": "well", "value": "608164024500"},
    }
    path = tmp_path / "sample.csv"
    original = b"API Well Number,Well Name,Water Depth (feet)\n608164024500,A007,3214\n"
    path.write_bytes(original)
    if client == "bs4":
        fake_session(monkeypatch, body)
        scrapper_bs4.BS4Scraper().get_data(config, item)
    else:
        spider = SpiderScrapy(input_item=item)
        spider.parse_csv_data(SimpleNamespace(status=200, body=body))
        assert spider.scraped_data is None
    assert path.read_bytes() == original


def test_scraped_decimals_match_their_scientific_notation():
    body = b"well,k_m2\n101,0.00000000000000125\n101,0.00000000000000012\n"
    item = {"label": "101", "save_csv": False}
    spider = SpiderScrapy(input_item=item)
    spider.parse_csv_data(SimpleNamespace(status=200, body=body))
    assert spider.scraped_data["k_m2"].tolist() == [1.25e-15, 1.2e-16]


@pytest.mark.parametrize("well", ["00101", np.int32(101)])
def test_scraped_identifiers_stay_text_with_measurements(well):
    body = (
        "well,API Well Number,Well Name,Well Name Suffix,depth,optional\n"
        f"{well},{well},A007,01,42,\n"
    ).encode()
    item = {"label": "sample", "save_csv": False, "input_box": {"value": well}}
    spider = SpiderScrapy(input_item=item)
    spider.parse_csv_data(SimpleNamespace(status=200, body=body))
    frame = spider.scraped_data
    assert frame.iloc[0, :5].tolist() == [str(well), str(well), "A007", "01", 42]
    assert frame["optional"].isna().all()
