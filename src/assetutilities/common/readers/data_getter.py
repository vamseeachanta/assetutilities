# ABOUTME: File download utilities for retrieving data from URLs.
# ABOUTME: Extracted from common/data.py GetData class.
from __future__ import annotations

import os
import tempfile
import time
from typing import Any
from urllib.parse import unquote, urlparse

from loguru import logger


class GetData:
    def download_file_from_url(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Download ``url`` into the directory ``download_to``.

        An existing file of the same name is replaced only after the download is
        complete, so a failed download leaves it as it was.

        Args:
            cfg: ``url`` is the address, ``download_to`` the target directory.

        Returns:
            ``filename`` of the saved file and ``result`` True.

        Raises:
            ValueError: The address does not end in a file name.
            requests.RequestException: The download failed.
        """
        import requests

        url = cfg["url"]
        name = os.path.basename(unquote(urlparse(url).path))
        if not name:
            raise ValueError("The address does not end in a file name")
        os.makedirs(cfg["download_to"], exist_ok=True)
        filename = os.path.join(cfg["download_to"], name)
        partial = None

        start_time = time.perf_counter()
        logger.info(f"Downloading file: {filename}")
        try:
            # (connect, read) timeout, so a server that hangs cannot stall the run.
            with requests.get(url, stream=True, timeout=(5, 30)) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise requests.HTTPError(
                        f"Expected a complete download, got HTTP {response.status_code}",
                        response=response,
                    )
                with tempfile.NamedTemporaryFile(
                    dir=cfg["download_to"], suffix=".part", delete=False
                ) as file:
                    partial = file.name
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        file.write(chunk)
            os.replace(partial, filename)
            partial = None
        finally:
            if partial is not None:
                os.remove(partial)

        duration = round(time.perf_counter() - start_time, 3)
        logger.info(f"Downloading file: {filename} .... COMPLETE in {duration} s")
        return {"filename": filename, "result": True}
