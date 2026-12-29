from datetime import datetime, timedelta

import pandas as pd
import pytest

from alphanexus.backtest import BacktestConfig, run_backtest
from alphanexus.metrics import sharpe_ratio
from alphanexus.strategies import StrategyConfig, warmup_bars


def sample_prices() -> pd.DataFrame:
    start = datetime(2024, 1, 1)
    close = [10, 10, 10, 10, 10, 11, 12, 13, 14, 15, 14, 13, 12, 11, 10]
    return pd.DataFrame(
        {
            "date": [start + timedelta(days=index) for index in range(len(close))],
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": [1000] * len(close),
        }
    )


def test_backtest_generates_metrics_and_never_loses_cash_to_negative_fee_bug():
    result, metrics = run_backtest(
        sample_prices(),
        StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5),
        BacktestConfig(starting_cash=10_000, fee_bps=10, slippage_bps=0),
    )

    assert not result.empty
    assert result["cash"].min() >= -0.000001
    assert "total_return" in metrics
    assert "max_drawdown" in metrics
    assert "sharpe_ratio" in metrics


def test_signals_are_lagged_to_avoid_lookahead_bias():
    # The fast SMA (window 2) first rises above the slow SMA (window 5) on the
    # bar where price jumps to 11. Without lagging, the buy would execute on
    # that same bar's close. With the one-bar lag it must execute on the
    # *following* bar instead, proving we never trade on a close we just saw.
    from alphanexus.strategies import StrategyConfig, generate_signals

    signals = generate_signals(
        sample_prices(),
        StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5),
    )

    # Find the first bar whose own SMAs cross long, then confirm the buy
    # (trade_signal == 1) lands on the next bar, not that one.
    crossover_bar = (signals["fast_sma"] > signals["slow_sma"]).idxmax()
    assert signals.loc[crossover_bar, "trade_signal"] == 0
    assert signals.loc[crossover_bar + 1, "trade_signal"] == 1


def test_backtest_records_executed_trades_only_when_position_changes():
    result, _ = run_backtest(
        sample_prices(),
        StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5),
        BacktestConfig(starting_cash=10_000, fee_bps=0, slippage_bps=0),
    )

    trades = result[result["trade_signal"] != 0]

    assert set(trades["trade_signal"]).issubset({-1, 1})
    assert len(trades) <= 2


def test_trade_quantity_records_shares_bought_and_sold():
    result, _ = run_backtest(
        sample_prices(),
        StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5),
        BacktestConfig(starting_cash=10_000, fee_bps=0, slippage_bps=0),
    )

    trades = result[result["trade_signal"] != 0]

    assert list(trades["trade_signal"]) == [1, -1]
    assert trades["trade_shares"].gt(0).all()
    assert trades.iloc[0]["trade_shares"] == trades.iloc[1]["trade_shares"]
    assert trades.iloc[1]["shares"] == 0


def price_frame(close: list[float]) -> pd.DataFrame:
    start = datetime(2024, 1, 1)
    return pd.DataFrame(
        {
            "date": [start + timedelta(days=index) for index in range(len(close))],
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": [1000] * len(close),
        }
    )


@pytest.mark.parametrize("oversold,overbought", [(60, 70), (30, 40), (30, 70)])
def test_rsi_waits_for_a_defined_indicator_and_the_execution_lag(oversold, overbought):
    # A flat, defined RSI is 50. Thresholds above 50 used to buy on bar 1
    # because undefined warmup values were also filled with 50.
    result, _ = run_backtest(
        price_frame([10.0] * 30),
        StrategyConfig(name="rsi_mean_reversion", rsi_window=14, oversold=oversold, overbought=overbought),
        BacktestConfig(fee_bps=0, slippage_bps=0),
    )

    assert result["rsi"].iloc[:14].isna().all()
    assert result["signal"].iloc[:15].eq(0).all()
    assert result["trade_signal"].iloc[:15].eq(0).all()
    if oversold > 50:
        assert result["trade_signal"].iloc[15] == 1
    else:
        assert result["trade_signal"].eq(0).all()


def rising_prices() -> pd.DataFrame:
    """A path that is still trending up on the final bar.

    The strategy is therefore holding a position when the data runs out, which
    is the case that separates marking to market from realizing a trade.
    """
    return price_frame([10, 10, 10, 10, 10, 11, 12, 13, 14, 15, 16, 17, 18])


def two_round_trips() -> pd.DataFrame:
    """Up, down, up, down: enough to enter and exit twice, ending net down."""
    return price_frame(
        [10] * 5
        + [11, 12, 13, 14, 15]
        + [14, 13, 12, 11, 10]
        + [11, 12, 13, 14, 15]
        + [14, 13, 12, 11, 10]
    )


