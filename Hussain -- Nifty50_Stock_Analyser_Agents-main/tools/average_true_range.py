from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m", "candles_1d"}
_ATR_PERIOD = 14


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


def get_atr(stock_name: str, time_frame: str):
    """Calculate the latest 14-period ATR (Average True Range) from TiDB candle data.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.

    Returns:
        A dict containing `stock_name`, `time_frame`, `candle_time`, and `atr_14` (float or None).
        If inputs are invalid or data is missing, may return a dict with `error` or `message`.
    """
    if time_frame not in _VALID_TIMEFRAMES:
        return {
            "error": "Invalid time_frame. Must be one of: candles_1m, candles_5m, candles_15m, candles_1d."
        }

    query = (
        f"SELECT high_price, low_price, close_price, candle_time "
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

    df["high_price"] = pd.to_numeric(df["high_price"], errors="coerce")
    df["low_price"] = pd.to_numeric(df["low_price"], errors="coerce")
    df["close_price"] = pd.to_numeric(df["close_price"], errors="coerce")

    # Reverse to chronological order (oldest -> newest) for accurate ATR calculations.
    df = df.iloc[::-1].reset_index(drop=True)

    previous_close = df["close_price"].shift(1)
    range_high_low = df["high_price"] - df["low_price"]
    range_high_prev_close = (df["high_price"] - previous_close).abs()
    range_low_prev_close = (df["low_price"] - previous_close).abs()

    df["true_range"] = pd.concat(
        [range_high_low, range_high_prev_close, range_low_prev_close], axis=1
    ).max(axis=1)

    df[f"atr_{_ATR_PERIOD}"] = df["true_range"].ewm(
        span=_ATR_PERIOD, adjust=False
    ).mean()

    latest = df.iloc[-1]
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "candle_time": _json_safe_candle_time(latest.get("candle_time")),
        f"atr_{_ATR_PERIOD}": _json_safe_number(latest.get(f"atr_{_ATR_PERIOD}")),
    }
