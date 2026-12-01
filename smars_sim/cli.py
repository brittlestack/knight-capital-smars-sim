"""Command line entry point (installed as smars-sim)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from smars_sim.engine import run_all_scenarios, run_scenario
from smars_sim.models import AssumedModelParams, ScenarioName
from smars_sim.reporting import format_console_report, write_outputs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="smars-sim",
        description=(
            "Simulate the August 1, 2012 Knight Capital SMARS deployment failure "
            "and the rollback that made it worse (SEC Release No. 34-70694)."
        ),
    )
    parser.add_argument(
        "--scenario",
        choices=[s.value for s in ScenarioName] + ["all"],
        default="all",
        help=(
            "Scenario to run: baseline, rollback, safe_deploy, restored_2003_guard, "
            "or all (default: all)."
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20120801,
        help="Deterministic NumPy PRNG seed (default: 20120801).",
    )
    parser.add_argument(
        "--rollback-minute",
        type=int,
        default=20,
        help=(
            "Minute offset after 09:30 AM EDT when Servers 1..7 uninstall RLP_2012 "
            "(1..44, default: 20 = 09:50 AM EDT; assumed_model_param)."
        ),
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("out"),
        help="Output directory for simulation_summary.json and minute_by_minute.csv.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    params = AssumedModelParams(
        seed=args.seed,
        rollback_minute_offset=args.rollback_minute,
    )

    if args.scenario == "all":
        results = run_all_scenarios(params)
        primary = ScenarioName.ROLLBACK
    else:
        primary = ScenarioName(args.scenario)
        results = {primary: run_scenario(primary, params)}

    summary_path, csv_path = write_outputs(results, params, primary, args.out_dir)
    print(format_console_report(results, primary))
    print(f"\nWrote summary JSON: {summary_path}")
    print(f"Wrote time-series CSV: {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