def two_winning_round_trips() -> pd.DataFrame:
    """Two round trips that each close well above their entry.

    The rallies are long enough that the exit (which lags the top by a couple
    of bars) still lands above the entry, so the account grows between trades.
    """
    return price_frame(
        [10] * 5
        + [11, 12, 13, 14, 15, 16, 17, 18, 19, 20]
        + [19, 18, 17, 16]
        + [17, 18, 19, 20, 21, 22]
        + [21, 20, 19, 18, 17]
    )


CROSSOVER = StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5)


def final_equity(prices: pd.DataFrame, **config) -> float:
    result, _ = run_backtest(prices, CROSSOVER, BacktestConfig(**config))
    return float(result["portfolio_value"].iloc[-1])


# --------------------------------------------------------------------------
# Trading costs
# --------------------------------------------------------------------------


def test_fees_and_slippage_both_cost_money():
    # Guards the sign of fee_rate and slippage_rate. If either were applied in
    # the wrong direction, trading would become free or profitable and every
    # other test in this file would still pass.
    prices = two_round_trips()
    free = final_equity(prices, fee_bps=0, slippage_bps=0)

    assert final_equity(prices, fee_bps=10, slippage_bps=0) < free
    assert final_equity(prices, fee_bps=0, slippage_bps=10) < free
    assert final_equity(prices, fee_bps=10, slippage_bps=10) < free


def test_higher_costs_hurt_more():
    prices = two_round_trips()

    cheap = final_equity(prices, fee_bps=5, slippage_bps=5)
    expensive = final_equity(prices, fee_bps=50, slippage_bps=50)

    assert expensive < cheap


def test_slippage_fills_a_buy_above_the_close():
    # Paying up on entry buys strictly fewer shares for the same cash.
    prices = two_round_trips()

    clean, _ = run_backtest(prices, CROSSOVER, BacktestConfig(fee_bps=0, slippage_bps=0))
    slipped, _ = run_backtest(prices, CROSSOVER, BacktestConfig(fee_bps=0, slippage_bps=100))

    first_clean_buy = clean[clean["trade_signal"] == 1].iloc[0]
    first_slipped_buy = slipped[slipped["trade_signal"] == 1].iloc[0]

    assert first_slipped_buy["trade_shares"] < first_clean_buy["trade_shares"]


def test_a_costless_backtest_leaves_no_cash_stranded():
    # With allocation 1 and no fees the entry should deploy the whole balance,
    # not 99.99% of it. A rounding slip here silently shrinks every position.
    result, _ = run_backtest(
        two_round_trips(),
        CROSSOVER,
        BacktestConfig(starting_cash=10_000, fee_bps=0, slippage_bps=0),
    )

    first_buy_index = result.index[result["trade_signal"] == 1][0]

    assert result.loc[first_buy_index, "cash"] == pytest.approx(0.0)


def test_a_full_allocation_entry_leaves_exactly_zero_cash_with_costs():
    # The entry used to rebuild the amount spent as `investable + fee`, which
    # rounds differently from the cash it came from and left balances such as
    # -1.8e-12 in the API response and the trade CSV. Spending `cash *
    # allocation` directly makes a full-allocation entry land on exactly 0.
    result, _ = run_backtest(
        two_round_trips(),
        CROSSOVER,
        BacktestConfig(starting_cash=10_000, fee_bps=5, slippage_bps=5),
    )

    buys = result[result["trade_signal"] == 1]

    assert len(buys) == 2  # the second entry is sized from post-exit cash
    assert (buys["cash"] == 0.0).all()


# --------------------------------------------------------------------------
# Allocation
# --------------------------------------------------------------------------


def test_allocation_caps_how_much_cash_is_deployed():
    result, _ = run_backtest(
        two_round_trips(),
        CROSSOVER,
        BacktestConfig(starting_cash=10_000, fee_bps=0, slippage_bps=0, allocation=0.5),
    )

    first_buy_index = result.index[result["trade_signal"] == 1][0]

    # Half in, half held back as cash.
    assert result.loc[first_buy_index, "cash"] == pytest.approx(5_000.0)


def test_a_smaller_allocation_dampens_the_outcome():
    # This path ends below where it started, so less exposure means a smaller
    # loss. The point is that allocation actually scales risk.
    prices = two_round_trips()

    full = final_equity(prices, starting_cash=10_000, fee_bps=0, slippage_bps=0, allocation=1.0)
    tenth = final_equity(prices, starting_cash=10_000, fee_bps=0, slippage_bps=0, allocation=0.1)

    assert full < 10_000
    assert full < tenth < 10_000


