"""Write the JSON summary and the per-minute CSV."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from smars_sim.models import AssumedModelParams, ScenarioName, ScenarioResult
from smars_sim.sec_facts import (
    PRE_OPEN_WARNING_EMAIL_COUNT,
    PROVENANCE_ASSUMED_PARAM,
    PROVENANCE_SEC_VERIFIED,
    SEC_AFFECTED_STOCKS_NET_LONG,
    SEC_AFFECTED_STOCKS_NET_SHORT,
    SEC_AFFECTED_STOCKS_TOTAL,
    SEC_NET_LONG_POSITION_USD,
    SEC_NET_SHORT_POSITION_USD,
    SEC_REALIZED_LOSS_MIN_USD,
    SEC_RUNAWAY_PARENT_ORDERS,
    SEC_SOURCE_CITATION,
    SEC_TOTAL_EXECUTIONS_MIN,
    SEC_TOTAL_SHARES_MIN,
    get_sec_verified_facts,
)

CSV_COLUMNS = [
    "scenario",
    "minute_offset",
    "timestamp_edt",
    "phase",
    "rollback_active",
    "defective_servers",
    "total_servers",
    "defective_server_share",
    "amplification_vs_initial",
    "incoming_parent_orders",
    "new_runaway_parent_orders",
    "active_runaway_parent_orders",
    "minute_gross_executions",
    "cumulative_gross_executions",
    "minute_excess_executions",
    "cumulative_excess_executions",
    "minute_gross_shares",
    "cumulative_gross_shares",
    "minute_excess_shares",
    "cumulative_excess_shares",
    "cumulative_net_long_usd",
    "cumulative_net_short_usd",
    "minute_loss_usd",
    "cumulative_loss_usd",
]


def _safe_ratio(numerator: float, denominator: float) -> float | None:
    """Return rounded numerator/denominator, or None when denominator is zero."""
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def _serialize_scenario_result(result: ScenarioResult) -> dict[str, Any]:
    """Convert a ScenarioResult to a provenance-tagged dictionary."""
    return {
        "scenario": result.scenario.value,
        "description": result.description,
        "rollback_executed": result.rollback_executed,
        "rollback_timestamp_edt": result.rollback_timestamp_edt,
        "pre_open_warning_emails": {
            "count": len(result.pre_open_warning_emails),
            "first_timestamp_edt": (
                result.pre_open_warning_emails[0].timestamp_edt
                if result.pre_open_warning_emails
                else None
            ),
            "last_timestamp_edt": (
                result.pre_open_warning_emails[-1].timestamp_edt
                if result.pre_open_warning_emails
                else None
            ),
            "recipient_group": (
                result.pre_open_warning_emails[0].recipient_group
                if result.pre_open_warning_emails
                else None
            ),
            "reviewed_on_receipt": (
                any(e.reviewed_on_receipt for e in result.pre_open_warning_emails)
                if result.pre_open_warning_emails
                else False
            ),
            "alerts_paged": sum(1 for e in result.pre_open_warning_emails if e.alert_paged),
        },
        "server_routing_math": {
            "defective_server_share_initial": result.defective_server_share_initial,
            "defective_server_share_post_rollback": result.defective_server_share_post_rollback,
            "defective_share_amplification_factor": result.defective_share_amplification_factor,
            "servers_final": [
                {
                    "server_id": s.server_id,
                    "code_version": s.code_version.value,
                    "updated_in_july_2012_rollout": s.updated_in_july_2012_rollout,
                    "has_cumulative_qty_check": s.has_cumulative_qty_check,
                    "routed_parent_orders": s.routed_parent_orders,
                    "runaway_orders_triggered": s.runaway_orders_triggered,
                }
                for s in result.servers_final
            ],
        },
        "simulated_metrics": {
            "provenance": PROVENANCE_ASSUMED_PARAM,
            "note": (
                "Model outputs, driven by assumed_model_param market-impact, "
                "arrival-schedule, and execution-rate constants. gross_* covers all 352 "
                "incoming parent orders; runaway_parent_gross_* covers only the runaway "
                "parent orders processed by defective Power Peg (the population in SEC "
                "para 17); excess_* counts only executions and shares past each parent target."
            ),
            "total_incoming_parent_orders": result.total_incoming_parent_orders,
            "clean_parent_orders": result.clean_parent_orders,
            "halted_by_2003_guard_orders": result.halted_by_2003_guard_orders,
            "runaway_parent_orders": result.runaway_parent_orders,
            "power_peg_invocations": result.power_peg_invocations,
            "affected_stocks_total": result.affected_stocks_total,
            "affected_stocks_net_long": result.affected_stocks_net_long,
            "affected_stocks_net_short": result.affected_stocks_net_short,
            "gross_executions": result.gross_executions,
            "runaway_parent_gross_executions": result.runaway_parent_gross_executions,
            "excess_executions": result.excess_executions,
            "gross_shares": result.gross_shares,
            "runaway_parent_gross_shares": result.runaway_parent_gross_shares,
            "excess_shares": result.excess_shares,
            "net_long_position_usd": result.net_long_position_usd,
            "net_short_position_usd": result.net_short_position_usd,
            "estimated_loss_usd": result.estimated_loss_usd,
        },
    }


def _build_sec_vs_simulated_comparison(result: ScenarioResult) -> dict[str, dict[str, Any]]:
    """Build side-by-side SEC-reported vs simulated comparison rows."""
    return {
        "pre_open_warning_emails": {
            "sec_reported": PRE_OPEN_WARNING_EMAIL_COUNT,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "19",
            "simulated": len(result.pre_open_warning_emails),
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "runaway_parent_orders": {
            "sec_reported": SEC_RUNAWAY_PARENT_ORDERS,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.runaway_parent_orders,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
            "calibration_note": (
                "Calibrated input target via total_incoming_rlp_parent_orders=352 and "
                "rollback_minute_offset=20; not derived from first principles."
            ),
        },
        "affected_stocks_total": {
            "sec_reported": SEC_AFFECTED_STOCKS_TOTAL,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.affected_stocks_total,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
            "calibration_note": "Calibrated synthetic 154-stock universe (80 long / 74 short).",
        },
        "affected_stocks_net_long": {
            "sec_reported": SEC_AFFECTED_STOCKS_NET_LONG,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.affected_stocks_net_long,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "affected_stocks_net_short": {
            "sec_reported": SEC_AFFECTED_STOCKS_NET_SHORT,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.affected_stocks_net_short,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "total_executions": {
            "sec_reported_min": SEC_TOTAL_EXECUTIONS_MIN,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "population_note": (
                "SEC para 17 reports executions from the 212 parent orders processed by "
                "defective Power Peg (matched by runaway_parent_gross_executions)."
            ),
            "runaway_parent_gross_executions": result.runaway_parent_gross_executions,
            "simulated_gross": result.gross_executions,
            "simulated_excess": result.excess_executions,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "total_shares": {
            "sec_reported_min": SEC_TOTAL_SHARES_MIN,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "population_note": (
                "SEC para 17 reports shares from the 212 parent orders processed by "
                "defective Power Peg (matched by runaway_parent_gross_shares)."
            ),
            "runaway_parent_gross_shares": result.runaway_parent_gross_shares,
            "simulated_gross": result.gross_shares,
            "simulated_excess": result.excess_shares,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "net_long_position_usd": {
            "sec_reported_approx": SEC_NET_LONG_POSITION_USD,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.net_long_position_usd,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "net_short_position_usd": {
            "sec_reported_approx": SEC_NET_SHORT_POSITION_USD,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.net_short_position_usd,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
        "realized_loss_usd": {
            "sec_reported_min": SEC_REALIZED_LOSS_MIN_USD,
            "sec_provenance": PROVENANCE_SEC_VERIFIED,
            "sec_paragraphs": "1, 17",
            "simulated": result.estimated_loss_usd,
            "simulated_provenance": PROVENANCE_ASSUMED_PARAM,
        },
    }


def build_summary_payload(
    results: dict[ScenarioName, ScenarioResult],
    params: AssumedModelParams,
    primary_scenario: ScenarioName,
) -> dict[str, Any]:
    """Build the JSON summary for a set of scenario results."""
    payload: dict[str, Any] = {
        "schema_version": "1.1.0",
        "primary_source": SEC_SOURCE_CITATION,
        "disclaimer": (
            "Educational simulation based on SEC Release No. 34-70694. Figures from "
            "the SEC order are tagged 'sec_34_70694_verified' with paragraph citations. "
            "The arrival schedule, calibration, rollback timing, and market-impact "
            "parameters are tagged 'assumed_model_param' and are not Knight Capital "
            "fill records."
        ),
        "primary_scenario": primary_scenario.value,
        "sec_34_70694_verified_facts": get_sec_verified_facts(),
        "assumed_model_parameters": params.to_annotated_dict(),
        "scenarios": {
            name.value: _serialize_scenario_result(res) for name, res in results.items()
        },
        "sec_vs_simulated_comparison": _build_sec_vs_simulated_comparison(
            results[primary_scenario]
        ),
    }

    if ScenarioName.BASELINE in results and ScenarioName.ROLLBACK in results:
        base = results[ScenarioName.BASELINE]
        rb = results[ScenarioName.ROLLBACK]
        payload["rollback_amplification_experiment"] = {
            "susceptible_server_share_baseline": base.defective_server_share_initial,
            "susceptible_server_share_after_rollback": rb.defective_server_share_post_rollback,
            "susceptible_server_share_jump_multiplier": rb.defective_share_amplification_factor,
            "model_assumption_note": (
                "Exact 8.0x jump applies to the susceptible-server share (1/8 -> 8/8) "
                "under uniform round-robin routing and simultaneous rollback of Servers 1..7."
            ),
            "runaway_parent_orders_baseline": base.runaway_parent_orders,
            "runaway_parent_orders_rollback": rb.runaway_parent_orders,
            "runaway_parent_orders_ratio": _safe_ratio(
                rb.runaway_parent_orders, base.runaway_parent_orders
            ),
            "excess_executions_baseline": base.excess_executions,
            "excess_executions_rollback": rb.excess_executions,
            "excess_executions_ratio": _safe_ratio(
                rb.excess_executions, base.excess_executions
            ),
            "excess_shares_baseline": base.excess_shares,
            "excess_shares_rollback": rb.excess_shares,
            "excess_shares_ratio": _safe_ratio(
                rb.excess_shares, base.excess_shares
            ),
            "estimated_loss_usd_baseline": base.estimated_loss_usd,
            "estimated_loss_usd_rollback": rb.estimated_loss_usd,
            "estimated_loss_ratio": _safe_ratio(
                rb.estimated_loss_usd, base.estimated_loss_usd
            ),
        }

    return payload


def write_outputs(
    results: dict[ScenarioName, ScenarioResult],
    params: AssumedModelParams,
    primary_scenario: ScenarioName,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Write out/simulation_summary.json and out/minute_by_minute.csv."""
    out_dir.mkdir(parents=True, exist_ok=True)

    summary_path = out_dir / "simulation_summary.json"
    csv_path = out_dir / "minute_by_minute.csv"

    payload = build_summary_payload(results, params, primary_scenario)
    summary_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for res in results.values():
            for row in res.minute_series:
                writer.writerow(row.to_dict())

    return summary_path, csv_path


