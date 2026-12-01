"""Eight-server SMARS routing model, with and without the rollback."""

from __future__ import annotations

import numpy as np

from smars_sim.models import (
    AssumedModelParams,
    MinuteMetrics,
    OrderSide,
    ParentOrder,
    ParentOrderStatus,
    ScenarioName,
    ScenarioResult,
    ServerCodeVersion,
    ServerNode,
    StockSpec,
    WarningEmail,
)
from smars_sim.sec_facts import (
    DEPLOYED_SERVERS_INITIAL,
    INCIDENT_DURATION_MINUTES,
    PRE_OPEN_WARNING_EMAIL_COUNT,
    PRE_OPEN_WARNING_MESSAGE,
    RLP_FLAG_BIT,
    SEC_AFFECTED_STOCKS_NET_LONG,
    SEC_AFFECTED_STOCKS_NET_SHORT,
    SMARS_SERVER_COUNT,
)


def _format_edt_minute(base_hour: int, base_minute: int, offset_minutes: int) -> str:
    """Format an EDT wall-clock HH:MM string from base time plus minute offset."""
    total_minutes = base_hour * 60 + base_minute + offset_minutes
    hour, minute = divmod(total_minutes, 60)
    return f"{hour:02d}:{minute:02d}"


def _format_edt_seconds(base_hour: int, base_minute: int, offset_seconds: int) -> str:
    """Format an EDT wall-clock HH:MM:SS string from base time plus seconds."""
    total_seconds = (base_hour * 60 + base_minute) * 60 + offset_seconds
    hour, rem = divmod(total_seconds, 3600)
    minute, second = divmod(rem, 60)
    return f"{hour:02d}:{minute:02d}:{second:02d}"


def _build_stock_universe(params: AssumedModelParams) -> list[StockSpec]:
    """Create the calibrated 154-stock universe (80 buy-side, 74 sell-side)."""
    rng = np.random.default_rng(params.seed + 101)

    long_raw = rng.uniform(0.65, 1.35, size=SEC_AFFECTED_STOCKS_NET_LONG)
    long_prices = long_raw * (params.avg_long_stock_price_usd / float(np.mean(long_raw)))

    short_raw = rng.uniform(0.65, 1.35, size=SEC_AFFECTED_STOCKS_NET_SHORT)
    short_prices = short_raw * (params.avg_short_stock_price_usd / float(np.mean(short_raw)))

    stocks: list[StockSpec] = []
    for idx, price in enumerate(long_prices, start=1):
        stocks.append(
            StockSpec(
                symbol=f"STK_L{idx:02d}",
                side=OrderSide.BUY,
                base_price_usd=round(float(price), 2),
            )
        )
    for idx, price in enumerate(short_prices, start=1):
        stocks.append(
            StockSpec(
                symbol=f"STK_S{idx:02d}",
                side=OrderSide.SELL,
                base_price_usd=round(float(price), 2),
            )
        )
    return stocks


def _build_arrival_counts_per_minute(total_orders: int, rollback_ref_minute: int = 20) -> list[int]:
    """Build a synthetic 45-minute arrival schedule (assumed_model_param).

    This is not what happened. SEC Release No. 34-70694 para 21 says Knight
    received the 212 customer parent orders before the open, for the opening
    auctions. Spreading arrivals over 45 minutes lets the rollback minute move
    anywhere in 1..44 while the order stream stays the same.

    For the default 352 calibration orders, minutes 0..19 receive 8 orders/minute
    (160 total, an exact multiple of 8) and minutes 20..44 receive 192 orders
    smoothly spread across 25 minutes.
    """
    if total_orders == 352:
        pre_counts = [8] * rollback_ref_minute
        post_minutes = INCIDENT_DURATION_MINUTES - rollback_ref_minute
        post_total = total_orders - sum(pre_counts)
        base_q, rem = divmod(post_total, post_minutes)
        post_counts = [base_q] * post_minutes
        for idx in np.linspace(0, post_minutes - 1, rem, dtype=int):
            post_counts[int(idx)] += 1
        while sum(post_counts) < post_total:
            for i in range(post_minutes):
                if post_counts[i] == base_q:
                    post_counts[i] += 1
                    break
        return pre_counts + post_counts

    base_q, rem = divmod(total_orders, INCIDENT_DURATION_MINUTES)
    counts = [base_q] * INCIDENT_DURATION_MINUTES
    for i in range(rem):
        counts[i] += 1
    return counts


