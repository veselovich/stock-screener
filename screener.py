from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import backtrader as bt
import numpy as np
import pandas as pd
import vectorbt as vbt
import yfinance as yf


DEFAULT_CONFIG = {
    "tickers": ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN"],
    "period": "2y",
    "interval": "1d",
    "daily_run_time": "18:30",
    "output_dir": "output",
    "filters": {
        "rsi_max": 30,
        "price_above_ma_days": 200,
        "earnings_growth_min": 0.15,
    },
}


@dataclass(frozen=True)
class ScreenerConfig:
    tickers: list[str]
    period: str
    interval: str
    daily_run_time: str
    output_dir: Path
    rsi_max: float
    price_above_ma_days: int
    earnings_growth_min: float


class MovingAverageStrategy(bt.Strategy):
    params = (("fast", 20), ("slow", 200))

    def __init__(self) -> None:
        self.fast_ma = bt.indicators.SimpleMovingAverage(self.data.close, period=self.p.fast)
        self.slow_ma = bt.indicators.SimpleMovingAverage(self.data.close, period=self.p.slow)
        self.cross = bt.indicators.CrossOver(self.fast_ma, self.slow_ma)

    def next(self) -> None:
        if not self.position and self.cross > 0:
            self.buy()
        elif self.position and self.cross < 0:
            self.close()


def load_config(path: Optional[Path]) -> ScreenerConfig:
    raw = DEFAULT_CONFIG.copy()
    raw["filters"] = DEFAULT_CONFIG["filters"].copy()

    if path:
        with path.open("r", encoding="utf-8") as handle:
            user_config = json.load(handle)
        raw.update({key: value for key, value in user_config.items() if key != "filters"})
        raw["filters"].update(user_config.get("filters", {}))

    filters = raw["filters"]
    return ScreenerConfig(
        tickers=[ticker.upper() for ticker in raw["tickers"]],
        period=raw["period"],
        interval=raw["interval"],
        daily_run_time=raw["daily_run_time"],
        output_dir=Path(raw["output_dir"]),
        rsi_max=float(filters["rsi_max"]),
        price_above_ma_days=int(filters["price_above_ma_days"]),
        earnings_growth_min=float(filters["earnings_growth_min"]),
    )


def calculate_rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def download_quotes(ticker: str, period: str, interval: str) -> pd.DataFrame:
    data = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=False,
    )

    if data.empty:
        raise ValueError(f"No market data returned for {ticker}")

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    return data.rename(columns=str.title).dropna(subset=["Close"])


def add_indicators(data: pd.DataFrame, ma_days: int) -> pd.DataFrame:
    enriched = data.copy()
    enriched["RSI_14"] = calculate_rsi(enriched["Close"])
    enriched[f"MA_{ma_days}"] = enriched["Close"].rolling(ma_days).mean()
    enriched["Daily_Return"] = enriched["Close"].pct_change()
    return enriched


def earnings_growth(ticker: str) -> Optional[float]:
    financials = yf.Ticker(ticker).quarterly_income_stmt
    if financials is None or financials.empty:
        return None

    revenue_row = next(
        (row for row in ("Net Income", "Total Revenue") if row in financials.index),
        None,
    )
    if revenue_row is None or financials.shape[1] < 5:
        return None

    current = pd.to_numeric(financials.loc[revenue_row].iloc[0], errors="coerce")
    year_ago = pd.to_numeric(financials.loc[revenue_row].iloc[4], errors="coerce")
    if pd.isna(current) or pd.isna(year_ago) or year_ago == 0:
        return None

    return float((current - year_ago) / abs(year_ago))


def vectorbt_backtest(data: pd.DataFrame, ma_days: int) -> dict[str, Optional[float]]:
    close = data["Close"].dropna()
    ma = close.rolling(ma_days).mean()
    entries = close > ma
    exits = close < ma

    if close.empty or entries.sum() == 0:
        return {"total_return": None, "max_drawdown": None}

    portfolio = vbt.Portfolio.from_signals(close, entries, exits, freq="1D")
    return {
        "total_return": float(portfolio.total_return()),
        "max_drawdown": float(portfolio.max_drawdown()),
    }


