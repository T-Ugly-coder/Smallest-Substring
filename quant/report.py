"""Writes the results as a page a person can read."""

def _table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def quality_lines(q):
    return "\n".join([
        f"- {q['runs']} runs from {q['from']} to {q['to']} UTC, {q['hours']:.1f} hours.",
        f"- **Missing time:** {q['hours_missing']:.1f} hours ({q['pct_missing']:.0f}%). A hole of about {q['median_hole_s']:.0f} seconds "
        f"between runs, plus {q['holes_over_5min']} longer ones.",
        f"- **OKX swap trades:** {q['okx_swap_rows']:,} rows. Trade ids show {q['okx_swap_fills_missing_pct']:.1f}% of fills were never recorded, "
        f"nearly all in those holes ({q['okx_swap_fills_missing_inside_runs']} fills missing inside runs).",
        f"- **Late OKX trades:** {q['okx_trades_over_3s_late']:,} arrived over 3 seconds late, all in {q['runs_with_late_okx_trades']} busy runs. "
        "Prices here use the exchange's clock, so they don't distort results.",
        f"- **Liquidations:** {q['btc_liquidations']:,} for BTC. OKX sent {q['btc_liquidations_late_pct']:.0f}% of them over a minute late, some by hours; those are left out.",
    ])


def _lev(rows, low):
    return _table(["Leverage", "Result", "Worst fall", "Result if the true edge is at the low end", "Worst fall then"],
                  [[f"{r['leverage']}x", f"{r['return_pct']:+,.0f}%", f"-{r['max_drawdown_pct']:.0f}%", f"{q['return_pct']:+,.0f}%",
                    f"-{q['max_drawdown_pct']:.0f}%"] for r, q in zip(rows, low)])


