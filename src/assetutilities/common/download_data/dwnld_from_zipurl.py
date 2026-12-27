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

        z = zipfile.ZipFile(io.BytesIO(r.content))

        output_dir = cfg["input_data"]["out_directory"]
        outputs = {}
        for file in z.namelist():
            if file.endswith("/"):
                continue
            stem = os.path.splitext(os.path.basename(file))[0]
            csv_filename = f"{base_name}_{stem}.csv"
            key = os.path.normcase(csv_filename)
            if key in outputs:
                raise ValueError(f"Duplicate ZIP output: {csv_filename}")
            outputs[key] = (file, csv_filename)

        for file, csv_filename in outputs.values():
            with z.open(file) as file:
                try:
                    df = pd.read_csv(
                        file,
                        sep=",",
                        encoding="ISO-8859-1",
                        low_memory=False,
                    )
                except Exception as e:
                    logger.warning(f"Could not read {file.name} as CSV: {e}")
                    continue

                df.to_csv(os.path.join(output_dir, csv_filename), index=False)
