import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from indicadores import obtener_datos, calcular_indicadores
import estrategia

# Configuración de la página
st.set_page_config(
    page_title="Monitor de Acciones 1:4",
    page_icon="📈",
    layout="wide"
)

st.title("📈 Monitor y Análisis Técnico de Acciones EE. UU.")
st.caption("Análisis automatizado con estrategia Riesgo/Beneficio 1:4 • Datos vía yfinance")

# === BARRA LATERAL (CONFIGURACIÓN) ===
st.sidebar.header("⚙️ Configuración")

tickers_texto = st.sidebar.text_input(
    "Acciones a monitorear (separadas por coma)",
    value="NVDA, TSLA, AMD, MSFT, PLTR"
)
tickers = [t.strip().upper() for t in tickers_texto.split(",") if t.strip()]

intervalo = st.sidebar.selectbox(
    "Temporalidad de velas",
    options=["1m", "5m", "15m", "30m"],
    index=1
)

riesgo_max = st.sidebar.number_input("Riesgo máximo por operación (US$)", min_value=5.0, value=25.0, step=5.0)
capital_disp = st.sidebar.number_input("Capital disponible (US$)", min_value=100.0, value=1000.0, step=100.0)

# Actualizamos los parámetros configurables del módulo de estrategia
estrategia.RIESGO_MAX_USD = riesgo_max
estrategia.CAPITAL_DISP_USD = capital_disp

st.sidebar.markdown("---")
st.sidebar.subheader("⏱️ Actualización")

auto_refresh = st.sidebar.toggle("Auto-actualizar datos", value=False)
freq_min = st.sidebar.selectbox(
    "Frecuencia (minutos)",
    options=[1, 2, 5],
    index=2,
    disabled=not auto_refresh
)
run_every_sec = freq_min * 60 if auto_refresh else None

if st.sidebar.button("🔄 Actualizar datos ahora"):
    st.rerun()

st.sidebar.caption("Tip: Los datos de yfinance pueden tener un breve retraso o mostrar el último cierre si el mercado está cerrado.")


