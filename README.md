# Daily Stock Screener

Python-приложение для ежедневного скрининга акций:

- загружает котировки через `yfinance`;
- считает RSI и 200-day moving average через `pandas`/`numpy`;
- проверяет рост прибыли или выручки год к году через фундаментальные данные `yfinance`;
- ищет сигналы вида `RSI < 30`, `Close > MA200`, `earnings growth > 15%`;
- делает простую проверку стратегии через `vectorbt` и `backtrader`;
- сохраняет результаты в CSV.

## Установка

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Конфигурация

Скопируйте пример и отредактируйте список тикеров:

```bash
cp config.example.json config.json
```

Основные параметры:

- `tickers`: список тикеров;
- `period`: период загрузки котировок, например `2y`, `5y`;
- `interval`: интервал, например `1d`;
- `daily_run_time`: время ежедневного запуска в формате `HH:MM`;
- `filters.rsi_max`: порог RSI;
- `filters.price_above_ma_days`: период MA;
- `filters.earnings_growth_min`: минимальный рост прибыли или выручки, где `0.15` означает 15%.

## Запуск

Один запуск:

```bash
python screener.py --config config.json --once
```

Ежедневный режим:

```bash
python screener.py --config config.json --daemon
```

Результаты появятся в папке `output`:

- `output/signals.csv`: все тикеры и рассчитанные поля;
- `output/active_signals.csv`: только активные сигналы;
- `output/quotes/*.csv`: котировки и индикаторы по каждому тикеру.

## Пример сигнала

Акция считается активным сигналом, если одновременно выполнены условия:

```text
RSI_14 < 30
Close > MA_200
earnings_growth_yoy > 0.15
```

Фундаментальные данные у разных эмитентов могут быть неполными. Если `yfinance` не возвращает прибыль, приложение пробует выручку; если данных недостаточно, фундаментальный фильтр не проходит.

## Простой скринер S&P 500

Отдельный простой скрипт проходит по компаниям S&P 500 и последовательно фильтрует:

```text
RSI < 35
Close > MA200
earnings growth > 15%
```

Запуск:

```bash
python sp500_simple_screener.py
```

Скрипт также показывает, сколько компаний осталось после каждого этапа:

```text
S&P 500 companies
After RSI
After MA
After earnings growth
```

Пороговые значения можно менять:

```bash
python sp500_simple_screener.py --rsi 35 --growth 0.20
```

Более мягкий фильтр по MA200, если цена может быть немного ниже средней:

```bash
python sp500_simple_screener.py --ma-buffer 0.95
```

Режим глубокого отката:

```bash
python sp500_simple_screener.py --mode deep-discount
```

В нем по умолчанию используются:

```text
RSI < 30
Close > MA200 * 0.90
earnings growth > 15%
```

Если нужен более короткий трендовый фильтр:

```bash
python sp500_simple_screener.py --ma-days 50
```