def test_allocation_is_a_fraction_of_current_cash_not_of_starting_cash():
    # Pinning a real modelling decision. Sizing off the *current* balance means
    # exposure compounds: a winning round trip makes the next entry larger.
    # Sizing off starting_cash would instead make every entry identical no
    # matter how the account had performed.
    result, _ = run_backtest(
        two_winning_round_trips(),
        CROSSOVER,
        BacktestConfig(starting_cash=10_000, fee_bps=0, slippage_bps=0, allocation=0.5),
    )

    buys = result.index[result["trade_signal"] == 1]
    assert len(buys) == 2

    for buy in buys:
        cash_before = result.loc[buy - 1, "cash"]
        # Half of whatever was on hand at that moment went into the position.
        assert result.loc[buy, "cash"] == pytest.approx(cash_before * 0.5)

    # And because the first trip won, the second entry was the bigger one.
    assert result.loc[buys[1], "cash"] > result.loc[buys[0], "cash"]


# --------------------------------------------------------------------------
# Config validation
# --------------------------------------------------------------------------


@pytest.mark.parametrize("starting_cash", [0, -1, -10_000])
def test_non_positive_starting_cash_is_rejected(starting_cash):
    with pytest.raises(ValueError, match="starting_cash"):
        run_backtest(sample_prices(), CROSSOVER, BacktestConfig(starting_cash=starting_cash))


@pytest.mark.parametrize("field", ["fee_bps", "slippage_bps"])
@pytest.mark.parametrize("value", [-1, 1000.01, 20000, float("nan"), float("inf")])
def test_invalid_costs_are_rejected_by_direct_engine_callers(field, value):
    with pytest.raises(ValueError, match=field):
        run_backtest(sample_prices(), CROSSOVER, BacktestConfig(**{field: value}))


@pytest.mark.parametrize("field,value", [
    ("starting_cash", float("inf")), ("starting_cash", float("nan")),
    ("starting_cash", 1e13), ("allocation", float("nan")), ("interval", "5m"),
])
def test_invalid_portfolio_configuration_is_rejected(field, value):
    with pytest.raises(ValueError, match=field):
        run_backtest(sample_prices(), CROSSOVER, BacktestConfig(**{field: value}))


@pytest.mark.parametrize("cost", [0, 100, 1000])
def test_exportable_executions_reconcile_cash_and_realized_pnl(cost):
    result, _ = run_backtest(sample_prices(), CROSSOVER, BacktestConfig(fee_bps=cost, slippage_bps=cost))
    trades = result[result.trade_signal != 0]
    assert trades.trade_signal.tolist() == [1, -1]
    entry_cost = None
    for index, trade in trades.iterrows():
        assert trade.signal_date == result.loc[index - 1, "date"]
        assert trade.signal_date < trade.date
        assert trade.fill_price == pytest.approx(trade.close * (1 + trade.trade_signal * cost / 10000))
        notional = trade.trade_shares * trade.fill_price
        assert trade.fee == pytest.approx(notional * cost / 10000)
        assert trade.cash == pytest.approx(trade.cash_before - trade.trade_signal * notional - trade.fee, abs=1e-9)
        if trade.trade_signal == 1:
            entry_cost = notional + trade.fee
        else:
            assert trade.realized_pnl == pytest.approx(notional - trade.fee - entry_cost)
    assert result.cash.ge(0).all()
    assert result.shares.ge(0).all()


@pytest.mark.parametrize("allocation", [0, -0.5, 1.01, 2])
def test_allocation_outside_its_bounds_is_rejected(allocation):
    with pytest.raises(ValueError, match="allocation"):
        run_backtest(sample_prices(), CROSSOVER, BacktestConfig(allocation=allocation))


def test_allocation_of_exactly_one_is_allowed():
    # The upper bound is inclusive: going all in is a legitimate config.
    result, _ = run_backtest(sample_prices(), CROSSOVER, BacktestConfig(allocation=1.0))

    assert not result.empty


@pytest.mark.parametrize("slippage", [-1, 10_000, 15_000, float("nan")])
def test_invalid_slippage_is_rejected(slippage):
    with pytest.raises(ValueError, match="slippage_bps"):
        run_backtest(sample_prices(), CROSSOVER, BacktestConfig(slippage_bps=slippage))


def test_too_little_data_is_rejected_rather_than_reported_as_flat():
    # Regression test. This used to succeed and report a confident 0.00%
    # return: with fewer bars than the slow window the SMAs are all NaN, the
    # signal is 0 everywhere, and the result was indistinguishable from a
    # strategy that had genuinely been tested and chose not to trade.
    with pytest.raises(ValueError, match="not enough data"):
        run_backtest(
            price_frame([10, 11]),
            StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5),
            BacktestConfig(),
        )