def _generate_parent_orders(
    params: AssumedModelParams,
    stocks: list[StockSpec],
) -> list[ParentOrder]:
    """Generate the identical synthetic retail parent-order stream across scenarios."""
    rng = np.random.default_rng(params.seed + 202)
    counts = _build_arrival_counts_per_minute(params.total_incoming_rlp_parent_orders)

    # Cycle a single seeded permutation of all 154 calibrated stocks so any contiguous
    # window of 154+ orders covers all 80 buy-side and 74 sell-side symbols.
    perm = [stocks[int(i)] for i in rng.permutation(len(stocks))]
    symbol_sequence = [
        perm[idx % len(perm)] for idx in range(params.total_incoming_rlp_parent_orders)
    ]

    orders: list[ParentOrder] = []
    order_id = 1
    for minute_offset, count in enumerate(counts):
        for _ in range(count):
            stock = symbol_sequence[order_id - 1]
            # Typical small retail parent order: 100 to 1,500 shares in 100-share lots
            target_shares = int(rng.integers(1, 16)) * 100
            orders.append(
                ParentOrder(
                    order_id=order_id,
                    arrival_minute=minute_offset,
                    symbol=stock.symbol,
                    side=stock.side,
                    target_shares=target_shares,
                    flag_bits=RLP_FLAG_BIT,
                )
            )
            order_id += 1
    return orders


def _build_initial_servers(scenario: ScenarioName) -> list[ServerNode]:
    """Construct the 8 SMARS routing servers as of 08:00 AM EDT on August 1, 2012."""
    servers: list[ServerNode] = []
    for server_id in range(1, SMARS_SERVER_COUNT + 1):
        if scenario == ScenarioName.SAFE_DEPLOY:
            version = ServerCodeVersion.RLP_2012
            updated = True
        elif server_id <= DEPLOYED_SERVERS_INITIAL:
            version = ServerCodeVersion.RLP_2012
            updated = True
        else:
            # Server 8 was skipped during the staged deployment starting July 27, 2012
            updated = False
            if scenario == ScenarioName.RESTORED_2003_GUARD:
                version = ServerCodeVersion.LEGACY_POWER_PEG_2003_SAFE
            else:
                version = ServerCodeVersion.LEGACY_POWER_PEG_2005
        servers.append(
            ServerNode(
                server_id=server_id,
                code_version=version,
                updated_in_july_2012_rollout=updated,
            )
        )
    return servers


