# Knight Capital SMARS and rollback simulator

On August 1, 2012, a botched deployment to SMARS, Knight Capital's automated equity order router, routed millions of unintended orders into the market over about 45 minutes, for more than 4 million executions in 154 stocks. Knight lost more than $460 million on the positions it was left holding. This is a small, deterministic Python model of that morning, written mostly to answer one question: how much worse did the rollback make it?

## Watch the reconstruction or run it in your browser

[The companion documentary and interactive simulator](https://brittlestack.com/episodes/knight-capital) put the eight servers on the same desk. Move the rollback minute to see which orders hit the retired code.

[Watch on the Brittle Stack YouTube channel](https://www.youtube.com/@brittlestack) · [Get release alerts by email](https://brittlestack.com/#alerts)
<!-- On publication, add the direct Episode 1 watch URL here: https://youtu.be/<EP01_YOUTUBE_ID> -->

Knight consented to the SEC order without admitting or denying its findings. The historical figures here come from that order: Release No. 34-70694, October 16, 2013, Administrative Proceeding File No. 3-15570, *In the Matter of Knight Capital Americas LLC* ([PDF](https://www.sec.gov/files/litigation/admin/2013/34-70694.pdf)). It's short and worth reading.

## SEC facts vs. model assumptions

The order has plenty of hard numbers, but it doesn't publish Knight's fill logs, the exact minute of the rollback, stock-by-stock prices, or order book depth. Any simulation has to fill those gaps, so the code keeps two kinds of values apart:

- `sec_34_70694_verified`: taken from the order. Each constant in `smars_sim/sec_facts.py` cites its paragraph.
- `assumed_model_param`: everything else the model needs. That covers the arrival schedule, the rollback minute, child order rate, lot size, prices, and the impact and unwind slippage. These are tagged in the source and in the JSON output.

One deliberate departure from the record: paragraph 21 says Knight received the 212 parent orders before the open, for the opening auctions. Here a synthetic stream of 352 orders arrives over 45 minutes instead, so the rollback can be placed at any minute from 1 to 44 against the same order flow.

So please don't read the output as Knight's actual execution records. It's a model.

## What happened, per the SEC order

1. **2003.** Knight stopped using an old feature called Power Peg but left the code in SMARS (para 14).
2. **2005.** Knight moved the cumulative quantity function to an earlier point in the SMARS code and didn't retest Power Peg (para 14). From then on, Power Peg would keep routing child orders after a parent order was filled (para 16).
3. **2012.** New code for the NYSE Retail Liquidity Program (RLP) repurposed a flag, set to "yes", that used to turn Power Peg on (para 13). In this model that flag is bit `0x01`.
4. **July 27, 2012.** Knight started rolling the RLP code out to its eight SMARS servers in stages. A technician didn't copy it to one of them. No second technician reviewed the deployment, and there were no written procedures requiring it (para 15).
5. **August 1, from about 08:01 EDT.** An internal Knight system sent 97 automated emails referencing SMARS and identifying an error, "Power Peg disabled". They went to a group of Knight personnel who generally didn't review them when they came in (para 19).
6. **09:30 EDT, the open.** Orders routed to the eighth server set off Power Peg. Trying to fix it, Knight uninstalled the new RLP code from the seven servers where it had been deployed correctly. That made things worse: incoming parent orders now triggered Power Peg on those servers too (para 1, 17, 27). It went on for about 45 minutes. The model stops at 10:15 EDT, which is an assumed cutoff, not a timestamp from the order.

## Why the rollback mattered

Assume orders are spread round-robin across the eight servers and servers 1 to 7 are rolled back at the same moment (both are model assumptions). Before the rollback, 1 server in 8 will run Power Peg. After it, all 8 will. That's an exact 8x jump, and it shows up directly in new runaway activations over minutes 20 to 44: 192 with the rollback, 24 without.

Over the full 45 minutes (`seed=20120801`, rollback at minute 20, 09:50 EDT):

| | No rollback | Rollback | Ratio |
| --- | ---: | ---: | ---: |
| Runaway parent orders | 44 | 212 | 4.82x |
| Excess child executions | 1,263,814 | 4,007,731 | 3.17x |
| Excess shares | 125,558,503 | 397,859,255 | 3.17x |
| Estimated loss | $143.09M | $463.56M | 3.24x |

## Running it

You need Python 3.13+ and numpy. pytest if you want to run the tests.

```bash
pip install -e ".[dev]"

# All four scenarios. Writes out/simulation_summary.json and out/minute_by_minute.csv
smars-sim --scenario all

# Or straight from a checkout, without installing
python run_sim.py --scenario rollback --rollback-minute 20 --seed 20120801
python run_sim.py --scenario baseline
python run_sim.py --scenario safe_deploy
python run_sim.py --scenario restored_2003_guard

python -m pytest -v
```

`--rollback-minute` takes any value from 1 to 44 if you want to see how much the timing matters.

## Scenarios

- `baseline`: server 8 never got the new code, and nobody rolls anything back.
- `rollback`: what actually happened. Server 8 is stale, then servers 1 to 7 are rolled back.
- `safe_deploy`: the technician gets all eight servers. No warning emails, and Power Peg never fires.
- `restored_2003_guard`: the same mistakes as `rollback`, except Power Peg still has its 2003 cumulative quantity check (the code as it was before the 2005 move). Every triggered order stops at its target.

The last two are sanity checks. The tests assert that both end with zero excess shares and $0 loss.

Results with the defaults (`seed=20120801`, rollback at minute 20, 09:50 EDT). The loss column is model output (`assumed_model_param`).

| Scenario | Pre-open emails | Susceptible servers | Runaway parents | Excess executions | Gross shares | Excess shares | Est. loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | 97 | 12.5% -> 12.5% | 44 | 1,263,814 | 125.83M | 125.56M | $143.09M |
| `rollback` | 97 | 12.5% -> 100.0% | 212 | 4,007,731 | 398.13M | 397.86M | $463.56M |
| `safe_deploy` | 0 | 0.0% -> 0.0% | 0 | 0 | 0.27M | 0.00M | $0.00M |
| `restored_2003_guard` | 97 | 0.0% -> 0.0% | 0 | 0 | 0.27M | 0.00M | $0.00M |

`gross_shares` counts every filled share, including the 272,800 shares the 352 customer parent orders actually asked for. `excess_shares` counts only shares filled past each parent order's target.

## How close is it to the SEC numbers?

Part of the match is by construction. The 352-order stream and the 154-stock universe (80 long, 74 short) are calibration inputs, chosen so the default run lands at the scale described in paragraphs 1 and 17. Hitting 212 parents and 154 stocks is not a prediction. Executions, shares, positions and loss do come out of the model, from the assumed child order rate, lot size, prices and impact.

For executions and shares, the fair comparison is the 212 runaway parents alone (`runaway_parent_gross_*`), since that's the population paragraph 17 describes. All-352 gross and excess-only totals are listed next to it.

| Metric | SEC order (`sec_34_70694_verified`) | Default `rollback` run (`assumed_model_param`) | Where the model number comes from |
| --- | ---: | ---: | --- |
| Pre-open warning emails | 97, starting ~08:01 EDT (para 19) | 97 (`08:01:00` to `09:29:09` EDT) | SEC count; timestamps are synthetic |
| Runaway parent orders | 212 (para 1, 17; received pre-open, para 21) | 212 | Calibrated (352 orders, rollback at minute 20) |
| Affected stocks | 154: 80 long / 74 short (para 1, 17) | 154: 80 long / 74 short | Calibrated synthetic stock universe |
| Executions | > 4,000,000 (para 1, 17; 212 parents) | 4,009,353 (212-parent gross); 4,010,391 (all-352 gross); 4,007,731 (excess) | Assumed child order rate |
| Shares traded | > 397,000,000 (para 1, 17; 212 parents) | 398,028,255 (212-parent gross); 398,132,055 (all-352 gross); 397,859,255 (excess) | Assumed lot size |
| Unwanted net positions | ~$3.50B long / ~$3.15B short (para 1, 17) | $3.52B long / $3.14B short | Assumed stock prices |
| Realized loss | More than $460,000,000 (para 1, 17) | $463,562,051 | Assumed impact and unwind slippage |

## Output files

- `out/simulation_summary.json`: the run settings, the SEC facts with their paragraph citations, the assumed parameters, per-server routing counts, the rollback comparison (ratios are `null` when the baseline is zero), and the SEC vs. simulated table above.
- `out/minute_by_minute.csv`: one row per minute from 09:30 to 10:14 EDT, 45 rows per scenario, with gross and excess executions and shares in separate columns. Easy to load into whatever you plot with.

## Layout

```text
.
|-- LICENSE
|-- README.md
|-- pyproject.toml
|-- run_sim.py
|-- smars_sim/
|   |-- __init__.py
|   |-- cli.py
|   |-- engine.py
|   |-- models.py
|   |-- reporting.py
|   `-- sec_facts.py
`-- tests/
    `-- test_smars_sim.py
```

If something here doesn't match the SEC order, please open an issue.

[Run the browser simulator and watch the film](https://brittlestack.com/episodes/knight-capital) · [Brittle Stack on YouTube](https://www.youtube.com/@brittlestack) · [Email me the next release](https://brittlestack.com/#alerts)

## License

MIT. See [LICENSE](LICENSE).
