from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_INTRADAY_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m"}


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


def get_vwap(stock_name: str, time_frame: str):
    """Compute intraday VWAP (Volume-Weighted Average Price) from TiDB candle data.

    Note: VWAP is only meaningful for intraday tables (`candles_1m`, `candles_5m`, `candles_15m`).
    If `time_frame` is `candles_1d`, the tool returns a friendly message instead of a VWAP value.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Intraday candle table name. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m` (or `candles_1d` to receive a message).

    Returns:
        A dict with `stock_name`, `time_frame`, `candle_time`, and `vwap` (float or None),
        or a dict with `error`/`message` for invalid inputs or missing data.
    """
    if time_frame == "candles_1d":
        return {
            "stock_name": stock_name,
            "time_frame": time_frame,
            "message": "VWAP is not applicable for daily timeframes.",
        }

    if time_frame not in _VALID_INTRADAY_TIMEFRAMES:
        return {
            "error": "Invalid time_frame. Must be one of: candles_1m, candles_5m, candles_15m."
        }

    query = (
        f"SELECT high_price, low_price, close_price, volume, candle_time "
        f"FROM {time_frame} "
        f"WHERE symbol = %s "
        f"ORDER BY candle_time DESC "
        f"LIMIT 400"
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
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")

    # Reverse to chronological order (oldest -> newest) for accurate VWAP calculations.
    df = df.iloc[::-1].reset_index(drop=True)

    df["candle_time"] = pd.to_datetime(df["candle_time"], errors="coerce")

    typical_price = (df["high_price"] + df["low_price"] + df["close_price"]) / 3
    tp_times_volume = typical_price * df["volume"]

    date_key = df["candle_time"].dt.date
    cumulative_tp_volume = tp_times_volume.groupby(date_key).cumsum()
    cumulative_volume = df["volume"].groupby(date_key).cumsum()

    df["vwap"] = cumulative_tp_volume / cumulative_volume

    latest = df.iloc[-1]
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "candle_time": _json_safe_candle_time(latest.get("candle_time")),
        "vwap": _json_safe_number(latest.get("vwap")),
    }
