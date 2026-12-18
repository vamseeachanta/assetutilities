# ABOUTME: Runs the web_scraping configurations through the engine without a network.
# ABOUTME: Covers the packaged defaults, the live test's input file and rejected shapes.

import logging
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from assetutilities.common.webscraping.scrapper_scrapy import SpiderScrapy
from assetutilities.engine import engine

HERE = Path(__file__).parent


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("Offline tests must not open a connection")

    monkeypatch.setattr(socket, "create_connection", refuse)


def run(folder, cfg):
    path = folder / "scrape.yml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return engine(str(path))


def test_packaged_defaults_pass_the_scrapy_check(tmp_path):
    cfg = run(tmp_path, {"basename": "web_scraping"})
    assert cfg["web_scrape_engine"] == "scrapy"
    assert cfg["input_settings"]["save_csv"] is True
    assert "settings_master" not in cfg


def test_live_input_file_overrides_the_defaults(tmp_path):
    live = yaml.safe_load((HERE / "web_scraping_scrapy.yml").read_text(encoding="utf-8"))
    cfg = run(tmp_path, live)
    assert cfg["input_settings"]["output_dir"] == live["input_settings"]["output_dir"]
    assert cfg["input"] == live["input"]


def test_router_says_that_no_crawl_is_started(caplog):
    with caplog.at_level(logging.WARNING):
        SpiderScrapy().router({"input_settings": {}, "input": [{"label": "a"}]})
    assert "no crawl was started" in caplog.text


@pytest.mark.parametrize(("status", "written"), [(200, True), (500, False)])
def test_export_is_written_only_for_a_good_response(tmp_path, caplog, status, written):
    spider = SpiderScrapy(input_item={"label": "a", "output_dir": str(tmp_path)})
    with caplog.at_level(logging.INFO):
        spider.parse_csv_data(SimpleNamespace(status=status, body=b"x\n1\n"))
    assert (tmp_path / "a.csv").exists() is written
    assert ("Failed to export" in caplog.text) is not written


@pytest.mark.parametrize(
    ("cfg", "message"),
    [
        ({"input": []}, "input_settings mapping"),
        ({"settings_master": {}, "input": []}, "input_settings mapping"),
        ({"input_settings": {}}, "input list"),
        ({"input_settings": {}, "input": {"label": "a"}}, "input list"),
        ({"input_settings": {}, "input": ["a"]}, "input list"),
    ],
)
def test_unusable_shapes_are_rejected(cfg, message):
    with pytest.raises(ValueError, match=message):
        SpiderScrapy().router(cfg)
