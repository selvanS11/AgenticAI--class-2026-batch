from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m", "candles_1d"}


def _json_safe_candle_time(value):
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def get_specific_candle(stock_name: str, time_frame: str, target_date: str):
    """Fetch a single candle at an exact timestamp for a stock from TiDB.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.
        target_date: Exact `candle_time` timestamp to match (string, must match DB format).

    Returns:
        A dict with `stock_name`, `time_frame`, and `candle` (OHLCV fields + `candle_time`).
        If no candle exists or inputs are invalid, may return a dict with `message` or `error`.
    """
    if time_frame not in _VALID_TIMEFRAMES:
        return {
            "error": "Invalid time_frame. Must be one of: candles_1m, candles_5m, candles_15m, candles_1d."
        }

    query = (
        f"SELECT candle_time, open_price, high_price, low_price, close_price, volume "
        f"FROM {time_frame} "
        f"WHERE symbol = %s AND candle_time = %s"
    )

    results = execute_select_query(query, (stock_name, target_date))
    if results is None:
        return {"error": "Database query failed."}
    if not results:
        return {
            "message": f"No data found for {stock_name} in {time_frame} at {target_date}."
        }

    candle = results[0]
    candle["candle_time"] = _json_safe_candle_time(candle.get("candle_time"))
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "candle": candle,
    }


def get_candles_in_range(
    stock_name: str, time_frame: str, start_date: str, end_date: str
):
    """Fetch up to 100 candles for a stock between two timestamps (inclusive) from TiDB.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.
        start_date: Start timestamp (string, inclusive; must match DB format).
        end_date: End timestamp (string, inclusive; must match DB format).

    Returns:
        A dict with `stock_name`, `time_frame`, `start_date`, `end_date`, `num_candles`,
        and `candles` (ascending by `candle_time`). If no rows exist or inputs are invalid,
        may return a dict with `message` or `error`.
    """
    if time_frame not in _VALID_TIMEFRAMES:
        return {
            "error": "Invalid time_frame. Must be one of: candles_1m, candles_5m, candles_15m, candles_1d."
        }

    query = (
        f"SELECT candle_time, open_price, high_price, low_price, close_price, volume "
        f"FROM {time_frame} "
        f"WHERE symbol = %s AND candle_time >= %s AND candle_time <= %s "
        f"ORDER BY candle_time ASC "
        f"LIMIT 100"
    )

    results = execute_select_query(query, (stock_name, start_date, end_date))
    if results is None:
        return {"error": "Database query failed."}
    if not results:
        return {
            "message": f"No data found for {stock_name} in {time_frame} between {start_date} and {end_date}."
        }

    df = pd.DataFrame(results)
    if df.empty:
        return {
            "message": f"No data found for {stock_name} in {time_frame} between {start_date} and {end_date}."
        }

    df["candle_time"] = df["candle_time"].apply(_json_safe_candle_time)
    df = df.where(pd.notna(df), None)

    candles = df.to_dict(orient="records")
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "start_date": start_date,
        "end_date": end_date,
        "num_candles": len(candles),
        "candles": candles,
    }