def renderizar_dashboard():
    resultados = []
    dataframes = {}

    with st.spinner("Descargando datos y calculando indicadores..."):
        for t in tickers:
            if intervalo == "1m":
                periodo = "2d"
            elif intervalo == "5m":
                periodo = "5d"
            else:
                periodo = "15d"

            df = obtener_datos(t, periodo=periodo, intervalo=intervalo)
            if df.empty or len(df) < 50:
                continue

            df_ind = calcular_indicadores(df)
            dataframes[t] = df_ind

            precio_actual = float(df_ind["Close"].iloc[-1])
            precio_ref = float(df_ind["Close"].iloc[0])
            var_pct = ((precio_actual - precio_ref) / precio_ref) * 100

            res = estrategia.evaluar_accion(t, periodo=periodo, intervalo=intervalo)
            if res:
                res["var_pct"] = var_pct
                resultados.append(res)

    if not resultados:
        st.error("No se pudieron obtener datos para los tickers ingresados.")
        return

    # === TABLA PRINCIPAL ===
    st.subheader("📊 Resumen General")

    tabla = pd.DataFrame([
        {
            "Acción": r["ticker"],
            "Precio": f"US${r['precio']:.2f}",
            "Variación (periodo)": f"{r['var_pct']:+.2f}%",
            "Tendencia": r["tendencia"],
            "Riesgo/Beneficio": f"1:{int(estrategia.RELACION_RB)}",
            "Señal": r["senal"],
            "Último dato": r["fecha_hora"],
        }
        for r in resultados
    ])

    st.dataframe(tabla, width="stretch", hide_index=True)

    st.markdown("---")

    # === VISTA INDIVIDUAL CON GRÁFICO ===
    st.subheader("🔍 Análisis Detallado por Acción")

    ticker_sel = st.selectbox(
        "Selecciona una acción para ver su gráfico y diagnóstico:",
        [r["ticker"] for r in resultados],
        key="ticker_seleccionado"
    )
    res_sel = next(r for r in resultados if r["ticker"] == ticker_sel)
    df_sel = dataframes[ticker_sel].tail(80)

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Entrada sugerida", f"US${res_sel['precio']:.2f}")
    col2.metric("Stop Loss", f"US${res_sel['stop_loss']:.2f}", f"-US${res_sel['riesgo_accion']:.2f}/acc", delta_color="inverse")
    col3.metric("Take Profit (1:4)", f"US${res_sel['take_profit']:.2f}", f"+US${res_sel['riesgo_accion']*estrategia.RELACION_RB:.2f}/acc")
    col4.metric("Posición sugerida", f"{res_sel['acciones']} acciones", f"Riesgo: US${res_sel['riesgo_real']:.2f}")
    col5.metric("Beneficio potencial", f"US${res_sel['beneficio_potencial']:.2f}", res_sel["senal"].split(" ")[0])

    st.info(f"**Diagnóstico ({res_sel['senal']}):** {res_sel['explicacion']}")

    # Gráfico de 4 paneles sincronizados: Precio | Volumen | RSI | MACD
    fig = make_subplots(
        rows=4, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.05,
        row_heights=[0.48, 0.16, 0.18, 0.18],
        subplot_titles=(
            f"{ticker_sel} ({intervalo}) - Precio, SMA 20/50, VWAP y Niveles 1:4",
            "Volumen (Verde = vela alcista / Roja = vela bajista)",
            "RSI (14)",
            "MACD (12, 26, 9)"
        )
    )

    # Panel 1: Velas + Medias + VWAP + SL/TP
    fig.add_trace(go.Candlestick(
        x=df_sel.index,
        open=df_sel["Open"],
        high=df_sel["High"],
        low=df_sel["Low"],
        close=df_sel["Close"],
        name="Precio"
    ), row=1, col=1)

    fig.add_trace(go.Scatter(x=df_sel.index, y=df_sel["SMA_20"], line=dict(color="orange", width=1.3), name="SMA 20"), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_sel.index, y=df_sel["SMA_50"], line=dict(color="blue", width=1.3), name="SMA 50"), row=1, col=1)
    fig.add_trace(go.Scatter(x=df_sel.index, y=df_sel["VWAP"], line=dict(color="purple", width=1.3, dash="dot"), name="VWAP"), row=1, col=1)

    fig.add_hline(y=res_sel["precio"], line_dash="dash", line_color="gray", annotation_text="Entrada", row=1, col=1)
    fig.add_hline(y=res_sel["stop_loss"], line_dash="dash", line_color="red", annotation_text="Stop Loss", row=1, col=1)
    fig.add_hline(y=res_sel["take_profit"], line_dash="dash", line_color="green", annotation_text="Take Profit 1:4", row=1, col=1)

    # Panel 2: Volumen coloreado
    colores_vol = ["#26a69a" if c >= o else "#ef5350" for c, o in zip(df_sel["Close"], df_sel["Open"])]
    fig.add_trace(go.Bar(
        x=df_sel.index,
        y=df_sel["Volume"],
        marker_color=colores_vol,
        name="Volumen"
    ), row=2, col=1)

    # Panel 3: RSI (14)
    fig.add_trace(go.Scatter(x=df_sel.index, y=df_sel["RSI_14"], line=dict(color="teal", width=1.5), name="RSI 14"), row=3, col=1)
    fig.add_hline(y=70, line_dash="dot", line_color="red", row=3, col=1)
    fig.add_hline(y=30, line_dash="dot", line_color="green", row=3, col=1)

    # Panel 4: MACD (12, 26, 9)
    colores_macd = ["#26a69a" if h >= 0 else "#ef5350" for h in df_sel["MACD_Hist"]]
    fig.add_trace(go.Bar(
        x=df_sel.index,
        y=df_sel["MACD_Hist"],
        marker_color=colores_macd,
        name="Histograma"
    ), row=4, col=1)
    fig.add_trace(go.Scatter(x=df_sel.index, y=df_sel["MACD"], line=dict(color="blue", width=1.3), name="MACD"), row=4, col=1)
    fig.add_trace(go.Scatter(x=df_sel.index, y=df_sel["MACD_Signal"], line=dict(color="orange", width=1.3), name="Señal"), row=4, col=1)

    fig.update_layout(
        height=950,
        xaxis_rangeslider_visible=False,
        template="plotly_white",
        margin=dict(l=20, r=20, t=40, b=20)
    )

    st.plotly_chart(fig, width="stretch")


# Ejecuta el panel con auto-refresco opcional
if auto_refresh:
    st.caption(f"🟢 Auto-actualización activa: cada {freq_min} min.")
    st.fragment(run_every=run_every_sec)(renderizar_dashboard)()
else:
    renderizar_dashboard()