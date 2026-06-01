from __future__ import annotations

import argparse
from io import StringIO
from typing import Optional, cast

import numpy as np
import pandas as pd
import requests
import yfinance as yf


SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def yahoo_symbol(symbol: str) -> str:
    return symbol.replace(".", "-")


def get_sp500_companies() -> pd.DataFrame:
    response = requests.get(
        SP500_URL,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    response.raise_for_status()

    table = cast(pd.DataFrame, pd.read_html(StringIO(response.text))[0])
    companies = pd.DataFrame(
        {
            "Symbol": table["Symbol"].astype(str),
            "Security": table["Security"].astype(str),
        }
    )
    companies["Ticker"] = companies["Symbol"].apply(yahoo_symbol)
    return companies


def calculate_rsi(close: pd.Series, days: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(alpha=1 / days, min_periods=days, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / days, min_periods=days, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def download_prices(tickers: list[str], period: str) -> pd.DataFrame:
    data = yf.download(
        tickers,
        period=period,
        interval="1d",
        auto_adjust=True,
        group_by="ticker",
        threads=True,
        progress=False,
    )
    if data is None or data.empty:
        raise ValueError("No price data returned from yfinance")
    return data


def close_prices_for(data: pd.DataFrame, ticker: str) -> Optional[pd.Series]:
    if isinstance(data.columns, pd.MultiIndex):
        if ticker not in data.columns.get_level_values(0):
            return None
        close = data[ticker]["Close"]
    else:
        close = data["Close"]

    close = close.dropna()
    if close.empty:
        return None
    return close


def earnings_growth(ticker: str) -> Optional[float]:
    financials = yf.Ticker(ticker).quarterly_income_stmt
    if financials is None or financials.empty:
        return None

    row_name = "Net Income"
    if row_name not in financials.index or financials.shape[1] < 5:
        return None

    current = pd.to_numeric(financials.loc[row_name].iloc[0], errors="coerce")
    year_ago = pd.to_numeric(financials.loc[row_name].iloc[4], errors="coerce")
    if pd.isna(current) or pd.isna(year_ago) or year_ago == 0:
        return None

    return float((current - year_ago) / abs(year_ago))


def find_companies(
    rsi_limit: float,
    growth_limit: float,
    ma_days: int,
    ma_buffer: float,
    period: str,
    limit: Optional[int],
) -> tuple[pd.DataFrame, dict[str, int]]:
    companies = get_sp500_companies()
    if limit:
        companies = companies.head(limit)

    tickers = companies["Ticker"].tolist()
    prices = download_prices(tickers, period)

    after_rsi = []
    for row in companies.itertuples(index=False):
        close = close_prices_for(prices, row.Ticker)
        if close is None or len(close) < ma_days:
            continue

        rsi = calculate_rsi(close).iloc[-1]
        if pd.notna(rsi) and rsi < rsi_limit:
            ma = close.rolling(ma_days).mean().iloc[-1]
            after_rsi.append(
                {
                    "ticker": row.Ticker,
                    "company": row.Security,
                    "close": float(close.iloc[-1]),
                    "rsi": float(rsi),
                    f"ma{ma_days}": float(ma),
                }
            )

    ma_column = f"ma{ma_days}"
    after_ma200 = [
        company for company in after_rsi if company["close"] > company[ma_column] * ma_buffer
    ]

    matches = []
    for company in after_ma200:
        growth = earnings_growth(company["ticker"])
        if growth is not None and growth > growth_limit:
            company["earnings_growth"] = growth
            matches.append(company)

    stats = {
        "sp500_companies": len(companies),
        "after_rsi": len(after_rsi),
        "after_ma": len(after_ma200),
        "after_growth": len(matches),
    }
    return pd.DataFrame(matches), stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Simple S&P 500 stock screener")
    parser.add_argument(
        "--mode",
        choices=["conservative", "deep-discount"],
        default="conservative",
        help="Preset filter mode",
    )
    parser.add_argument("--rsi", type=float, help="RSI threshold")
    parser.add_argument("--growth", type=float, default=0.15, help="Earnings growth threshold")
    parser.add_argument("--ma-days", type=int, default=200, help="Moving average period")
    parser.add_argument("--ma-buffer", type=float, help="MA filter buffer, for example 0.95")
    parser.add_argument("--period", default="2y", help="Price history period")
    parser.add_argument("--limit", type=int, help="Use only first N companies, handy for testing")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.mode == "deep-discount":
        rsi_limit = args.rsi if args.rsi is not None else 30
        ma_buffer = args.ma_buffer if args.ma_buffer is not None else 0.90
    else:
        rsi_limit = args.rsi if args.rsi is not None else 35
        ma_buffer = args.ma_buffer if args.ma_buffer is not None else 1.00

    result, stats = find_companies(
        rsi_limit=rsi_limit,
        growth_limit=args.growth,
        ma_days=args.ma_days,
        ma_buffer=ma_buffer,
        period=args.period,
        limit=args.limit,
    )

    print(f"Mode: {args.mode}")
    print(f"Filters: RSI < {rsi_limit}, Close > MA{args.ma_days} * {ma_buffer}, earnings growth > {args.growth:.0%}")
    print(f"S&P 500 companies: {stats['sp500_companies']}")
    print(f"After RSI: {stats['after_rsi']}")
    print(f"After MA: {stats['after_ma']}")
    print(f"After earnings growth: {stats['after_growth']}")
    print()

    if result.empty:
        print("No companies matched all filters.")
        return

    result = result.sort_values("rsi")
    for column in ("close", "rsi", f"ma{args.ma_days}"):
        result[column] = result[column].map(lambda value: f"{value:.2f}")
    result["earnings_growth"] = result["earnings_growth"].map(lambda value: f"{value:.2%}")
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