def _simulate_pre_open_warning_emails(
    servers: list[ServerNode],
    seed: int,
) -> list[WarningEmail]:
    """Simulate the 97 pre-open 'Power Peg disabled' emails (08:01 to 09:30 AM EDT).

    Per SEC Release No. 34-70694 para 19, starting at approximately 8:01 a.m. EDT,
    an internal Knight system generated 97 automated emails referencing SMARS and
    identifying an error ('Power Peg disabled'), sent to a group of Knight personnel
    who generally did not review them when received.
    """
    unpatched_servers = [s for s in servers if not s.updated_in_july_2012_rollout]
    if not unpatched_servers:
        return []

    rng = np.random.default_rng(seed + 303)
    # 08:01:00 to 09:29:59 EDT spans 89 minutes = 5,340 seconds; first email at 08:01:00.
    remaining_seconds = sorted(
        int(x) for x in rng.integers(1, 89 * 60, size=PRE_OPEN_WARNING_EMAIL_COUNT - 1)
    )
    offsets = [0, *remaining_seconds]

    emails: list[WarningEmail] = []
    for idx, sec_offset in enumerate(offsets, start=1):
        server = unpatched_servers[(idx - 1) % len(unpatched_servers)]
        emails.append(
            WarningEmail(
                email_id=idx,
                timestamp_edt=_format_edt_seconds(8, 1, sec_offset),
                server_id=server.server_id,
                subject=f"[SMARS-SRV{server.server_id}] {PRE_OPEN_WARNING_MESSAGE}",
                body_snippet=(
                    f"Internal system notification referencing SMARS server {server.server_id}: "
                    f"{PRE_OPEN_WARNING_MESSAGE}."
                ),
                recipient_group="knight_personnel_group_not_reviewed_on_receipt",
                reviewed_on_receipt=False,
                alert_paged=False,
            )
        )
    return emails


def _scenario_description(
    scenario: ScenarioName,
    halted_2003_count: int,
    rollback_timestamp: str | None,
) -> str:
    """Describe the scenario using counts from the actual run."""
    descriptions = {
        ScenarioName.BASELINE: (
            "Counterfactual without rollback: Servers 1..7 keep RLP_2012 and only "
            "Server 8 runs unguarded 2005 Power Peg (1/8 = 12.5% susceptible-server share)."
        ),
        ScenarioName.ROLLBACK: (
            "Historical August 1, 2012 failure mode: Server 8 starts unpatched (1/8), "
            f"then Servers 1..7 uninstall RLP_2012 simultaneously at {rollback_timestamp} EDT "
            "(assumed_model_param), jumping susceptible-server share from 1/8 (12.5%) to "
            "8/8 (100.0%, exact 8.0x under uniform round-robin)."
        ),
        ScenarioName.SAFE_DEPLOY: (
            "Control case: all 8/8 SMARS servers receive RLP_2012 before open "
            "(0 warning emails, 0 runaway orders, 0 excess shares, $0.00 unwanted loss)."
        ),
        ScenarioName.RESTORED_2003_GUARD: (
            "Control case: Server 8 is skipped and Servers 1..7 are rolled back at "
            f"{rollback_timestamp} EDT, but legacy Power Peg retains its 2003 "
            f"cumulative-quantity stop, halting all {halted_2003_count} triggered orders "
            "cleanly at parent target quantity (0 runaway orders, 0 excess shares)."
        ),
    }
    return descriptions[scenario]


def _compute_excess_fill_deltas(
    prev_executed_shares: int,
    target_shares: int,
    execs: int,
    shares: int,
) -> tuple[int, int]:
    """Return (excess_execs_delta, excess_shares_delta) against actual cumulative fills.

    A parent that is still underfilled or exactly filled after this batch
    (prev_executed_shares + shares <= target_shares) gets 0 excess executions
    and 0 excess shares, whatever the lot size. When a batch crosses
    target_shares, the shares are spread across the fills and only the fills
    past target_shares count as excess.
    """
    if execs <= 0 or shares <= 0:
        return 0, 0

    remaining_target = max(0, target_shares - prev_executed_shares)
    if shares <= remaining_target:
        return 0, 0

    if remaining_target == 0:
        return execs, shares

    excess_shares_delta = shares - remaining_target
    base_lot, rem = divmod(shares, execs)
    higher_block_shares = rem * (base_lot + 1)
    if remaining_target <= higher_block_shares:
        target_only_execs = remaining_target // (base_lot + 1)
    elif base_lot > 0:
        target_only_execs = rem + (remaining_target - higher_block_shares) // base_lot
    else:
        target_only_execs = rem

    excess_execs_delta = max(1, execs - target_only_execs)
    return excess_execs_delta, excess_shares_delta