def render(rec, yr):
    t, lr, fz, best, ca = rec["table"], yr["long_run"], yr["frozen"], yr["best"], yr["carry"]
    lead, pick, hold = lr["best_overall"], lr["picked_before"], lr["hold"]
    years = [c for c in lr["table"].columns if c.isdigit()]
    lead_row = lr["table"][(lr["table"].family == lead["family"]) & (lr["table"].variant == lead["variant"])].iloc[0]
    pays = int((t.net_all > 0).sum())
    ev = yr["table"][yr["table"].gross_bp.notna()]
    slow = ev.family.str.contains("funding")
    fast, fund = ev[~slow], ev[slow].sort_values("net_bp").iloc[-1]
    out = f"""# Results

Made by `python -m quant`. Research on past data, not trading advice, and nothing here places orders.
bp = basis point = 0.01%. "After costs" means exchange fees at the entry tier, half the spread and book impact for a $100k order.

## In short

- **Recorded data:** {pays or 'none'} of the {len(t)} rules tested on {rec['quality']['hours']:.0f} hours of order flow, books, liquidations and wallets makes money after costs.
- **The bounce after a sharp 1-minute move was noise.** It looked like 4 to 7 bp on the first 17 hours. Over a year and {fz['trades']:,} trades it is {fz['gross'][0]:+.1f} bp before costs ({fz['gross'][1]:+.1f} to {fz['gross'][2]:+.1f}), against {fz['gross'][0] - fz['net'][0]:.1f} bp of costs.
- **Fast rules can't pay taker fees.** Of {len(fast)} rules that trade on moves of 1 to 15 minutes, the best averages {fast.gross_bp.max():+.1f} bp a trade before costs of 7 to 10.
- **One lead, not proven:** following the {int(lead['variant'][:-1]) // 24}-day trend, {lead['family'].split(', ')[1]}. Since 2020 it has a Sharpe of {lead['sharpe']:.2f} after costs, against {hold['sharpe']:.2f} for just holding Bitcoin. It fell {lead['max_drawdown_pct']:.0f}% at its worst and lost {-lead['worst_12m_pct']:.0f}% in its worst 12 months.
- **Leverage makes even that rule dangerous.** At 5x its worst fall is {next(r for r in lead['leverage'] if r['leverage'] == 5)['max_drawdown_pct']:.0f}%, and at 10x it loses everything.

## The recording

{quality_lines(rec['quality'])}

Checked against OKX's own 1-second candles, the recorded trades give the same price in {100 * rec['price_check']:.1f}% of seconds.
Average cost beyond fees for $100k: {rec['slippage_100k_bp']['okx']:.2f} bp on OKX, {rec['slippage_100k_bp']['hl']:.2f} bp on Hyperliquid.

## Rules on the recorded data

{rec['from'][:16]} to {rec['to'][:16]} UTC; Bitcoin moved {rec['btc_change_pct']:+.1f}%. Orders fill 2 seconds after the signal.
"New hours" are those after the first 50 tests were done (19 Dec 14:45 UTC), so the rules had not seen them.
Ranges are 95% intervals from resampling whole hours. "Limit entry" enters with a limit order that waits a minute and often misses.

"""
    out += _table(["Rule", "Hold", "Trades", "Before costs, bp", "Range", "After costs", "With limit entry", "New hours only, before costs", "p, adjusted"],
                  [[r.rule, f"{r.hold_min}m", r.trades, f"{r.gross_all:+.1f}", f"{r.lo_all:+.1f} to {r.hi_all:+.1f}", f"{r.net_all:+.1f}",
                    f"{r.net_limit_entry:+.1f} ({r.trades_limit_entry})", f"{r.gross_new:+.1f} ({r.trades_new})", f"{r.p_all_adj:.2f}"]
                   for r in t.itertuples()])
    out += f"""

"p, adjusted" says how often a rule with no edge would look this good, corrected for testing {len(t)} rules; under 0.05 is the usual bar and none gets there.
Three days is short: most of these need hundreds to thousands of trades to settle.

## One year of prices, {yr['variants']} variants

OKX 1-minute candles, {yr['from'][:10]} to {yr['to'][:10]} ({yr['bars']:,} bars, {yr['missing_bars']} missing). Bitcoin moved {yr['buy_and_hold_pct']:+.0f}%.
For each family, the best variant on the first 60% is graded on the rest, from {yr['holdout_from']}. {yr['positive_after_costs']} of the {yr['variants']} variants end the year above zero.

"""
    out += _table(["Family", "Tried", "Best on the first 60%", "Sharpe there", "Sharpe after", "Result after, % of capital"],
                  [[p.family, p.variants, p.variant, f"{p.sharpe_in:.1f}", f"{p.sharpe_out:.1f}", f"{p.net_pct_out:+.0f}%"]
                   for p in yr["picks"].itertuples()])
    wf = yr["walk_forward"]
    out += f"""

- **Is the best one luck?** The year's best is {best['family']}, {best['variant']}, Sharpe {best['sharpe']:.1f}. If none of the {yr['variants']} had an edge, the best would still look this good {100 * yr['luck_p']:.0f}% of the time. Its deflated Sharpe probability is {best['deflated']:.2f}, and 0.95 is the usual bar.
- **Picking as you go:** choosing the best variant of the last 90 days each month made {wf['net_pct']:+.0f}% over {wf['days']} days, Sharpe {wf['sharpe']:.1f}, worst fall {wf['max_drawdown_pct']:.0f}%. Shorting a year that halved explains much of it.
- **Following extreme funding**, {fund.variant}, is the only trade-by-trade rule above zero: {fund.net_bp:+.1f} bp a trade after costs on {fund.trades:.0f} trades. It lost money on the first 60% of the year, so it is not evidence of an edge.
- **Collecting funding** (hold spot, short the perp on Hyperliquid): funding paid {ca['funding_pct_of_position']:.1f}% a year on the position. After costs that is {ca['net_pct_on_capital']:.1f}% a year on the money tied up, with {ca['months_negative']} of {ca['months']} months negative. That is a low return for the exchange risk.

## The slow trend rules since 2020

OKX hourly candles, {lr['from']} to {lr['to']} ({lr['missing_bars']} missing). Size shrinks when the market is wild and never goes above 1x. Yearly figures are % of capital after costs.

"""
    out += _table(["Rule", "Sharpe", "Before the last year", "Last year", "Worst fall"] + years,
                  [[f"{r['family']}, {r['variant']}", f"{r['sharpe']:.2f}", f"{r['sharpe_before']:.2f}", f"{r['sharpe_after']:.2f}", f"-{r['max_drawdown_pct']:.0f}%"]
                   + [f"{r[y]:+.0f}" for y in years] for r in lr["table"].to_dict("records")]
                  + [["*Just holding Bitcoin*", f"{hold['sharpe']:.2f}", "", "", f"-{hold['max_drawdown_pct']:.0f}%"] + [f"{lr['buy_and_hold'][y]:+.0f}" for y in years]])
    out += f"""

- **For:** {lead['family']}, {lead['variant']} earns {lead['bp_per_day']:.1f} bp a day ({lead['lo']:.1f} to {lead['hi']:.1f}). If none of these {len(lr['table'])} rules had an edge, the best would look this good about {100 * lr['luck_p']:.0f}% of the time.
- **Against:** its deflated Sharpe probability is {lead['deflated']:.2f}, below 0.95. Going only by the years before the last one, you would have picked {pick['family']}, {pick['variant']}, and the last year then made {pick['after'][0] * 365 / 100:+.0f}%. Much of the profit is from {' and '.join(sorted(years, key=lambda y: -lead_row[y])[:2])}.

What leverage does to that rule, {lr['from'][:4]} to now:

{_lev(lead['leverage'], lead['leverage_low'])}

This table compounds whole days, so it leaves out being liquidated within a day, which makes the higher rows look better than they would be.
"Low end" is the bottom of the 95% range above, which the data can't rule out.

A cautious size, a quarter of the Kelly bet on the low end of the edge, is {lead['safe_size']:.1f}x: less than the money you have, not more.

## How often leverage gets wiped out

Share of start times in the last year when a position left alone would have been liquidated (0.5% maintenance margin):

"""
    cols = [c for c in yr["liquidation"][0] if c != "leverage"]
    names = {"24h long": "Long, 1 day", "24h short": "Short, 1 day", "168h long": "Long, 1 week", "168h short": "Short, 1 week"}
    out += _table(["Leverage"] + [names[c] for c in cols], [[f"{r['leverage']}x"] + [f"{100 * r[c]:.1f}%" for c in cols] for r in yr["liquidation"]])
    return out + """

## Limits

- Funding for OKX is approximated with Hyperliquid's hourly rate, and before May 2023 with the usual 0.01% per 8 hours.
- Limit orders count as filled only when price trades through them. The real queue is unknown.
- The 30-day trend rule was noticed on the same years that the table shows. Only results from here on are a clean test of it.
- Order book, liquidation and wallet rules rest on three days in one market mood.
"""
