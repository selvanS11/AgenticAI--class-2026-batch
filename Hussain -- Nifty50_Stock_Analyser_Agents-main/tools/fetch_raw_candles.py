from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m", "candles_1d"}
_MAX_CANDLES = 75


def _json_safe_number(value):
    if pd.isna(value):
        return None
    return float(value)


def _json_safe_candle_time(value):
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def get_raw_candles(stock_name: str, time_frame: str, num_candles: int):
    """Fetch recent raw OHLCV candles for a stock from the TiDB database.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.
        num_candles: Number of most recent candles requested (will be capped for safety).

    Returns:
        A dict with `stock_name`, `time_frame`, `num_candles`, and `candles` (chronological order).
        If inputs are invalid or data is missing, may return a dict with `error` or `message`.
    """
    if time_frame not in _VALID_TIMEFRAMES:
        return {
            "error": "Invalid time_frame. Must be one of: candles_1m, candles_5m, candles_15m, candles_1d."
        }

    try:
        num_candles = int(num_candles)
    except (TypeError, ValueError):
        num_candles = 1

    if num_candles > _MAX_CANDLES:
        num_candles = _MAX_CANDLES
    if num_candles < 1:
        num_candles = 1

    query = (
        f"SELECT candle_time, open_price, high_price, low_price, close_price, volume "
        f"FROM {time_frame} "
        f"WHERE symbol = %s "
        f"ORDER BY candle_time DESC "
        f"LIMIT %s"
    )

    results = execute_select_query(query, (stock_name, num_candles))
    if results is None:
        return {"error": "Database query failed."}
    if not results:
        return {"message": f"No data found for {stock_name} in {time_frame}."}

    df = pd.DataFrame(results)
    if df.empty:
        return {"message": f"No data found for {stock_name} in {time_frame}."}

    # Reverse to chronological order (oldest -> newest) so price action reads forward in time.
    df = df.iloc[::-1].reset_index(drop=True)

    df["candle_time"] = df["candle_time"].apply(_json_safe_candle_time)

    for column in ("open_price", "high_price", "low_price", "close_price", "volume"):
        if column in df.columns:
            df[column] = df[column].apply(_json_safe_number)

    # Ensure no NaN values are returned in the final JSON-like output.
    df = df.where(pd.notna(df), None)

    candles = df.to_dict(orient="records")
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "num_candles": len(candles),
        "candles": candles,
    }
