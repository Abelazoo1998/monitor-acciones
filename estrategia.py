import math
from indicadores import TICKERS, obtener_datos, calcular_indicadores

# === PARÁMETROS CONFIGURABLES ===
RIESGO_MAX_USD = 25.0       # Máximo que estás dispuesto a perder por operación
CAPITAL_DISP_USD = 1000.0   # Capital disponible para la operación
RELACION_RB = 4.0           # Objetivo Riesgo/Beneficio 1:4
MULTIPLICADOR_ATR = 1.5     # Distancia del Stop Loss en función del ATR(14)

def evaluar_accion(ticker, periodo="5d", intervalo="5m"):
    df = obtener_datos(ticker, periodo=periodo, intervalo=intervalo)
    if df.empty or len(df) < 50:
        return None

    df = calcular_indicadores(df)
    u = df.iloc[-1]
    fecha_hora = df.index[-1]

    precio = float(u["Close"])
    vwap = float(u["VWAP"])
    sma20 = float(u["SMA_20"])
    sma50 = float(u["SMA_50"])
    rsi = float(u["RSI_14"])
    macd = float(u["MACD"])
    macd_sig = float(u["MACD_Signal"])
    atr = float(u["ATR_14"])
    vol_rel = float(u["Vol_Relativo"])

    # Resistencia reciente (máximo de las últimas 100 velas disponibles)
    resistencia_reciente = float(df["High"].tail(100).max())

    # 1. Evaluación de condiciones técnicas explícitas
    alcista_vwap = precio > vwap
    alcista_sma = (precio > sma20) and (sma20 > sma50)
    rsi_sano = 45 <= rsi <= 70
    rsi_sobrecompra = rsi > 70
    macd_alcista = macd > macd_sig
    vol_ok = vol_rel >= 1.2

    puntos = sum([alcista_vwap, alcista_sma, rsi_sano, macd_alcista, vol_ok])

    # Tendencia general
    if alcista_vwap and alcista_sma:
        tendencia = "Alcista"
    elif (precio < vwap) and (precio < sma20) and (sma20 < sma50):
        tendencia = "Bajista"
    else:
        tendencia = "Lateral / Mixta"

    # 2. Cálculo Stop Loss y Take Profit 1:4
    riesgo_accion = atr * MULTIPLICADOR_ATR
    stop_loss = precio - riesgo_accion
    take_profit = precio + (riesgo_accion * RELACION_RB)

    # Chequeo contra resistencia reciente
    choca_resistencia = take_profit > resistencia_reciente and precio < resistencia_reciente

    # 3. Tamaño de posición (acciones completas)
    acciones_por_riesgo = math.floor(RIESGO_MAX_USD / riesgo_accion) if riesgo_accion > 0 else 0
    acciones_por_capital = math.floor(CAPITAL_DISP_USD / precio) if precio > 0 else 0
    acciones = min(acciones_por_riesgo, acciones_por_capital)

    riesgo_real = acciones * riesgo_accion
    beneficio_potencial = acciones * (riesgo_accion * RELACION_RB)

    # 4. Clasificación (🟢 / 🟡 / 🔴) y explicación clara
    motivos = []
    if alcista_vwap and alcista_sma:
        motivos.append("Tendencia alcista (sobre VWAP, SMA20 y SMA50)")
    elif tendencia == "Bajista":
        motivos.append("Tendencia bajista desfavorable")
    else:
        motivos.append("Tendencia mixta o lateral")

    if rsi_sobrecompra:
        motivos.append(f"RSI en sobrecompra ({rsi:.1f})")
    elif rsi_sano:
        motivos.append(f"RSI sano ({rsi:.1f})")
    else:
        motivos.append(f"RSI débil ({rsi:.1f})")

    if macd_alcista:
        motivos.append("MACD sobre su señal")
    else:
        motivos.append("MACD bajo su señal")

    if vol_ok:
        motivos.append(f"Volumen fuerte ({vol_rel:.2f}x)")
    else:
        motivos.append(f"Volumen bajo ({vol_rel:.2f}x)")

    if choca_resistencia:
        motivos.append(f"TP supera resistencia reciente (US${resistencia_reciente:.2f})")

    if puntos == 5 and not rsi_sobrecompra and not choca_resistencia:
        senal = "🟢 Posible oportunidad"
    elif puntos >= 3 and tendencia != "Bajista":
        senal = "🟡 Esperar confirmación"
    else:
        senal = "🔴 Sin entrada favorable"

    return {
        "ticker": ticker,
        "fecha_hora": str(fecha_hora),
        "precio": precio,
        "tendencia": tendencia,
        "senal": senal,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "riesgo_accion": riesgo_accion,
        "acciones": acciones,
        "riesgo_real": riesgo_real,
        "beneficio_potencial": beneficio_potencial,
        "resistencia": resistencia_reciente,
        "explicacion": " | ".join(motivos),
    }

if __name__ == "__main__":
    print(f"Evaluando estrategia 1:{int(RELACION_RB)} | Riesgo máx: US${RIESGO_MAX_USD:.2f} | Capital: US${CAPITAL_DISP_USD:.2f}\n")

    for t in TICKERS:
        res = evaluar_accion(t)
        if not res:
            print(f"{t}: Datos insuficientes.")
            continue

        print(f"=== {res['ticker']} | {res['senal']} | Tendencia: {res['tendencia']} ===")
        print(f"  Entrada       : US${res['precio']:.2f} | SL: US${res['stop_loss']:.2f} | TP (1:4): US${res['take_profit']:.2f}")
        print(f"  Resistencia   : US${res['resistencia']:.2f} | Riesgo/acc: US${res['riesgo_accion']:.2f}")
        print(f"  Posición      : {res['acciones']} acciones (Riesgo: US${res['riesgo_real']:.2f} | Beneficio pot.: US${res['beneficio_potencial']:.2f})")
        print(f"  Diagnóstico   : {res['explicacion']}\n")