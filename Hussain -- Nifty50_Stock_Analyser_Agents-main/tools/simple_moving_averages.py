from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m", "candles_1d"}
_SMA_PERIODS = (3, 5, 10, 20, 50, 100, 200)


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


def get_smas(stock_name: str, time_frame: str):
    """Compute multiple SMAs (3, 5, 10, 20, 50, 100, 200) from TiDB candle close prices.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.

    Returns:
        A dict with `stock_name`, `time_frame`, `candle_time`, and SMA keys like `sma_20`.
        If inputs are invalid or data is missing, may return a dict with `error` or `message`.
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

    # Reverse to chronological order (oldest -> newest) for accurate rolling calculations.
    df = df.iloc[::-1].reset_index(drop=True)

    for period in _SMA_PERIODS:
        df[f"sma_{period}"] = df["close_price"].rolling(window=period).mean()

    latest = df.iloc[-1]
    output = {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "candle_time": _json_safe_candle_time(latest.get("candle_time")),
    }

    for period in _SMA_PERIODS:
        output[f"sma_{period}"] = _json_safe_number(latest.get(f"sma_{period}"))

    return output
