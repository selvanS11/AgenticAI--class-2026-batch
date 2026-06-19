from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m", "candles_1d"}
_FAST_PERIOD = 12
_SLOW_PERIOD = 26
_SIGNAL_PERIOD = 9


def _json_safe_number(value):
    if pd.isna(value):
        return None
    return float(round(float(value), 2))


def _json_safe_candle_time(value):
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def get_macd(stock_name: str, time_frame: str):
    """Compute MACD (12, 26, 9) from TiDB candle close prices.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.

    Returns:
        A dict with `stock_name`, `time_frame`, `candle_time`, plus `macd_line`, `signal_line`,
        and `macd_histogram` (floats or None). If inputs are invalid or data is missing,
        may return a dict with `error` or `message`.
    """
    if time_frame not in _VALID_TIMEFRAMES:
        return {
            "error": "Invalid time_frame. Must be one of: candles_1m, candles_5m, candles_15m, candles_1d."
        }

    query = (
        f"SELECT close_price, candle_time "
        f"FROM {time_frame} "
        f"WHERE symbol = %s "
        f"ORDER BY candle_time DESC "
        f"LIMIT 200"
    )

    results = execute_select_query(query, (stock_name,))
    if results is None:
        return {"error": "Database query failed."}
    if not results:
        return {"message": f"No data found for {stock_name} in {time_frame}."}

    df = pd.DataFrame(results)
    if df.empty:
        return {"message": f"No data found for {stock_name} in {time_frame}."}

    df["close_price"] = pd.to_numeric(df["close_price"], errors="coerce")

    # Reverse to chronological order (oldest -> newest) for accurate MACD calculations.
    df = df.iloc[::-1].reset_index(drop=True)

    fast_ema = df["close_price"].ewm(span=_FAST_PERIOD, adjust=False).mean()
    slow_ema = df["close_price"].ewm(span=_SLOW_PERIOD, adjust=False).mean()

    df["macd_line"] = fast_ema - slow_ema
    df["signal_line"] = df["macd_line"].ewm(span=_SIGNAL_PERIOD, adjust=False).mean()
    df["macd_histogram"] = df["macd_line"] - df["signal_line"]

    latest = df.iloc[-1]
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "candle_time": _json_safe_candle_time(latest.get("candle_time")),
        "macd_line": _json_safe_number(latest.get("macd_line")),
        "signal_line": _json_safe_number(latest.get("signal_line")),
        "macd_histogram": _json_safe_number(latest.get("macd_histogram")),
    }