def run_scenario(
    scenario: ScenarioName | str,
    params: AssumedModelParams | None = None,
) -> ScenarioResult:
    """Run one deterministic simulation scenario of the 8-server SMARS router."""
    scenario_enum = ScenarioName(scenario)
    cfg = params or AssumedModelParams()
    rng = np.random.default_rng(cfg.seed + 404)

    stocks = _build_stock_universe(cfg)
    stock_by_symbol = {s.symbol: s for s in stocks}
    orders = _generate_parent_orders(cfg, stocks)
    servers = _build_initial_servers(scenario_enum)

    # Pre-open phase: 08:01 to 09:30 AM EDT
    warning_emails = _simulate_pre_open_warning_emails(servers, cfg.seed)

    initial_defective_count = sum(1 for s in servers if s.is_defective_runaway)
    initial_defective_share = initial_defective_count / SMARS_SERVER_COUNT

    # Group incoming parent orders by arrival minute (0..44 => 09:30..10:14 EDT)
    orders_by_minute: list[list[ParentOrder]] = [[] for _ in range(INCIDENT_DURATION_MINUTES)]
    for order in orders:
        orders_by_minute[order.arrival_minute].append(order)

    rollback_should_happen = scenario_enum in (
        ScenarioName.ROLLBACK,
        ScenarioName.RESTORED_2003_GUARD,
    )
    rollback_done = False
    rollback_timestamp: str | None = None

    active_runaway_orders: list[ParentOrder] = []
    cum_excess_shares_by_symbol: dict[str, int] = {s.symbol: 0 for s in stocks}
    cum_net_long_usd = 0.0
    cum_net_short_usd = 0.0
    cum_gross_executions = 0
    cum_runaway_parent_gross_executions = 0
    cum_excess_executions = 0
    cum_gross_shares = 0
    cum_runaway_parent_gross_shares = 0
    cum_excess_shares = 0
    cum_loss_usd = 0.0

    clean_orders_count = 0
    halted_2003_count = 0
    runaway_orders_count = 0
    power_peg_invocations = 0

    # Round-robin cursor across servers 1..8 (indices 0..7)
    rr_cursor = 0
    minute_series: list[MinuteMetrics] = []

    for minute in range(INCIDENT_DURATION_MINUTES):
        timestamp_edt = _format_edt_minute(9, 30, minute)

        # Apply simultaneous rollback at rollback_minute_offset
        if rollback_should_happen and not rollback_done and minute == cfg.rollback_minute_offset:
            reverted_version = (
                ServerCodeVersion.LEGACY_POWER_PEG_2003_SAFE
                if scenario_enum == ScenarioName.RESTORED_2003_GUARD
                else ServerCodeVersion.LEGACY_POWER_PEG_2005
            )
            for server in servers:
                if server.server_id <= DEPLOYED_SERVERS_INITIAL:
                    server.code_version = reverted_version
            rollback_done = True
            rollback_timestamp = timestamp_edt

        defective_now = sum(1 for s in servers if s.is_defective_runaway)
        defective_share_now = defective_now / SMARS_SERVER_COUNT
        amp_factor = (
            defective_share_now / initial_defective_share
            if initial_defective_share > 0.0
            else 0.0
        )

        minute_gross_execs = 0
        minute_excess_execs = 0
        minute_gross_shares = 0
        minute_excess_shares = 0
        minute_loss = 0.0

        # Route incoming parent orders arriving during this minute
        incoming = orders_by_minute[minute]
        new_runaway_this_minute = 0
        for order in incoming:
            server = servers[rr_cursor]
            rr_cursor = (rr_cursor + 1) % SMARS_SERVER_COUNT
            order.assigned_server_id = server.server_id
            status = server.handle_parent_order_flag(order.flag_bits)
            order.status = status

            if status == ParentOrderStatus.FILLED_CLEANLY:
                # Normal RLP_2012 execution fills exact target quantity -> 0 excess shares
                target_execs = max(1, order.target_shares // 100)
                order.executed_shares = order.target_shares
                order.child_executions = target_execs
                minute_gross_execs += target_execs
                minute_gross_shares += order.target_shares
                clean_orders_count += 1
            elif status == ParentOrderStatus.HALTED_BY_2003_GUARD:
                # Power Peg fires, but the 2003 cumulative qty check stops it
                # at the target quantity -> 0 excess shares
                target_execs = max(1, order.target_shares // 100)
                order.triggered_power_peg = True
                order.executed_shares = order.target_shares
                order.child_executions = target_execs
                minute_gross_execs += target_execs
                minute_gross_shares += order.target_shares
                power_peg_invocations += 1
                halted_2003_count += 1
            else:
                # Unguarded 2005 Power Peg: enters endless child-order loop
                order.triggered_power_peg = True
                power_peg_invocations += 1
                runaway_orders_count += 1
                new_runaway_this_minute += 1
                active_runaway_orders.append(order)

        # Fire child orders for every active unguarded Power Peg parent order
        for order in active_runaway_orders:
            stock = stock_by_symbol[order.symbol]
            execs = int(rng.poisson(cfg.child_executions_per_runaway_parent_per_min))

            # No executions this minute means no shares and no loss
            if execs == 0:
                continue

            low_lot = max(1.0, cfg.mean_shares_per_child_execution - 15.0)
            high_lot = cfg.mean_shares_per_child_execution + 15.0
            avg_lot = float(
                np.clip(
                    rng.normal(cfg.mean_shares_per_child_execution, 1.5),
                    low_lot,
                    high_lot,
                )
            )
            shares = max(1, int(round(execs * avg_lot)))

            excess_execs_delta, excess_shares_delta = _compute_excess_fill_deltas(
                prev_executed_shares=order.executed_shares,
                target_shares=order.target_shares,
                execs=execs,
                shares=shares,
            )

            order.child_executions += execs
            order.excess_executions += excess_execs_delta
            order.executed_shares += shares

            minute_gross_execs += execs
            minute_gross_shares += shares
            cum_runaway_parent_gross_executions += execs
            cum_runaway_parent_gross_shares += shares
            minute_excess_execs += excess_execs_delta
            minute_excess_shares += excess_shares_delta

            if excess_shares_delta <= 0:
                continue

            prev_stock_shares = cum_excess_shares_by_symbol[order.symbol]
            mid_stock_shares = prev_stock_shares + 0.5 * excess_shares_delta
            cum_excess_shares_by_symbol[order.symbol] = prev_stock_shares + excess_shares_delta

            # Simple price impact + spread + unwind slippage, applied only to the
            # unwanted shares past the customer's target
            impact_frac = min(
                cfg.max_single_stock_dislocation_frac,
                (cfg.base_half_spread_bps / 10_000.0)
                + (cfg.price_impact_bps_per_million_shares / 10_000.0)
                * (mid_stock_shares / 1_000_000.0),
            )
            unwind_frac = cfg.unwind_liquidation_bps / 10_000.0

            notional_at_base = excess_shares_delta * stock.base_price_usd
            if stock.side == OrderSide.BUY:
                cum_net_long_usd += notional_at_base
            else:
                cum_net_short_usd += notional_at_base

            minute_loss += notional_at_base * (impact_frac + unwind_frac)

        cum_gross_executions += minute_gross_execs
        cum_excess_executions += minute_excess_execs
        cum_gross_shares += minute_gross_shares
        cum_excess_shares += minute_excess_shares
        cum_loss_usd += minute_loss

        phase = "post_rollback" if rollback_done else "pre_rollback"
        if scenario_enum == ScenarioName.SAFE_DEPLOY:
            phase = "safe_8_of_8"
        elif scenario_enum == ScenarioName.BASELINE:
            phase = "single_server_drift"
        elif scenario_enum == ScenarioName.RESTORED_2003_GUARD:
            phase = "guarded_post_rollback" if rollback_done else "guarded_pre_rollback"

        minute_series.append(
            MinuteMetrics(
                scenario=scenario_enum.value,
                minute_offset=minute,
                timestamp_edt=timestamp_edt,
                phase=phase,
                rollback_active=rollback_done,
                defective_servers=defective_now,
                total_servers=SMARS_SERVER_COUNT,
                defective_server_share=round(defective_share_now, 6),
                amplification_vs_initial=round(amp_factor, 4),
                incoming_parent_orders=len(incoming),
                new_runaway_parent_orders=new_runaway_this_minute,
                active_runaway_parent_orders=len(active_runaway_orders),
                minute_gross_executions=minute_gross_execs,
                cumulative_gross_executions=cum_gross_executions,
                minute_excess_executions=minute_excess_execs,
                cumulative_excess_executions=cum_excess_executions,
                minute_gross_shares=minute_gross_shares,
                cumulative_gross_shares=cum_gross_shares,
                minute_excess_shares=minute_excess_shares,
                cumulative_excess_shares=cum_excess_shares,
                cumulative_net_long_usd=round(cum_net_long_usd, 2),
                cumulative_net_short_usd=round(cum_net_short_usd, 2),
                minute_loss_usd=round(minute_loss, 2),
                cumulative_loss_usd=round(cum_loss_usd, 2),
            )
        )

    final_defective_share = sum(1 for s in servers if s.is_defective_runaway) / SMARS_SERVER_COUNT
    final_amp_factor = (
        final_defective_share / initial_defective_share
        if initial_defective_share > 0.0
        else 0.0
    )

    affected_long = sum(
        1
        for sym, qty in cum_excess_shares_by_symbol.items()
        if qty > 0 and stock_by_symbol[sym].side == OrderSide.BUY
    )
    affected_short = sum(
        1
        for sym, qty in cum_excess_shares_by_symbol.items()
        if qty > 0 and stock_by_symbol[sym].side == OrderSide.SELL
    )

    return ScenarioResult(
        scenario=scenario_enum,
        description=_scenario_description(scenario_enum, halted_2003_count, rollback_timestamp),
        params=cfg,
        rollback_executed=rollback_done,
        rollback_timestamp_edt=rollback_timestamp,
        pre_open_warning_emails=warning_emails,
        servers_final=servers,
        defective_server_share_initial=round(initial_defective_share, 6),
        defective_server_share_post_rollback=round(final_defective_share, 6),
        defective_share_amplification_factor=round(final_amp_factor, 4),
        total_incoming_parent_orders=len(orders),
        clean_parent_orders=clean_orders_count,
        halted_by_2003_guard_orders=halted_2003_count,
        runaway_parent_orders=runaway_orders_count,
        power_peg_invocations=power_peg_invocations,
        affected_stocks_total=affected_long + affected_short,
        affected_stocks_net_long=affected_long,
        affected_stocks_net_short=affected_short,
        gross_executions=cum_gross_executions,
        runaway_parent_gross_executions=cum_runaway_parent_gross_executions,
        excess_executions=cum_excess_executions,
        gross_shares=cum_gross_shares,
        runaway_parent_gross_shares=cum_runaway_parent_gross_shares,
        excess_shares=cum_excess_shares,
        net_long_position_usd=round(cum_net_long_usd, 2),
        net_short_position_usd=round(cum_net_short_usd, 2),
        estimated_loss_usd=round(cum_loss_usd, 2),
        minute_series=minute_series,
    )


def run_all_scenarios(
    params: AssumedModelParams | None = None,
) -> dict[ScenarioName, ScenarioResult]:
    """Run all four scenarios with identical seeds and incoming parent-order flow."""
    cfg = params or AssumedModelParams()
    return {name: run_scenario(name, cfg) for name in ScenarioName}
