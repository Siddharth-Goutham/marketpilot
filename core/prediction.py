from pathlib import Path
import numpy as np
import pandas as pd
import xgboost as xgb
import yfinance as yf
from datetime import datetime, time, timedelta, timezone

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "stock_prediction_model_regg.json"
model = xgb.Booster()
model.load_model(MODEL_PATH)
model.set_param({"device": "cpu"})

WINDOW_SIZE = 50


def _build_600_features(df_2: pd.DataFrame) -> np.ndarray:
    df_2 = df_2.drop(columns=["Dividends", "Stock Splits"], errors="ignore").copy()

    eps = 1e-6
    prev_close = df_2["Close"].shift(1)
    hl_range = df_2["High"] - df_2["Low"]
    body_top = np.maximum(df_2["Open"], df_2["Close"])
    body_bottom = np.minimum(df_2["Open"], df_2["Close"])

    df_2["log_ret_1d"] = np.log(df_2["Close"] / prev_close).astype(np.float32)
    df_2["log_ret_5d"] = np.log(df_2["Close"] / df_2["Close"].shift(5)).astype(np.float32)
    df_2["log_ret_20d"] = np.log(df_2["Close"] / df_2["Close"].shift(20)).astype(np.float32)
    df_2["overnight_gap"] = ((df_2["Open"] - prev_close) / (prev_close + eps)).astype(np.float32)
    df_2["body_ratio"] = ((df_2["Close"] - df_2["Open"]) / (hl_range + eps)).astype(np.float32)
    df_2["upper_wick"] = ((df_2["High"] - body_top) / (hl_range + eps)).astype(np.float32)
    df_2["lower_wick"] = ((body_bottom - df_2["Low"]) / (hl_range + eps)).astype(np.float32)

    df_2 = df_2.dropna()
    if len(df_2) < WINDOW_SIZE:
        raise ValueError(f"Not enough data: need {WINDOW_SIZE} rows, got {len(df_2)}")

    df_2 = df_2.iloc[-WINDOW_SIZE:].copy()

    oldest_close = df_2["Close"].iloc[0]
    for c in ["Open", "High", "Low", "Close"]:
        df_2[c] = (df_2[c] / oldest_close) - 1

    mean_volume = np.mean(df_2["Volume"])
    df_2["Volume"] = df_2["Volume"] / mean_volume

    numpy_df = df_2.to_numpy(dtype=np.float32)
    return np.reshape(numpy_df, (1, 600))


def _mean_high_low_pct(df: pd.DataFrame, period: int = 14) -> tuple[float, float]:
    prev_close = df["Close"].shift(1)
    high_pct = ((df["High"] - prev_close) / prev_close).dropna()
    low_pct = ((df["Low"] - prev_close) / prev_close).dropna()

    mean_high = float(high_pct.ewm(span=period, adjust=False).mean().iloc[-1])
    mean_low = float(low_pct.ewm(span=period, adjust=False).mean().iloc[-1])

    mean_high = max(mean_high, 0.0)
    mean_low = min(mean_low, 0.0)
    return mean_high, mean_low


def _fallback_prediction(df_model: pd.DataFrame, symbol: str, prediction_for: str, today_live) -> dict:
    latest_close = float(df_model["Close"].iloc[-1])

    if len(df_model) >= 2:
        mean_high_pct, mean_low_pct = _mean_high_low_pct(df_model, period=min(14, len(df_model) - 1))
        pred_high = latest_close * (1.0 + mean_high_pct)
        pred_low = latest_close * (1.0 + mean_low_pct)
    else:
        pred_high = max(float(df_model["High"].iloc[-1]), latest_close * 1.015)
        pred_low = min(float(df_model["Low"].iloc[-1]), latest_close * 0.985)

    if today_live is not None:
        pred_high = max(pred_high, float(today_live["High"]))
        pred_low = min(pred_low, float(today_live["Low"]))

    return {
        "ticker": symbol,
        "model_used": "volatility_fallback",
        "prediction_for": prediction_for,
        "as_of_date": df_model.index[-1].strftime("%Y-%m-%d"),
        "latest_close": round(latest_close, 2),
        "predicted_close": round(latest_close, 2),
        "range": (round(pred_low, 2), round(pred_high, 2)),
        "predicted_high": round(pred_high, 2),
        "predicted_low": round(pred_low, 2),
    }


IST = timezone(timedelta(hours=5, minutes=30))


def predict_ticker(ticker: str) -> dict:
    symbol = ticker.strip().upper()
    if not symbol.endswith(".NS"):
        symbol = f"{symbol}.NS"

    df = yf.Ticker(symbol).history(period="6mo").dropna(subset=["Close"])
    if df.empty:
        raise ValueError(f"No data found for {symbol}")

    now_ist = datetime.now(IST)
    is_live_session = (
        now_ist.time() < time(15, 45)
        and df.index[-1].date() == now_ist.date()
        and len(df) > 1
    )

    if is_live_session:
        today_live = df.iloc[-1]
        df_model = df.iloc[:-1]
        prediction_for = "TODAY (LIVE)"
    else:
        today_live = None
        df_model = df
        prediction_for = "NEXT_TRADING_DAY"

    latest_close = float(df_model["Close"].iloc[-1])

    try:
        X_live = _build_600_features(df_model)
    except ValueError:
        return _fallback_prediction(df_model, symbol, prediction_for, today_live)

    dmatrix = xgb.DMatrix(X_live)
    pred_return = float(model.predict(dmatrix)[0])
    predicted_close = latest_close * (1.0 + pred_return)

    mean_high_pct, mean_low_pct = _mean_high_low_pct(df_model, period=14)
    pred_high = predicted_close * (1.0 + mean_high_pct)
    pred_low = predicted_close * (1.0 + mean_low_pct)

    if today_live is not None:
        pred_high = max(pred_high, float(today_live["High"]))
        pred_low = min(pred_low, float(today_live["Low"]))

    return {
        "ticker": symbol,
        "model_used": "xgboost_600",
        "prediction_for": prediction_for,
        "as_of_date": df_model.index[-1].strftime("%Y-%m-%d"),
        "latest_close": round(latest_close, 2),
        "predicted_close": round(predicted_close, 2),
        "range": (round(pred_low, 2), round(pred_high, 2)),
        "predicted_high": round(pred_high, 2),
        "predicted_low": round(pred_low, 2),
    }


if __name__ == "__main__":
    print(predict_ticker("INFY"))