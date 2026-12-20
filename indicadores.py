import yfinance as yf
import pandas as pd
import numpy as np

# Lista de acciones a monitorear
TICKERS = ["NVDA", "TSLA", "AMD", "MSFT", "PLTR"]

def obtener_datos(ticker, periodo="5d", intervalo="5m"):
    df = yf.download(ticker, period=periodo, interval=intervalo, progress=False)
    if df.empty:
        return df

    # Si yfinance devuelve columnas con doble nivel (MultiIndex), las simplificamos
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.copy()
    return df

def calcular_indicadores(df):
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]

    # 1. SMA 20 y SMA 50
    df["SMA_20"] = close.rolling(window=20).mean()
    df["SMA_50"] = close.rolling(window=50).mean()

    # 2. RSI (14 períodos) con suavizado de Wilder (estándar en TradingView)
    delta = close.diff()
    ganancia = delta.clip(lower=0)
    perdida = -delta.clip(upper=0)
    avg_ganancia = ganancia.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
    avg_perdida = perdida.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
    rs = avg_ganancia / avg_perdida.replace(0, np.nan)
    df["RSI_14"] = 100 - (100 / (1 + rs))

    # 3. MACD (12, 26, 9)
    ema_12 = close.ewm(span=12, adjust=False).mean()
    ema_26 = close.ewm(span=26, adjust=False).mean()
    df["MACD"] = ema_12 - ema_26
    df["MACD_Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["MACD_Hist"] = df["MACD"] - df["MACD_Signal"]

    # 4. VWAP intradía (se reinicia cada día de sesión)
    precio_tipico = (high + low + close) / 3
    fecha_sesion = df.index.date
    pv = precio_tipico * volume
    df["VWAP"] = pv.groupby(fecha_sesion).cumsum() / volume.groupby(fecha_sesion).cumsum().replace(0, np.nan)

    # 5. ATR (14 períodos)
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df["ATR_14"] = tr.ewm(alpha=1/14, min_periods=14, adjust=False).mean()

    # 6. Volumen promedio (20 velas) y ratio de volumen relativo
    df["Vol_Prom_20"] = volume.rolling(window=20).mean()
    df["Vol_Relativo"] = volume / df["Vol_Prom_20"].replace(0, np.nan)

    return df

if __name__ == "__main__":
    print("Calculando indicadores técnicos (velas de 5 minutos)...\n")

    for ticker in TICKERS:
        df = obtener_datos(ticker, periodo="5d", intervalo="5m")
        if df.empty or len(df) < 50:
            print(f"{ticker}: Datos insuficientes para calcular indicadores.")
            continue

        df = calcular_indicadores(df)
        u = df.iloc[-1]  # Última vela disponible
        fecha_hora = df.index[-1]

        print(f"=== {ticker} | Último dato: {fecha_hora} ===")
        print(f"  Precio Cierre : US${u['Close']:.2f} | VWAP: US${u['VWAP']:.2f}")
        print(f"  SMA 20        : US${u['SMA_20']:.2f} | SMA 50: US${u['SMA_50']:.2f}")
        print(f"  RSI (14)      : {u['RSI_14']:.2f}")
        print(f"  MACD (12,26,9): {u['MACD']:.3f} | Señal: {u['MACD_Signal']:.3f} | Hist: {u['MACD_Hist']:.3f}")
        print(f"  ATR (14)      : US${u['ATR_14']:.2f}")
        print(f"  Volumen (5m)  : {int(u['Volume']):,} (Relativo: {u['Vol_Relativo']:.2f}x vs prom 20)\n")

    print("Cálculo de indicadores finalizado.")
