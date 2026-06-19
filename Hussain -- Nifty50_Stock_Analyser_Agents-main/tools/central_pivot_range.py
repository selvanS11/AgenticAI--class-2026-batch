from DB_management.db_connection import execute_select_query
import pandas as pd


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


def get_cpr(stock_name: str):
    """Calculate Central Pivot Range (CPR) levels from daily candles in TiDB.

    The tool reads recent rows from the `candles_1d` table for `stock_name` and computes CPR
    using the previous trading day's high/low/close.

    Args:
        stock_name: AngelOne-formatted symbol stored in the DB (example: `RELIANCE-EQ`).

    Returns:
        A dict containing `stock_name`, `applied_date`, `pivot`, `top_cpr`, and `bottom_cpr`.
        If data is missing/insufficient, may return a dict with `error` or `message`.
    """
    query = (
        "SELECT high_price, low_price, close_price, candle_time "
        "FROM candles_1d "
        "WHERE symbol = %s "
        "ORDER BY candle_time DESC "
        "LIMIT 5"
    )

    results = execute_select_query(query, (stock_name,))
    if results is None:
        return {"error": "Database query failed."}
    if not results:
        return {"message": f"No daily data found for {stock_name} in candles_1d."}

    df = pd.DataFrame(results)
    if df.empty:
        return {"message": f"No daily data found for {stock_name} in candles_1d."}

    df["high_price"] = pd.to_numeric(df["high_price"], errors="coerce")
    df["low_price"] = pd.to_numeric(df["low_price"], errors="coerce")
    df["close_price"] = pd.to_numeric(df["close_price"], errors="coerce")

    # Reverse to chronological order (oldest -> newest) so df.iloc[-2] is the previous day.
    df = df.iloc[::-1].reset_index(drop=True)

    if len(df) < 2:
        return {"message": f"Not enough daily data to calculate CPR for {stock_name}."}

    previous_day = df.iloc[-2]
    high_price = previous_day.get("high_price")
    low_price = previous_day.get("low_price")
    close_price = previous_day.get("close_price")

    pivot = (high_price + low_price + close_price) / 3
    bottom_cpr = (high_price + low_price) / 2
    top_cpr = (pivot - bottom_cpr) + pivot

    if pd.notna(top_cpr) and pd.notna(bottom_cpr) and top_cpr < bottom_cpr:
        top_cpr, bottom_cpr = bottom_cpr, top_cpr

    applied_date = df.iloc[-1].get("candle_time")

    return {
        "stock_name": stock_name,
        "applied_date": _json_safe_candle_time(applied_date),
        "pivot": _json_safe_number(pivot),
        "top_cpr": _json_safe_number(top_cpr),
        "bottom_cpr": _json_safe_number(bottom_cpr),
    }
