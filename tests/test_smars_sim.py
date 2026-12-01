"""Tests for the SMARS simulator."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from smars_sim.engine import _compute_excess_fill_deltas, run_all_scenarios, run_scenario
from smars_sim.models import (
    AssumedModelParams,
    OrderSide,
    ParentOrder,
    ScenarioName,
    ServerCodeVersion,
    ServerNode,
)
from smars_sim.reporting import CSV_COLUMNS, build_summary_payload, write_outputs
from smars_sim.sec_facts import (
    INCIDENT_DURATION_MINUTES,
    PRE_OPEN_WARNING_EMAIL_COUNT,
    PROVENANCE_ASSUMED_PARAM,
    PROVENANCE_SEC_VERIFIED,
    RLP_FLAG_BIT,
    SEC_AFFECTED_STOCKS_NET_LONG,
    SEC_AFFECTED_STOCKS_NET_SHORT,
    SEC_AFFECTED_STOCKS_TOTAL,
    SEC_RUNAWAY_PARENT_ORDERS,
    SMARS_SERVER_COUNT,
)


def test_determinism_identical_seeds() -> None:
    """Running the same scenario twice with the same seed yields byte-identical JSON."""
    params = AssumedModelParams(seed=20120801, rollback_minute_offset=20)
    res_a = run_all_scenarios(params)
    res_b = run_all_scenarios(params)

    payload_a = build_summary_payload(res_a, params, ScenarioName.ROLLBACK)
    payload_b = build_summary_payload(res_b, params, ScenarioName.ROLLBACK)
    assert json.dumps(payload_a, sort_keys=True) == json.dumps(payload_b, sort_keys=True)


def test_reused_flag_bit_server_behavior() -> None:
    """Verify bit 0x01 behavior on RLP_2012, 2005 Power Peg, and 2003 guarded Power Peg."""
    s_rlp = ServerNode(1, ServerCodeVersion.RLP_2012, updated_in_july_2012_rollout=True)
    s_2005 = ServerNode(8, ServerCodeVersion.LEGACY_POWER_PEG_2005, updated_in_july_2012_rollout=False)
    s_2003 = ServerNode(
        8, ServerCodeVersion.LEGACY_POWER_PEG_2003_SAFE, updated_in_july_2012_rollout=False
    )

    assert s_rlp.handle_parent_order_flag(RLP_FLAG_BIT).value == "FILLED_CLEANLY"
    assert s_2005.handle_parent_order_flag(RLP_FLAG_BIT).value == "RUNAWAY_POWER_PEG"
    assert s_2003.handle_parent_order_flag(RLP_FLAG_BIT).value == "HALTED_BY_2003_GUARD"

    assert s_rlp.runaway_orders_triggered == 0
    assert s_2005.runaway_orders_triggered == 1
    assert s_2003.runaway_orders_triggered == 0


def test_97_pre_open_warning_emails() -> None:
    """97 'Power Peg disabled' emails fire from 08:01 to 09:30 EDT (SEC para 19)."""
    rb = run_scenario(ScenarioName.ROLLBACK)
    base = run_scenario(ScenarioName.BASELINE)

    for res in (rb, base):
        assert len(res.pre_open_warning_emails) == PRE_OPEN_WARNING_EMAIL_COUNT == 97
        assert res.pre_open_warning_emails[0].timestamp_edt == "08:01:00"
        assert res.pre_open_warning_emails[-1].timestamp_edt < "09:30:00"
        assert all(e.server_id == 8 for e in res.pre_open_warning_emails)
        assert all("Power Peg disabled" in e.subject for e in res.pre_open_warning_emails)
        assert all(
            not e.reviewed_on_receipt and not e.alert_paged
            for e in res.pre_open_warning_emails
        )


def test_rollback_exact_8x_susceptible_server_amplification() -> None:
    """Uninstalling RLP from Servers 1..7 amplifies susceptible share from 1/8 to 8/8 (8.0x)."""
    params = AssumedModelParams(seed=20120801, rollback_minute_offset=20)
    base = run_scenario(ScenarioName.BASELINE, params)
    rb = run_scenario(ScenarioName.ROLLBACK, params)

    # 1/8 -> 8/8 is an exact 8x jump in susceptible-server share
    assert base.defective_server_share_initial == pytest.approx(1 / 8)
    assert base.defective_server_share_post_rollback == pytest.approx(1 / 8)
    assert base.defective_share_amplification_factor == pytest.approx(1.0)

    assert rb.defective_server_share_initial == pytest.approx(1 / 8)
    assert rb.defective_server_share_post_rollback == pytest.approx(8 / 8)
    assert rb.defective_share_amplification_factor == pytest.approx(8.0)
    assert rb.rollback_executed is True
    assert rb.rollback_timestamp_edt == "09:50"

    # Minute-by-minute transition check at minute 19 vs minute 20
    m19 = rb.minute_series[19]
    m20 = rb.minute_series[20]
    assert m19.defective_servers == 1
    assert m19.defective_server_share == pytest.approx(0.125)
    assert m19.amplification_vs_initial == pytest.approx(1.0)
    assert m20.defective_servers == SMARS_SERVER_COUNT == 8
    assert m20.defective_server_share == pytest.approx(1.0)
    assert m20.amplification_vs_initial == pytest.approx(8.0)

    # The default rollback run is calibrated to the SEC Release 34-70694 scale
    assert rb.runaway_parent_orders == SEC_RUNAWAY_PARENT_ORDERS == 212
    assert rb.affected_stocks_total == SEC_AFFECTED_STOCKS_TOTAL == 154
    assert rb.affected_stocks_net_long == SEC_AFFECTED_STOCKS_NET_LONG == 80
    assert rb.affected_stocks_net_short == SEC_AFFECTED_STOCKS_NET_SHORT == 74
    assert rb.excess_executions >= 3_900_000
    assert rb.excess_shares >= 385_000_000
    assert rb.gross_shares > rb.excess_shares
    assert rb.estimated_loss_usd >= 400_000_000.0

    # Post-rollback (minutes 20..44) new runaway activations are an exact 8.0x jump (192 vs 24)
    post_rb_base = sum(m.new_runaway_parent_orders for m in base.minute_series[20:])
    post_rb_rollback = sum(m.new_runaway_parent_orders for m in rb.minute_series[20:])
    assert post_rb_base == 24
    assert post_rb_rollback == 192
    assert post_rb_rollback == 8 * post_rb_base

    # Rollback should make every cumulative number worse than baseline
    assert rb.runaway_parent_orders > base.runaway_parent_orders * 4.5
    assert rb.excess_executions > base.excess_executions * 3.0
    assert rb.excess_shares > base.excess_shares * 3.0
    assert rb.estimated_loss_usd > base.estimated_loss_usd * 3.0


def test_gross_vs_excess_shares_separation() -> None:
    """A parent filled to exact target records gross_shares > 0 and excess_shares == 0."""
    # Direct model property check
    clean_order = ParentOrder(
        order_id=1,
        arrival_minute=0,
        symbol="STK_L01",
        side=OrderSide.BUY,
        target_shares=500,
        executed_shares=500,
    )
    assert clean_order.executed_shares == 500
    assert clean_order.excess_shares == 0

    overfilled_order = ParentOrder(
        order_id=2,
        arrival_minute=0,
        symbol="STK_L01",
        side=OrderSide.BUY,
        target_shares=500,
        executed_shares=1200,
    )
    assert overfilled_order.executed_shares == 1200
    assert overfilled_order.excess_shares == 700

    # Full-engine check on a single clean parent order
    single_params = AssumedModelParams(total_incoming_rlp_parent_orders=1)
    safe = run_scenario(ScenarioName.SAFE_DEPLOY, single_params)
    assert safe.gross_shares > 0
    assert safe.gross_executions > 0
    assert safe.excess_shares == 0
    assert safe.excess_executions == 0
    assert safe.estimated_loss_usd == 0.0


def test_variable_lot_underfilled_parent_zero_excess_executions() -> None:
    """Underfilled parent with small lots (mean_lot=85, rate=1.0) has 0 excess executions."""
    # Direct step-by-step trace reproducing 11 fills totaling 939 of 1,000 target shares
    target = 1000
    filled = 0
    lots = [85, 86, 85, 84, 86, 85, 86, 85, 86, 86, 85]  # sum == 939
    assert sum(lots) == 939
    for lot in lots:
        ex_execs, ex_shares = _compute_excess_fill_deltas(
            prev_executed_shares=filled,
            target_shares=target,
            execs=1,
            shares=lot,
        )
        assert ex_execs == 0
        assert ex_shares == 0
        filled += lot
    assert filled == 939 <= target

    # Next fill (85 shares -> 1,024 total) crosses target: 1 excess exec, 24 excess shares
    ex_execs, ex_shares = _compute_excess_fill_deltas(
        prev_executed_shares=filled,
        target_shares=target,
        execs=1,
        shares=85,
    )
    assert ex_execs == 1
    assert ex_shares == 24

    # Full-engine run with mean_lot=85, rate=1.0: every minute obeys excess_shares <=> excess_execs
    params = AssumedModelParams(
        seed=20120801,
        rollback_minute_offset=20,
        child_executions_per_runaway_parent_per_min=1.0,
        mean_shares_per_child_execution=85.0,
    )
    rb = run_scenario(ScenarioName.ROLLBACK, params)
    for row in rb.minute_series:
        if row.minute_excess_shares == 0:
            assert row.minute_excess_executions == 0
        else:
            assert row.minute_excess_executions >= 1
    # Early minutes (while runaway parents are still underfilled) record 0 excess execs & shares
    assert rb.minute_series[0].cumulative_excess_shares == 0
    assert rb.minute_series[0].cumulative_excess_executions == 0
    assert rb.runaway_parent_gross_executions > rb.excess_executions


def test_runaway_parent_gross_matches_sec_population() -> None:
    """212-parent gross totals (the SEC para 17 population) are reported apart from 352-parent gross."""
    params = AssumedModelParams(seed=20120801, rollback_minute_offset=20)
    results = run_all_scenarios(params)
    rb = results[ScenarioName.ROLLBACK]
    safe = results[ScenarioName.SAFE_DEPLOY]
    guarded = results[ScenarioName.RESTORED_2003_GUARD]

    assert rb.excess_executions < rb.runaway_parent_gross_executions < rb.gross_executions
    assert rb.excess_shares < rb.runaway_parent_gross_shares < rb.gross_shares
    assert safe.runaway_parent_gross_executions == 0
    assert safe.runaway_parent_gross_shares == 0
    assert guarded.runaway_parent_gross_executions == 0
    assert guarded.runaway_parent_gross_shares == 0

    payload = build_summary_payload(results, params, ScenarioName.ROLLBACK)
    comp = payload["sec_vs_simulated_comparison"]
    assert comp["total_executions"]["runaway_parent_gross_executions"] == rb.runaway_parent_gross_executions
    assert comp["total_shares"]["runaway_parent_gross_shares"] == rb.runaway_parent_gross_shares


def test_zero_execution_invariant() -> None:
    """A minute with 0 child executions adds 0 shares and $0.00 loss."""
    tiny_rate_params = AssumedModelParams(
        seed=20120801,
        rollback_minute_offset=20,
        child_executions_per_runaway_parent_per_min=1e-9,
    )
    rb = run_scenario(ScenarioName.ROLLBACK, tiny_rate_params)
    assert rb.runaway_parent_orders == 212
    assert rb.excess_executions == 0
    assert rb.excess_shares == 0
    assert rb.net_long_position_usd == 0.0
    assert rb.net_short_position_usd == 0.0
    assert rb.estimated_loss_usd == 0.0
    # Gross shares come only from the 140 clean pre-rollback parent orders
    assert rb.clean_parent_orders == 140
    assert rb.gross_shares > 0


def test_safe_deploy_all_8_servers() -> None:
    """Updating all 8/8 servers gives 0 emails, 0 runaways, 0 excess."""
    safe = run_scenario(ScenarioName.SAFE_DEPLOY)

    assert len(safe.pre_open_warning_emails) == 0
    assert safe.defective_server_share_initial == 0.0
    assert safe.defective_server_share_post_rollback == 0.0
    assert safe.runaway_parent_orders == 0
    assert safe.power_peg_invocations == 0
    assert safe.clean_parent_orders == safe.total_incoming_parent_orders
    assert safe.gross_shares > 0
    assert safe.gross_executions > 0
    assert safe.excess_executions == 0
    assert safe.excess_shares == 0
    assert safe.net_long_position_usd == 0.0
    assert safe.net_short_position_usd == 0.0
    assert safe.estimated_loss_usd == 0.0
    assert all(m.minute_excess_executions == 0 for m in safe.minute_series)
    assert all(m.minute_excess_shares == 0 for m in safe.minute_series)


def test_restored_2003_cumulative_quantity_check() -> None:
    """With the 2003 cumulative-qty check back in place, every triggered order stops at target."""
    params = AssumedModelParams(seed=20120801, rollback_minute_offset=20)
    guarded = run_scenario(ScenarioName.RESTORED_2003_GUARD, params)

    assert len(guarded.pre_open_warning_emails) == PRE_OPEN_WARNING_EMAIL_COUNT == 97
    assert guarded.rollback_executed is True
    assert guarded.power_peg_invocations == SEC_RUNAWAY_PARENT_ORDERS == 212
    assert guarded.halted_by_2003_guard_orders == SEC_RUNAWAY_PARENT_ORDERS == 212
    assert guarded.runaway_parent_orders == 0
    assert guarded.gross_shares > 0
    assert guarded.excess_executions == 0
    assert guarded.excess_shares == 0
    assert guarded.estimated_loss_usd == 0.0


def test_dynamic_description_reflects_actual_halted_count() -> None:
    """The restored_2003_guard description uses the halted count from the run."""
    late_params = AssumedModelParams(seed=20120801, rollback_minute_offset=44)
    guarded = run_scenario(ScenarioName.RESTORED_2003_GUARD, late_params)
    assert guarded.halted_by_2003_guard_orders != 212
    assert f"halting all {guarded.halted_by_2003_guard_orders} triggered orders" in guarded.description
    assert "10:14 EDT" in guarded.description


def test_zero_denominator_ratios_emit_none() -> None:
    """With <8 incoming orders, Server 8 gets 0 in baseline and ratios emit None (JSON null)."""
    small_params = AssumedModelParams(
        seed=20120801,
        rollback_minute_offset=2,
        total_incoming_rlp_parent_orders=5,
    )
    results = run_all_scenarios(small_params)
    assert results[ScenarioName.BASELINE].runaway_parent_orders == 0
    assert results[ScenarioName.ROLLBACK].runaway_parent_orders > 0

    payload = build_summary_payload(results, small_params, ScenarioName.ROLLBACK)
    exp = payload["rollback_amplification_experiment"]
    assert exp["runaway_parent_orders_baseline"] == 0
    assert exp["runaway_parent_orders_rollback"] > 0
    assert exp["runaway_parent_orders_ratio"] is None
    assert exp["excess_executions_ratio"] is None
    assert exp["excess_shares_ratio"] is None
    assert exp["estimated_loss_ratio"] is None


def test_provenance_tags_and_output_files(tmp_path: Path) -> None:
    """SEC facts and model parameters are tagged correctly, and the CSV has the expected columns."""
    params = AssumedModelParams(seed=20120801, rollback_minute_offset=20)
    results = run_all_scenarios(params)
    summary_path, csv_path = write_outputs(results, params, ScenarioName.ROLLBACK, tmp_path)

    data = json.loads(summary_path.read_text(encoding="utf-8"))
    for fact in data["sec_34_70694_verified_facts"].values():
        assert fact["provenance"] == PROVENANCE_SEC_VERIFIED
        assert fact["paragraphs"]
    for param in data["assumed_model_parameters"].values():
        assert param["provenance"] == PROVENANCE_ASSUMED_PARAM
    for scenario_block in data["scenarios"].values():
        assert scenario_block["simulated_metrics"]["provenance"] == PROVENANCE_ASSUMED_PARAM

    exp = data["rollback_amplification_experiment"]
    assert exp["susceptible_server_share_jump_multiplier"] == 8.0

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == CSV_COLUMNS
        rows = list(reader)

    assert len(rows) == len(ScenarioName) * INCIDENT_DURATION_MINUTES


def test_invalid_rollback_minute_rejected() -> None:
    """Out-of-range rollback minutes fail fast instead of silently degrading."""
    with pytest.raises(ValueError):
        AssumedModelParams(rollback_minute_offset=0)
    with pytest.raises(ValueError):
        AssumedModelParams(rollback_minute_offset=45)


def test_cli_end_to_end(tmp_path: Path) -> None:
    """The CLI runs for each single scenario and for all of them."""
    repo_root = Path(__file__).resolve().parent.parent
    script = repo_root / "run_sim.py"

    for scenario_arg in ("baseline", "rollback", "safe_deploy", "restored_2003_guard", "all"):
        out_dir = tmp_path / scenario_arg
        proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--scenario",
                scenario_arg,
                "--out-dir",
                str(out_dir),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "SEC Release No. 34-70694" in proc.stdout
        assert (out_dir / "simulation_summary.json").is_file()
        assert (out_dir / "minute_by_minute.csv").is_file()
