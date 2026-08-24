"""Tests for the conservative USDT supply dashboard."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

sys.modules.setdefault("streamlit", MagicMock())

from dashboard import ui


class _Column:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


def test_render_supply_overview_uses_configured_amount_before_supply():
    columns = [_Column(), _Column(), _Column()]
    with patch.object(ui.st, "columns", return_value=columns), patch.object(ui.st, "metric") as metric, patch.object(ui.st, "info") as info:
        ui._render_supply_overview(
            {"supply_amount": "5.50", "idle_reserve_amount": "0.56"},
            {"supplied": False, "supplied_amount": "0"},
        )

    assert metric.call_args_list[0].args == ("USDT supply amount", "5.500000 USDT")
    assert metric.call_args_list[1].args == ("Idle USDT reserve", "0.560000 USDT")
    assert metric.call_args_list[2].args == ("Aave supply status", "Not active")
    info.assert_called_once()


def test_render_supply_overview_uses_recorded_active_supply():
    columns = [_Column(), _Column(), _Column()]
    with patch.object(ui.st, "columns", return_value=columns), patch.object(ui.st, "metric") as metric, patch.object(ui.st, "success") as success:
        ui._render_supply_overview(
            {"supply_amount": "5.50", "idle_reserve_amount": "0.56"},
            {"supplied": True, "supplied_amount": "5.500000"},
        )

    assert metric.call_args_list[0].args == ("USDT supply amount", "5.500000 USDT")
    assert metric.call_args_list[2].args == ("Aave supply status", "Active")
    success.assert_called_once()


def test_render_dashboard_includes_manual_teardown_and_audit_sections():
    with patch.object(ui.st, "title") as title, patch.object(ui.st, "caption"), patch.object(ui.st, "columns", return_value=[_Column(), _Column(), _Column()]), patch.object(ui.st, "metric"), patch.object(ui.st, "info"), patch.object(ui.st, "subheader") as subheader, patch.object(ui, "render_pnl_section") as pnl, patch.object(ui, "render_cost_stack_section") as costs, patch.object(ui, "render_trade_tape_section") as tape:
        ui.render_custom_dashboard(
            "deployment-1",
            {"supply_amount": "5.50", "idle_reserve_amount": "0.56"},
            Mock(),
            {"supplied": False},
        )

    title.assert_called_once_with("BSC Aave USDT Conservative Supply")
    subheader.assert_called_once_with("Manual teardown")
    pnl.assert_called_once_with("deployment-1")
    costs.assert_called_once_with("deployment-1")
    tape.assert_called_once_with("deployment-1")


def test_dashboard_does_not_present_unrelated_strategy_concepts():
    source = Path(ui.__file__).read_text().lower()
    for term in ("leverage", "debt", "liquidation", "bridge", "swap", "usdc"):
        assert term not in source
