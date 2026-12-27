"""Preview Gmail retention cleanup or move eligible messages to Trash."""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from time import time_ns
from typing import Any
from urllib.parse import quote, urlencode

DAY_MS = 86_400_000


class GmailError(Exception):
    """A status error safe to display without the Gmail response body."""


class Gmail:
    """Access the authenticated user's mailbox without downloading message bodies."""

    def __init__(self, connection: HTTPSConnection, token: str) -> None:
        self.connection = connection
        self.headers = {"Authorization": f"Bearer {token}"}

    def request(
        self, path: str, *, method: str = "GET", **params: str
    ) -> dict[str, Any]:
        url = f"/gmail/v1/users/me/{path}?{urlencode(params)}"
        self.connection.request(method, url, headers=self.headers)
        response = self.connection.getresponse()
        if response.status != 200:
            raise GmailError(f"Gmail returned HTTP {response.status}")
        data = json.load(response)
        if not isinstance(data, dict):
            raise ValueError("Expected a Gmail resource")
        return data

    def candidates(self, cutoff_ms: int, include_recent_spam: bool) -> list[str]:
        # Gmail searches in whole seconds. Recheck the exact millisecond below.
        search = f"before:{cutoff_ms // 1000 + 1}"
        if include_recent_spam:
            search = f"{{{search} in:spam}}"
        params = {
            "q": f"{search} -is:starred -is:important -in:trash -in:drafts",
            "includeSpamTrash": "true",
            "fields": "messages(id),nextPageToken",
            "maxResults": "500",
        }
        # Finish paging before changing the result set. Keep each message once.
        ids: dict[str, None] = {}
        while True:
            page = self.request("messages", **params)
            for message in page.get("messages", []):
                ids[message["id"]] = None
            if not page.get("nextPageToken"):
                return list(ids)
            params["pageToken"] = page["nextPageToken"]


def cleanup(
    gmail: Gmail, *, days: int = 365, spam_days: int | None = None, apply: bool = False
) -> int:
    """Count or trash messages strictly older than their retention period."""
    if not isinstance(apply, bool):
        raise ValueError("apply must be a boolean")
    if spam_days is None:
        spam_days = days
    if any(type(period) is not int or period < 1 for period in (days, spam_days)):
        raise ValueError("Retention periods must be positive integers")
    now = time_ns() // 1_000_000
    cutoff = now - days * DAY_MS
    spam_cutoff = now - spam_days * DAY_MS
    protected = {"STARRED", "IMPORTANT", "TRASH", "DRAFT"}
    # Earlier versions of the Gmail guide recommended this custom label.
    labels = gmail.request("labels", fields="labels(id,name)")["labels"]
    protected.update(
        label["id"] for label in labels if label["name"] == "RetainForever"
    )

    count = 0
    for message_id in gmail.candidates(cutoff, spam_cutoff > cutoff):
        path = "messages/" + quote(message_id, safe="")
        message = gmail.request(path, fields="labelIds,internalDate")
        current = message.get("labelIds", [])
        if not isinstance(current, list) or not all(
            isinstance(label, str) for label in current
        ):
            raise ValueError("Invalid message labels")
        if not protected.isdisjoint(current):
            continue
        threshold = spam_cutoff if "SPAM" in current else cutoff
        timestamp = message["internalDate"]
        if not isinstance(timestamp, str) or not timestamp.isdecimal():
            raise ValueError("Invalid message timestamp")
        if int(timestamp) >= threshold:
            continue
        if apply:
            gmail.request(f"{path}/trash", method="POST", fields="id")
        count += 1
    return count


def positive_days(value: str) -> int:
    days = int(value)
    if days < 1:
        raise argparse.ArgumentTypeError("days must be a positive integer")
    return days


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--days",
        type=positive_days,
        default=365,
        help="days to keep mail (default 365)",
    )
    parser.add_argument(
        "--spam-days", type=positive_days, help="override --days for Gmail Spam"
    )
    parser.add_argument(
        "--apply", action="store_true", help="move matches to Trash (default preview)"
    )
    args = parser.parse_args(argv)
    token = os.environ.get("GMAIL_ACCESS_TOKEN")
    if not token:
        parser.error("set GMAIL_ACCESS_TOKEN to a Gmail OAuth access token")

    try:
        with closing(HTTPSConnection("gmail.googleapis.com", timeout=30)) as connection:
            count = cleanup(Gmail(connection, token), **vars(args))
    except GmailError as error:
        sys.stderr.write(f"Cleanup stopped. {error}\n")
        return 1
    except (HTTPException, OSError, ValueError, KeyError, TypeError):
        sys.stderr.write("Cleanup stopped. Could not read a valid Gmail response.\n")
        return 1
    action = "Trashed" if args.apply else "Would trash"
    noun = "message" if count == 1 else "messages"
    sys.stdout.write(f"{action} {count} {noun}.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
