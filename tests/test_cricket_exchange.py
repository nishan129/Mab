import pytest

from app.services.cricket_exchange import calculate, predict_match, prices
from app.models.cricket import CricketMatch


@pytest.mark.parametrize(
    ("kind", "stake", "odds", "liability", "profit"),
    [
        ("BACK", 1000, 1.5, 1000, 500),
        ("BACK", 1000, 3.0, 1000, 2000),
        ("LAY", 1000, 1.5, 500, 1000),
        ("LAY", 1000, 3.0, 2000, 1000),
    ],
)
def test_back_lay_potential_pnl(kind, stake, odds, liability, profit):
    result = calculate(kind, stake, odds)
    assert result["liability"] == liability
    assert result["potentialProfit"] == profit
    assert result["maximumLoss"] == liability


def test_prices_keep_back_at_or_below_lay():
    quote = prices(0.62)
    assert 1 < quote["back"] <= quote["lay"]


def test_prediction_shrinks_with_no_history():
    target = CricketMatch(id="fixture", home_code="A", away_code="B", match_type="T20")
    result = predict_match([], target)
    assert result["probabilities"] == {"A": 0.5, "B": 0.5}
    assert result["expectedWinner"] is None
