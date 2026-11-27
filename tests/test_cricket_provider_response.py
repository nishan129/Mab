import pytest

from app.core.exceptions import AppException
from app.services.cricket_service import CricketService


def test_current_matches_accepts_standard_and_wrapped_success_lists():
    standard = [{"id": "match-1"}]
    assert CricketService._current_match_list({"status": "success", "data": standard}) == standard
    assert CricketService._current_match_list({"status": "success", "data": {"matchList": standard}}) == standard
    assert CricketService._current_match_list({"status": "success", "data": None}) == []


@pytest.mark.parametrize(
    ("reason", "expected_code"),
    [
        ("Invalid API key", "ERR_CRICKET_PROVIDER_AUTH"),
        ("Daily hits limit reached", "ERR_CRICKET_PROVIDER_QUOTA"),
    ],
)
def test_current_matches_reports_actionable_provider_failures(reason, expected_code):
    with pytest.raises(AppException) as caught:
        CricketService._current_match_list({"status": "failure", "reason": reason})
    assert caught.value.message_code == expected_code


def test_current_matches_rejects_unrecognized_success_shape():
    with pytest.raises(AppException) as caught:
        CricketService._current_match_list({"status": "success", "data": {"unexpected": []}})
    assert caught.value.message_code == "ERR_CRICKET_PROVIDER_RESPONSE"
