"""Exercise the Gmail cleanup command against synthetic API responses."""

import io
import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from assetutilities.cli import email_cleanup

NOW = 1_800_000_000_123
DAY = 86_400_000
ROOT = "/gmail/v1/users/me/"


def response(data, status=200):
    body = io.BytesIO(json.dumps(data).encode())
    body.status = status
    return body


def page(*ids, **extra):
    return response({"messages": [{"id": mid} for mid in ids], **extra})


def message(age_ms, *labels):
    return response({"internalDate": str(NOW - age_ms), "labelIds": labels})


@pytest.fixture
def gmail(monkeypatch):
    monkeypatch.setenv("GMAIL_ACCESS_TOKEN", "synthetic-token")
    monkeypatch.setattr(email_cleanup, "time_ns", lambda: NOW * 1_000_000)
    connection = Mock()
    monkeypatch.setattr(email_cleanup, "HTTPSConnection", Mock(return_value=connection))
    return connection


def calls(gmail):
    return [
        (method, urlsplit(url).path.removeprefix(ROOT))
        for (method, url), _ in gmail.request.call_args_list
    ]


def test_default_is_read_only_and_strictly_older_than_365_days(gmail, capsys):
    gmail.getresponse.side_effect = [
        response({"labels": []}),
        page("old", "boundary", "recent"),
        message(365 * DAY + 1),
        message(365 * DAY),
        message(365 * DAY - 1),
    ]

    assert email_cleanup.main([]) == 0
    assert calls(gmail) == [
        ("GET", "labels"),
        ("GET", "messages"),
        ("GET", "messages/old"),
        ("GET", "messages/boundary"),
        ("GET", "messages/recent"),
    ]
    query = parse_qs(urlsplit(gmail.request.call_args_list[1].args[1]).query)
    assert "before:1768464001" in query["q"][0]
    assert "-is:starred" in query["q"][0] and "-is:important" in query["q"][0]
    metadata = parse_qs(urlsplit(gmail.request.call_args_list[2].args[1]).query)
    assert metadata == {"fields": ["labelIds,internalDate"]}
    assert "Would trash 1" in capsys.readouterr().out


def test_apply_lists_all_pages_then_rechecks_each_message(gmail, capsys):
    # Even if the search returns stale matches, current labels take precedence.
    gmail.getresponse.side_effect = [
        response({"labels": [{"id": "Label_1", "name": "RetainForever"}]}),
        page("old", "star", "important", nextPageToken="page+2"),
        page("old", "kept", "draft", "trash", "young"),
        message(31 * DAY, "INBOX"),
        response({"id": "old"}),
        message(400 * DAY, "STARRED"),
        message(400 * DAY, "IMPORTANT"),
        message(400 * DAY, "Label_1"),
        message(400 * DAY, "DRAFT"),
        message(400 * DAY, "TRASH"),
        message(29 * DAY),
    ]

    assert email_cleanup.main(["--days", "30", "--apply"]) == 0
    assert calls(gmail)[:5] == [
        ("GET", "labels"),
        ("GET", "messages"),
        ("GET", "messages"),
        ("GET", "messages/old"),
        ("POST", "messages/old/trash"),
    ]
    assert [path for method, path in calls(gmail) if method != "GET"] == [
        "messages/old/trash"
    ]
    query = parse_qs(urlsplit(gmail.request.call_args_list[2].args[1]).query)
    assert query["pageToken"] == ["page+2"]
    assert "Trashed 1" in capsys.readouterr().out


def test_shorter_spam_retention_only_applies_to_unprotected_spam(gmail):
    gmail.getresponse.side_effect = [
        response({"labels": []}),
        page("spam", "star", "important", "new", "ordinary"),
        message(8 * DAY, "SPAM"),
        response({"id": "spam"}),
        message(8 * DAY, "SPAM", "STARRED"),
        message(8 * DAY, "IMPORTANT", "SPAM"),
        message(7 * DAY, "SPAM"),
        message(8 * DAY, "INBOX"),
    ]

    assert email_cleanup.main(["--spam-days", "7", "--apply"]) == 0
    query = parse_qs(urlsplit(gmail.request.call_args_list[1].args[1]).query)
    assert query["includeSpamTrash"] == ["true"]
    assert "in:spam" in query["q"][0]
    assert [path for method, path in calls(gmail) if method != "GET"] == [
        "messages/spam/trash"
    ]


@pytest.mark.parametrize("args", [["--days", "0"], ["--spam-days", "-1"], ["--app"]])
def test_invalid_arguments_never_start_cleanup(gmail, args):
    with pytest.raises(SystemExit) as error:
        email_cleanup.main(args)
    assert error.value.code == 2
    gmail.request.assert_not_called()


def test_missing_token_never_starts_cleanup(gmail, monkeypatch):
    monkeypatch.delenv("GMAIL_ACCESS_TOKEN", raising=False)
    with pytest.raises(SystemExit) as error:
        email_cleanup.main(["--apply"])
    assert error.value.code == 2
    gmail.request.assert_not_called()


def test_empty_search_needs_no_further_requests(gmail, capsys):
    gmail.getresponse.side_effect = [response({"labels": []}), response({})]

    assert email_cleanup.main(["--apply"]) == 0
    assert calls(gmail) == [("GET", "labels"), ("GET", "messages")]
    assert "Trashed 0" in capsys.readouterr().out


@pytest.mark.parametrize(
    "metadata",
    [
        {"labelIds": "STARRED", "internalDate": "1"},
        {"labelIds": [], "internalDate": "invalid"},
        {"labelIds": []},
    ],
)
def test_invalid_metadata_never_trashes_a_message(gmail, metadata):
    gmail.getresponse.side_effect = [
        response({"labels": []}),
        page("old"),
        response(metadata),
    ]

    assert email_cleanup.main(["--apply"]) == 1
    assert all(method == "GET" for method, _ in calls(gmail))


def test_api_failure_stops_before_trash_without_disclosing_data(gmail, capsys):
    gmail.getresponse.side_effect = [
        response({"labels": []}),
        page("first", "second"),
        response({"error": "sensitive detail"}, status=403),
    ]

    assert email_cleanup.main(["--apply"]) == 1
    assert all(method == "GET" for method, _ in calls(gmail))
    out, err = capsys.readouterr()
    assert "403" in err
    assert "sensitive detail" not in out + err
    assert "synthetic-token" not in out + err


@pytest.mark.parametrize(
    "options",
    [
        {"days": 1, "apply": "false"},
        {"days": True, "apply": True},
        {"days": 1, "spam_days": float("nan"), "apply": True},
        {"days": 1.5, "apply": True},
        {"days": 1, "spam_days": True, "apply": True},
    ],
)
def test_invalid_cleanup_options_make_no_requests(gmail, options):
    gmail.getresponse.side_effect = [
        response({"labels": []}),
        page("old", "spam"),
        message(2 * DAY),
        response({"id": "old"}),
        message(2 * DAY, "SPAM"),
        response({"id": "spam"}),
    ]
    with pytest.raises(ValueError):
        email_cleanup.cleanup(email_cleanup.Gmail(gmail, "test"), **options)
    gmail.request.assert_not_called()