def format_console_report(
    results: dict[ScenarioName, ScenarioResult],
    primary_scenario: ScenarioName,
) -> str:
    """Format the plain-text summary printed to the terminal."""
    lines: list[str] = [
        "Knight Capital SMARS & Rollback Simulator (SEC Release No. 34-70694)",
        "-" * 99,
    ]
    header = (
        f"{'Scenario':<20} {'Emails':>6} {'Susceptible':>13} {'Runaway':>8} "
        f"{'Excess Exec':>12} {'Gross Sh(M)':>11} {'Excess Sh(M)':>12} {'Est Loss($M)':>12}"
    )
    lines.append(header)
    lines.append("-" * 99)

    for res in results.values():
        defective_str = (
            f"{res.defective_server_share_initial * 100:.1f}%->"
            f"{res.defective_server_share_post_rollback * 100:.1f}%"
        )
        lines.append(
            f"{res.scenario.value:<20} "
            f"{len(res.pre_open_warning_emails):>6d} "
            f"{defective_str:>13} "
            f"{res.runaway_parent_orders:>8d} "
            f"{res.excess_executions:>12,d} "
            f"{res.gross_shares / 1_000_000:>11.3f} "
            f"{res.excess_shares / 1_000_000:>12.3f} "
            f"{res.estimated_loss_usd / 1_000_000:>12.2f}"
        )

    lines.append("-" * 99)
    primary = results[primary_scenario]
    lines.append(
        f"Primary scenario ({primary.scenario.value}) vs SEC Release 34-70694 (para 1, 17, 19):"
    )
    lines.append(
        f"  Pre-open emails:       {len(primary.pre_open_warning_emails)} simulated "
        f"vs {PRE_OPEN_WARNING_EMAIL_COUNT} SEC-verified (para 19)"
    )
    lines.append(
        f"  Runaway parent orders: {primary.runaway_parent_orders} calibrated/simulated "
        f"vs {SEC_RUNAWAY_PARENT_ORDERS} SEC-verified (para 1, 17)"
    )
    lines.append(
        f"  Affected stocks:       {primary.affected_stocks_total} "
        f"({primary.affected_stocks_net_long}L/{primary.affected_stocks_net_short}S) calibrated/sim "
        f"vs {SEC_AFFECTED_STOCKS_TOTAL} "
        f"({SEC_AFFECTED_STOCKS_NET_LONG}L/{SEC_AFFECTED_STOCKS_NET_SHORT}S) SEC-verified"
    )
    lines.append(
        f"  Executions (212-parent gross): {primary.runaway_parent_gross_executions:,} "
        f"(all-352 gross {primary.gross_executions:,}; excess {primary.excess_executions:,}) "
        f"vs >{SEC_TOTAL_EXECUTIONS_MIN:,} SEC-verified"
    )
    lines.append(
        f"  Shares (212-parent gross):     {primary.runaway_parent_gross_shares / 1_000_000:.2f}M "
        f"(all-352 gross {primary.gross_shares / 1_000_000:.2f}M; "
        f"excess {primary.excess_shares / 1_000_000:.2f}M) "
        f"vs >{SEC_TOTAL_SHARES_MIN / 1_000_000:.0f}M SEC-verified"
    )
    lines.append(
        f"  Net positions (L / S): "
        f"${primary.net_long_position_usd / 1e9:.2f}B / "
        f"${primary.net_short_position_usd / 1e9:.2f}B simulated "
        f"vs ~$3.50B / ~$3.15B SEC-verified"
    )
    lines.append(
        f"  Realized loss:         ${primary.estimated_loss_usd / 1e6:.2f}M simulated "
        f"vs >$460.00M SEC-verified (para 1, 17)"
    )
    return "\n".join(lines)
