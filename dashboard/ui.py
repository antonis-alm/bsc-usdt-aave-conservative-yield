"""Dashboard for the conservative BSC Aave V3 USDT supply strategy."""

from decimal import Decimal, InvalidOperation
from typing import Any

import streamlit as st

from almanak.framework.dashboard import (
    render_cost_stack_section,
    render_pnl_section,
    render_trade_tape_section,
)


def _decimal(value: Any, default: str = "0") -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _format_usdt(value: Decimal) -> str:
    return f"{value:,.6f} USDT"


def _render_supply_overview(
    strategy_config: dict[str, Any], session_state: dict[str, Any]
) -> None:
    configured_amount = _decimal(strategy_config.get("supply_amount", "0"))
    idle_reserve = _decimal(strategy_config.get("idle_reserve_amount", "0"))
    supplied_amount = _decimal(session_state.get("supplied_amount", "0"))
    supplied = bool(session_state.get("supplied", False))
    status = "Active" if supplied else "Not active"

    supplied_column, reserve_column, status_column = st.columns(3)
    with supplied_column:
        st.metric("USDT supply amount", _format_usdt(supplied_amount if supplied else configured_amount))
    with reserve_column:
        st.metric("Idle USDT reserve", _format_usdt(idle_reserve))
    with status_column:
        st.metric("Aave supply status", status)

    if supplied:
        st.success("USDT supply is active on Aave V3 on BSC.")
    else:
        st.info("No active USDT supply is recorded. The strategy may supply when its balance exceeds the reserve.")


def _render_teardown_semantics() -> None:
    st.subheader("Manual teardown")
    st.info(
        "This strategy holds an active USDT supply until manually torn down. "
        "Manual teardown withdraws the full Aave USDT supply back to the strategy wallet."
    )


def render_custom_dashboard(
    deployment_id: str,
    strategy_config: dict[str, Any],
    api_client: Any,
    session_state: dict[str, Any],
) -> None:
    """Render supply state and accounting for the strategy."""
    st.title("BSC Aave USDT Conservative Supply")
    st.caption(f"Deployment: {deployment_id} · Aave V3 · BSC")
    _render_supply_overview(strategy_config, session_state)
    _render_teardown_semantics()
    render_pnl_section(deployment_id)
    render_cost_stack_section(deployment_id)
    render_trade_tape_section(deployment_id)
