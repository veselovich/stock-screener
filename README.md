# Stock Screener

A simple Python stock screener for S&P 500 companies.

The script filters companies step by step:

```text
S&P 500 companies
-> RSI filter
-> moving average filter
-> earnings growth filter
-> print matching companies
```

By default, the conservative mode looks for companies with:

```text
RSI < 35
Close > MA200
Earnings growth > 15%
```

## Features

- Loads the current S&P 500 company list from Wikipedia.
- Downloads daily price data with `yfinance`.
- Calculates RSI using `pandas` and `numpy`.
- Calculates a moving average filter, `MA200` by default.
- Checks quarterly net income growth year over year.
- Prints how many companies remain after each filter.
- Prints final report values with two decimal places.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

Run the default conservative screener:

```bash
python sp500_simple_screener.py
```

Run a quick test on the first 20 S&P 500 companies:

```bash
python sp500_simple_screener.py --limit 20
```

## Filter Modes

### Conservative

This is the default mode:

```bash
python sp500_simple_screener.py --mode conservative
```

Default filters:

```text
RSI < 35
Close > MA200
Earnings growth > 15%
```

### Deep Discount

This mode looks for a deeper pullback while allowing the price to be below MA200:

```bash
python sp500_simple_screener.py --mode deep-discount
```

Default filters:

```text
RSI < 30
Close > MA200 * 0.90
Earnings growth > 15%
```

## Custom Filters

Change the RSI threshold:

```bash
python sp500_simple_screener.py --rsi 40
```

Change the earnings growth threshold:

```bash
python sp500_simple_screener.py --growth 0.20
```

Use a softer MA200 filter:

```bash
python sp500_simple_screener.py --ma-buffer 0.95
```

Use a shorter moving average:

```bash
python sp500_simple_screener.py --ma-days 50
```

Combine filters:

```bash
python sp500_simple_screener.py --rsi 35 --ma-buffer 0.95 --growth 0.20
```

## Example Output

```text
Mode: conservative
Filters: RSI < 35, Close > MA200 * 1.0, earnings growth > 15%
S&P 500 companies: 20
After RSI: 2
After MA: 1
After earnings growth: 1

ticker      company  close   rsi  ma200 earnings_growth
   APD Air Products 278.89 30.91 272.20         141.05%
```

## Notes

The earnings growth filter uses quarterly `Net Income` from `yfinance` and compares the latest quarter with the same quarter one year earlier.

Some companies may have missing or incomplete financial data. Those companies are skipped at the earnings growth stage.

This project is for research and education only. It is not financial advice.