def test_the_warmup_requirement_is_reported_in_the_error():
    # The caller needs to know how much more history to ask for, not just that
    # something was wrong.
    with pytest.raises(ValueError, match="3 bars available, 6 needed"):
        run_backtest(
            price_frame([10, 11, 12]),
            StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5),
            BacktestConfig(),
        )


def test_exactly_enough_data_is_accepted():
    # The boundary is inclusive: slow_window bars to warm the SMA up, plus one
    # for the signal lag. One bar fewer must fail, this many must pass.
    config = StrategyConfig(name="sma_crossover", fast_window=2, slow_window=5)

    result, _ = run_backtest(price_frame([10, 11, 12, 13, 14, 15]), config, BacktestConfig())
    assert len(result) == 6

    with pytest.raises(ValueError, match="not enough data"):
        run_backtest(price_frame([10, 11, 12, 13, 14]), config, BacktestConfig())


@pytest.mark.parametrize(
    "config, required",
    [
        (StrategyConfig(name="sma_crossover", fast_window=2, slow_window=20), 21),
        # RSI is built on close.diff(), so it spends one extra bar.
        (StrategyConfig(name="rsi_mean_reversion", rsi_window=14), 16),
        (StrategyConfig(name="bollinger_breakout", band_window=20), 21),
    ],
)
def test_every_strategy_declares_its_own_warmup(config, required):
    assert warmup_bars(config) == required

    with pytest.raises(ValueError, match="not enough data"):
        run_backtest(price_frame([10.0] * (required - 1)), config, BacktestConfig())


def test_an_empty_frame_is_rejected():
    with pytest.raises(ValueError, match="not enough data"):
        run_backtest(price_frame([]), CROSSOVER, BacktestConfig())


# --------------------------------------------------------------------------
# Open positions and the benchmark
# --------------------------------------------------------------------------


def test_a_position_still_open_at_the_end_is_marked_to_market():
    result, metrics = run_backtest(
        rising_prices(),
        CROSSOVER,
        BacktestConfig(starting_cash=10_000, fee_bps=0, slippage_bps=0),
    )

    last = result.iloc[-1]
    assert last["shares"] > 0, "expected the strategy to still be long"

    # Equity reflects the unrealized position...
    assert last["portfolio_value"] == pytest.approx(last["cash"] + last["shares"] * last["close"])
    assert last["portfolio_value"] > 10_000

    # ...but nothing has been realized, so it is not a completed trade.
    assert metrics["trade_count"] == 0


def test_the_benchmark_starts_from_the_same_cash_as_the_strategy():
    # total_return and benchmark_return are only comparable if both curves
    # begin at the same number.
    result, _ = run_backtest(two_round_trips(), CROSSOVER, BacktestConfig(starting_cash=25_000))

    assert result["benchmark_value"].iloc[0] == pytest.approx(25_000)
    assert result["portfolio_value"].iloc[0] == pytest.approx(25_000)


def test_the_benchmark_tracks_buy_and_hold():
    result, metrics = run_backtest(two_round_trips(), CROSSOVER, BacktestConfig(starting_cash=10_000))

    closes = result["close"]
    expected = closes.iloc[-1] / closes.iloc[warmup_bars(CROSSOVER) - 1] - 1

    assert metrics["benchmark_return"] == pytest.approx(expected)


def test_benchmark_and_sharpe_skip_the_bars_the_strategy_cannot_trade():
    prices = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=40), "close": [10.0 + i for i in range(40)]})
    config = StrategyConfig(name="sma_crossover", fast_window=3, slow_window=10)

    result, metrics = run_backtest(prices, config, BacktestConfig(fee_bps=0, slippage_bps=0))

    first = warmup_bars(config) - 1
    assert (result["benchmark_value"].iloc[: first + 1] == 10_000).all()
    # Same entry bar and no costs, so a fully invested strategy matches buy-and-hold.
    assert metrics["benchmark_return"] == pytest.approx(metrics["total_return"])
    assert metrics["sharpe_ratio"] == pytest.approx(sharpe_ratio(result["strategy_return"].iloc[first:]))


@pytest.mark.parametrize("window, width, tradable", [(5, 2.0, False), (5, 1.7, True), (6, 2.0, True), (2, 1.0, False)])
def test_bollinger_settings_that_can_never_trade_are_refused(window, width, tradable):
    config = StrategyConfig(name="bollinger_breakout", band_window=window, band_std=width)
    if tradable:
        config.validate()
    else:
        with pytest.raises(ValueError, match="never trade"):
            config.validate()
