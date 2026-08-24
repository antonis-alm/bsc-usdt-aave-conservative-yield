import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from almanak.framework.market.models import TokenBalance
from almanak.framework.market.testing import seeded
from strategy import BscUsdtAaveConservativeYieldStrategy

USDT_ADDRESS = "0x55d398326f99059ff775485246999027b3197955"
WALLET = "0x" + "1" * 40


def _config(**overrides):
    config = json.loads((Path(__file__).parent.parent / "config.json").read_text())
    config.update(overrides)
    return config


def _strategy(**overrides):
    config = _config(**overrides)
    return BscUsdtAaveConservativeYieldStrategy(
        config=config,
        chain="bsc",
        wallet_address=WALLET,
    )


def _market(balance: Decimal | None):
    balances = {}
    if balance is not None:
        balances[USDT_ADDRESS] = TokenBalance(
            symbol="USDT",
            balance=balance,
            balance_usd=balance,
            address=USDT_ADDRESS,
        )
    return seeded(chain="bsc", wallet_address=WALLET, balances=balances)


def test_approved_capital_split_supplies_550_and_preserves_056():
    strategy = _strategy()

    intent = strategy.decide(_market(Decimal("6.06")))

    assert intent.intent_type.value == "SUPPLY"
    assert intent.amount == Decimal("5.500000")
    assert Decimal("6.06") - intent.amount == Decimal("0.560000")
    assert intent.token == USDT_ADDRESS
    assert intent.use_as_collateral is False


def test_insufficient_post_reserve_capital_holds():
    strategy = _strategy()

    intent = strategy.decide(_market(Decimal("0.565")))

    assert intent.intent_type.value == "HOLD"
    assert "Insufficient USDT" in intent.reason


def test_successful_supply_is_idempotent_until_teardown():
    strategy = _strategy()
    market = _market(Decimal("6.06"))
    supply = strategy.decide(market)

    strategy.on_intent_executed(supply, success=True, result=SimpleNamespace())
    held = strategy.decide(market)

    assert held.intent_type.value == "HOLD"
    assert strategy.get_persistent_state() == {
        "supplied": True,
        "supplied_amount": "5.500000",
    }


def test_failed_supply_remains_eligible_for_retry():
    strategy = _strategy()
    market = _market(Decimal("6.06"))
    supply = strategy.decide(market)

    strategy.on_intent_executed(supply, success=False, result=SimpleNamespace())
    retry = strategy.decide(market)

    assert strategy.get_persistent_state()["supplied"] is False
    assert retry.intent_type.value == "SUPPLY"
    assert retry.amount == Decimal("5.500000")


def test_forced_withdraw_is_full_usdt_withdrawal_without_conversion():
    strategy = _strategy(force_action="withdraw")

    intent = strategy.decide(_market(Decimal("0")))

    assert intent.intent_type.value == "WITHDRAW"
    assert intent.protocol == "aave_v3"
    assert intent.token == USDT_ADDRESS
    assert intent.withdraw_all is True
    assert intent.chain == "bsc"


def test_unavailable_usdt_balance_holds():
    strategy = _strategy()

    intent = strategy.decide(_market(None))

    assert intent.intent_type.value == "HOLD"
    assert "balance unavailable" in intent.reason


@pytest.mark.parametrize("force_action", ["supply", "withdraw"])
def test_force_actions_are_limited_to_approved_intent_shapes(force_action):
    strategy = _strategy(force_action=force_action)

    intent = strategy.decide(_market(Decimal("6.06")))

    assert intent.intent_type.value in {"SUPPLY", "WITHDRAW"}


def test_unknown_force_action_holds():
    strategy = _strategy(force_action="borrow")

    intent = strategy.decide(_market(Decimal("6.06")))

    assert intent.intent_type.value == "HOLD"
