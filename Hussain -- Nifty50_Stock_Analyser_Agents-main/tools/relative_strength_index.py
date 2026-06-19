from DB_management.db_connection import execute_select_query
import pandas as pd


_VALID_TIMEFRAMES = {"candles_1m", "candles_5m", "candles_15m", "candles_1d"}
_RSI_PERIOD = 14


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


def get_rsi(stock_name: str, time_frame: str):
    """Compute the latest 14-period RSI (Relative Strength Index) from TiDB candle data.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).
        time_frame: Candle table name to query. Must be one of:
            `candles_1m`, `candles_5m`, `candles_15m`, `candles_1d`.

    Returns:
        A dict containing `stock_name`, `time_frame`, `candle_time`, and `rsi_14` (float or None).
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

    # Reverse to chronological order (oldest -> newest) for accurate RSI calculations.
    df = df.iloc[::-1].reset_index(drop=True)

    price_change = df["close_price"].diff()
    gains = price_change.where(price_change > 0, 0.0)
    losses = (-price_change.where(price_change < 0, 0.0)).abs()

    avg_gain = gains.ewm(span=_RSI_PERIOD, adjust=False).mean()
    avg_loss = losses.ewm(span=_RSI_PERIOD, adjust=False).mean()

    relative_strength = avg_gain / avg_loss
    df[f"rsi_{_RSI_PERIOD}"] = 100 - (100 / (1 + relative_strength))

    latest = df.iloc[-1]
    return {
        "stock_name": stock_name,
        "time_frame": time_frame,
        "candle_time": _json_safe_candle_time(latest.get("candle_time")),
        f"rsi_{_RSI_PERIOD}": _json_safe_number(latest.get(f"rsi_{_RSI_PERIOD}")),
    }