def backtrader_backtest(data: pd.DataFrame) -> Optional[float]:
    if len(data) < 220:
        return None

    cerebro = bt.Cerebro()
    cerebro.broker.setcash(10_000.0)
    feed = bt.feeds.PandasData(dataname=data)
    cerebro.adddata(feed)
    cerebro.addstrategy(MovingAverageStrategy)
    cerebro.run()
    return float(cerebro.broker.getvalue())


def evaluate_ticker(ticker: str, config: ScreenerConfig) -> tuple[pd.DataFrame, dict[str, Any]]:
    data = download_quotes(ticker, config.period, config.interval)
    data = add_indicators(data, config.price_above_ma_days)

    latest = data.iloc[-1]
    ma_column = f"MA_{config.price_above_ma_days}"
    growth = earnings_growth(ticker)
    vbt_stats = vectorbt_backtest(data, config.price_above_ma_days)
    bt_final_value = backtrader_backtest(data)

    rsi_signal = bool(latest["RSI_14"] < config.rsi_max)
    price_signal = bool(latest["Close"] > latest[ma_column])
    earnings_signal = growth is not None and growth > config.earnings_growth_min

    signal = {
        "ticker": ticker,
        "date": data.index[-1].date().isoformat(),
        "close": float(latest["Close"]),
        "rsi_14": float(latest["RSI_14"]) if pd.notna(latest["RSI_14"]) else None,
        ma_column.lower(): float(latest[ma_column]) if pd.notna(latest[ma_column]) else None,
        "earnings_growth_yoy": growth,
        "rsi_below_threshold": rsi_signal,
        "price_above_ma": price_signal,
        "earnings_growth_above_threshold": earnings_signal,
        "signal": rsi_signal and price_signal and earnings_signal,
        "vectorbt_total_return": vbt_stats["total_return"],
        "vectorbt_max_drawdown": vbt_stats["max_drawdown"],
        "backtrader_final_value": bt_final_value,
    }
    return data, signal


def run_once(config: ScreenerConfig) -> pd.DataFrame:
    config.output_dir.mkdir(parents=True, exist_ok=True)
    quotes_dir = config.output_dir / "quotes"
    quotes_dir.mkdir(parents=True, exist_ok=True)

    signals: list[dict[str, Any]] = []
    for ticker in config.tickers:
        try:
            logging.info("Processing %s", ticker)
            data, signal = evaluate_ticker(ticker, config)
            data.to_csv(quotes_dir / f"{ticker}.csv")
            signals.append(signal)
        except Exception as exc:
            logging.exception("Failed to process %s: %s", ticker, exc)
            signals.append({"ticker": ticker, "error": str(exc), "signal": False})

    result = pd.DataFrame(signals)
    result.to_csv(config.output_dir / "signals.csv", index=False)
    result[result.get("signal", False) == True].to_csv(  # noqa: E712
        config.output_dir / "active_signals.csv",
        index=False,
    )
    return result


def seconds_until(run_time: str) -> float:
    hour, minute = [int(part) for part in run_time.split(":", maxsplit=1)]
    now = datetime.now()
    next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if next_run <= now:
        next_run += timedelta(days=1)
    return (next_run - now).total_seconds()


def run_daily(config: ScreenerConfig) -> None:
    logging.info("Daily mode enabled. Run time: %s", config.daily_run_time)
    while True:
        sleep_for = seconds_until(config.daily_run_time)
        logging.info("Sleeping %.0f seconds until next run", sleep_for)
        time.sleep(sleep_for)
        run_once(config)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Daily stock screener")
    parser.add_argument("--config", type=Path, help="Path to JSON config")
    parser.add_argument("--once", action="store_true", help="Run immediately and exit")
    parser.add_argument("--daemon", action="store_true", help="Run every day at daily_run_time")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    config = load_config(args.config)

    if args.daemon:
        run_daily(config)
    else:
        result = run_once(config)
        print(result.to_string(index=False))


if __name__ == "__main__":
    main()
