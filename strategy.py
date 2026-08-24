"""Conservative USDT supply strategy for Aave V3 on BSC."""

import logging
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from typing import Any

from almanak.framework.data import MarketSnapshotError
from almanak.framework.intents import AnyIntent, Intent, IntentType
from almanak.framework.market import MarketSnapshot
from almanak.framework.strategies import DecideResult, IntentStrategy, almanak_strategy

logger = logging.getLogger(__name__)

_DATA_UNAVAILABLE_ERRORS = (MarketSnapshotError, ValueError, KeyError)
_USDT_QUANTUM = Decimal("0.000001")


@almanak_strategy(
    name="bsc_usdt_aave_conservative_yield",
    description="Supply USDT to Aave V3 on BSC and hold until manual withdrawal.",
    version="1.0.0",
    author="Almanak",
    tags=["aave_v3", "bsc", "lending", "usdt", "conservative"],
    supported_chains=["bsc"],
    supported_protocols=["aave_v3"],
    intent_types=[IntentType.SUPPLY, IntentType.WITHDRAW, IntentType.HOLD],
    default_chain="bsc",
    quote_asset={
        "type": "token",
        "chain_id": 56,
        "address": "0x55d398326f99059ff775485246999027b3197955",
    },
)
class BscUsdtAaveConservativeYieldStrategy(IntentStrategy):
    """Supply USDT once, preserve a USDT wallet reserve, and exit only on teardown."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.protocol = str(self.get_config("protocol", "aave_v3"))
        self.supply_token = str(self.get_config("supply_token", "USDT"))
        self.supply_token_address = str(self.get_config("supply_token_address"))
        self.supply_amount = Decimal(str(self.get_config("supply_amount", "5.50")))
        self.idle_reserve_amount = Decimal(str(self.get_config("idle_reserve_amount", "0.56")))
        self.min_supply_amount = Decimal(str(self.get_config("min_supply_amount", "0.01")))
        self.force_action = str(self.get_config("force_action", "") or "")
        self._supplied = False
        self._supplied_amount = Decimal("0")

    def supports_teardown(self) -> bool:
        return True

    def decide(self, market: MarketSnapshot) -> DecideResult:
        if self.force_action:
            return self._forced_intent(market)
        if self._supplied:
            return Intent.hold(reason="USDT supply is active; holding until manual teardown")
        return self._supply_or_hold(market)

    def _forced_intent(self, market: MarketSnapshot) -> DecideResult:
        if self.force_action == "supply":
            return self._supply_or_hold(market)
        if self.force_action == "withdraw":
            return self._withdraw_intent()
        return Intent.hold(reason=f"Unknown force_action: {self.force_action}")

    def _supply_or_hold(self, market: MarketSnapshot) -> DecideResult:
        try:
            balance = market.balance(self.supply_token_address).balance
        except _DATA_UNAVAILABLE_ERRORS as error:
            logger.warning("USDT balance unavailable: %s", error)
            return Intent.hold(reason="USDT balance unavailable; refusing to supply")

        amount = self._depositable_amount(Decimal(str(balance)))
        if amount < self.min_supply_amount:
            return Intent.hold(reason="Insufficient USDT after idle reserve")
        return Intent.supply(
            protocol=self.protocol,
            token=self.supply_token_address,
            amount=amount,
            use_as_collateral=False,
            chain=self.chain,
        )

    def _depositable_amount(self, balance: Decimal) -> Decimal:
        available = max(Decimal("0"), balance - self.idle_reserve_amount)
        return min(self.supply_amount, available).quantize(_USDT_QUANTUM, rounding=ROUND_DOWN)

    def _withdraw_intent(self) -> AnyIntent:
        return Intent.withdraw(
            protocol=self.protocol,
            token=self.supply_token_address,
            amount=Decimal("0"),
            withdraw_all=True,
            chain=self.chain,
        )

    def on_intent_executed(self, intent: Any, success: bool, result: Any) -> None:
        if not success:
            return
        intent_type = getattr(intent, "intent_type", None)
        intent_value = getattr(intent_type, "value", intent_type)
        if intent_value == "SUPPLY":
            self._supplied = True
            self._supplied_amount = Decimal(str(intent.amount))
        elif intent_value == "WITHDRAW":
            self._supplied = False
            self._supplied_amount = Decimal("0")

    def get_persistent_state(self) -> dict[str, Any]:
        return {
            "supplied": self._supplied,
            "supplied_amount": str(self._supplied_amount),
        }

    def load_persistent_state(self, state: dict[str, Any] | None) -> None:
        if state:
            self._supplied = bool(state.get("supplied", False))
            self._supplied_amount = Decimal(str(state.get("supplied_amount", "0")))

    def _live_supply_value(self, market: MarketSnapshot) -> Decimal | None:
        try:
            health = market.position_health(self.protocol, self.chain)
        except _DATA_UNAVAILABLE_ERRORS as error:
            logger.warning("Aave position discovery unavailable: %s", error)
            return None
        value = getattr(health, "collateral_value_usd", None)
        if value is None:
            return None
        value_decimal = Decimal(str(value))
        return value_decimal if value_decimal > Decimal("0") else Decimal("0")

    def get_open_positions(self):
        from almanak.framework.teardown import PositionInfo, PositionType, TeardownPositionSummary

        value_usd = self._live_supply_value(self.create_market_snapshot())
        positions = []
        if value_usd is not None and value_usd > Decimal("0"):
            positions.append(
                PositionInfo(
                    position_type=PositionType.SUPPLY,
                    position_id=f"aave-v3-supply-{self.supply_token.lower()}-{self.chain}",
                    chain=self.chain,
                    protocol=self.protocol,
                    value_usd=value_usd,
                    details={
                        "asset": self.supply_token,
                        "address": self.supply_token_address,
                    },
                )
            )
        return TeardownPositionSummary(
            deployment_id=self.STRATEGY_NAME,
            timestamp=datetime.now(UTC),
            positions=positions,
        )

    def generate_teardown_intents(self, mode=None, market: MarketSnapshot | None = None) -> list[AnyIntent]:
        snapshot = market if market is not None else self.create_market_snapshot()
        value_usd = self._live_supply_value(snapshot)
        if value_usd is None or value_usd <= Decimal("0"):
            return []
        return [self._withdraw_intent()]

    def get_teardown_profile(self):
        from almanak.framework.teardown import TeardownAssetPolicy, TeardownProfile

        return TeardownProfile(
            natural_exit_assets=[self.supply_token],
            original_entry_assets=[self.supply_token],
            recommended_target=self.supply_token,
            estimated_steps=1,
            chains_involved=[self.chain],
            has_lending_positions=True,
            preferred_asset_policy=TeardownAssetPolicy.KEEP_OUTPUTS,
        )

    def get_status(self) -> dict[str, Any]:
        return {
            "strategy": self.STRATEGY_NAME,
            "chain": self.chain,
            "supply_token": self.supply_token,
            "supplied": self._supplied,
            "supplied_amount": str(self._supplied_amount),
        }
