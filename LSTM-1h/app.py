from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import numpy as np
import requests
from tensorflow.keras.models import load_model
import joblib
from ta.momentum import RSIIndicator, StochasticOscillator
from ta.trend import MACD, EMAIndicator
import os

# Load model and scaler
model = load_model('model1/best_model.h5', compile=False)
scaler = joblib.load('model1/btc_scaler.pkl')

# Initialize FastAPI app
# app = FastAPI()
# app = FastAPI(root_path="/")
app = FastAPI(root_path=os.getenv("HF_SPACE_ROOT_PATH", ""))


# Allow CORS for all origins (for frontend access)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # <-- Replace "*" with your frontend domain for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Fetch BTC data
def fetch_btc_data():
    url = "https://min-api.cryptocompare.com/data/v2/histohour"
    params = {'fsym': 'BTC', 'tsym': 'USD', 'limit': 400}
    response = requests.get(url, params=params)
    if response.status_code != 200:
        return pd.DataFrame()
    data = response.json()['Data']['Data']
    df = pd.DataFrame(data)
    df['Open time'] = pd.to_datetime(df['time'], unit='s')
    df.rename(columns={'volumefrom': 'Volume'}, inplace=True)
    df = df[['Open time', 'open', 'high', 'low', 'close', 'Volume']]
    df.columns = ['Open time', 'Open', 'High', 'Low', 'Close', 'Volume']
    return df

# Add technical indicators
def add_indicators(df):
    df['rsi'] = RSIIndicator(close=df['Close']).rsi()
    df['macd'] = MACD(close=df['Close']).macd()
    df['ema'] = EMAIndicator(close=df['Close'], window=14).ema_indicator()
    df['stoch_k'] = StochasticOscillator(high=df['High'], low=df['Low'], close=df['Close']).stoch()
    return df.dropna()

# Predict next close price
def predict_next_close(df):
    features = ['Open', 'High', 'Low', 'Close', 'Volume', 'rsi', 'macd', 'ema', 'stoch_k']
    last_100 = df[features].values[-100:]
    scaled = scaler.transform(last_100)
    X = np.expand_dims(scaled, axis=0)
    pred_scaled = model.predict(X)

    close_idx = features.index('Close')
    dummy = np.zeros((1, scaler.n_features_in_))
    dummy[:, close_idx] = pred_scaled
    predicted_close = scaler.inverse_transform(dummy)[:, close_idx][0]
    return predicted_close

# Generate signal
def generate_signal(predicted, actual, macd, macd_signal, rsi):
    price_change_pct = ((predicted - actual) / actual) * 100
    signal = "HOLD"
    if price_change_pct > 0.5 and macd > macd_signal and rsi < 70:
        signal = "BUY"
    elif price_change_pct < -0.5 and macd < macd_signal and rsi > 25:
        signal = "SELL"
    return signal


@app.get("/")
def root(request: Request):
    return {
        "message": "FastAPI backend is running!",
        "url_path": request.scope.get("root_path")
    }

# API endpoint
@app.get("/predict")
def get_prediction():
    df = fetch_btc_data()
    if df.empty:
        return {"error": "Failed to fetch BTC data"}

    df = add_indicators(df)
    if len(df) < 100:
        return {"error": "Not enough data for prediction"}

    actual_close = df['Close'].iloc[-1]
    predicted_close = predict_next_close(df)
    change_pct = ((predicted_close - actual_close) / actual_close) * 100
    macd = df['macd'].iloc[-1]
    macd_signal = df['macd'].rolling(window=9).mean().iloc[-1]
    rsi = df['rsi'].iloc[-1]
    signal = generate_signal(predicted_close, actual_close, macd, macd_signal, rsi)

    return {
        "actual_close": round(actual_close, 2),
        "predicted_close": round(predicted_close, 2),
        "change_percent": round(change_pct, 2),
        "signal": signal
    }