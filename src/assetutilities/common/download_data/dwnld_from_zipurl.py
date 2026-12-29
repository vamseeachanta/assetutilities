# Standard library imports
import io
import os
import zipfile
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests
from loguru import logger

def _url_list(urls: Any) -> list[str]:
    """Return the addresses in ``input_data.urls``.

    Accepts a mapping of names to addresses, or a list whose items are addresses
    or ``{url: address}`` mappings.
    """
    items = list(urls.values()) if isinstance(urls, Mapping) else urls
    if not isinstance(items, list) or not items:
        raise ValueError("input_data.urls needs at least one address")
    addresses = [item.get("url") if isinstance(item, Mapping) else item for item in items]
    for number, address in enumerate(addresses, start=1):
        if not isinstance(address, str) or not address.strip():
            raise ValueError(f"input_data.urls entry {number} is not an address")
    return addresses


def _read_member(archive, member):
    with archive.open(member) as stream:
        try:
            return pd.read_csv(stream, sep=",", encoding="ISO-8859-1", low_memory=False)
        except Exception as exc:
            logger.warning(f"Could not read {member.filename} as CSV: {exc}")
            return None


class DownloadDataFromURL:
    def __init__(self):
        pass

    def router(self, cfg):
        settings = cfg["input_data"]
        urls = _url_list(settings.get("urls"))
        if not settings.get("out_directory"):
            settings["out_directory"] = cfg["Analysis"]["result_folder"]
        os.makedirs(settings["out_directory"], exist_ok=True)

        for url in urls:
            self.download_and_process_zip(url, cfg)

        return cfg

    def download_and_process_zip(self, url, cfg):
        base_name = os.path.basename(urlparse(url).path).replace(".zip", "")
        # (connect, read) timeout so a slow/hung remote cannot stall the
        # process indefinitely (review 2026-05-23).
        r = requests.get(url, timeout=(5, 30))
        r.raise_for_status()  # Check if the download was successful

        output_dir = cfg["input_data"]["out_directory"]
        with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
            outputs = {}
            for member in archive.infolist():
                stem, ext = os.path.splitext(os.path.basename(member.filename))
                if member.is_dir() or ext.lower() == ".pdf":
                    continue
                csv_filename = f"{base_name}_{stem}.csv"
                key = os.path.normcase(csv_filename)
                # Probe only potential collisions before writing any output.
                # Keep member references, not all the decompressed tables.
                if key in outputs:
                    previous, _ = outputs[key]
                    if _read_member(archive, member) is None:
                        continue
                    if _read_member(archive, previous) is not None:
                        raise ValueError(f"Duplicate ZIP output: {csv_filename}")
                outputs[key] = (member, csv_filename)

            for member, csv_filename in outputs.values():
                df = _read_member(archive, member)
                if df is not None:
                    df.to_csv(os.path.join(output_dir, csv_filename), index=False)
