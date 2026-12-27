import streamlit as st
import pandas as pd
import yfinance as yf
from datetime import date, timedelta
import os
from lector_racional import sincronizar_correos, CSV_PATH

st.set_page_config(page_title="Monitor de Operaciones Racional", layout="wide")
st.title("Monitor de Operaciones Racional — Panel de Salidas Rápidas")

# Barra lateral de configuración
with st.sidebar:
    st.header("Configuración")
    meta_usd = st.number_input("Meta de Ganancia Mínima (USD)", min_value=10.0, max_value=5000.0, value=200.0, step=50.0)
    rango_max = st.number_input("Rango escalera P&L (+/- USD)", min_value=100, max_value=2000, value=500, step=50)

    if st.button("Actualizar correos ahora"):
        with st.spinner("Leyendo correos de Racional..."):
            try:
                df_sync = sincronizar_correos()
                st.session_state["df_operaciones"] = df_sync
                st.success(f"Listo. {len(df_sync)} operaciones en base de datos.")
            except Exception as e:
                st.error(f"Error al leer Gmail: {e}")

# Cargar operaciones desde sesión o archivo local
if "df_operaciones" in st.session_state:
    df = st.session_state["df_operaciones"].copy()
elif os.path.exists(CSV_PATH):
    df = pd.read_csv(CSV_PATH)
    st.session_state["df_operaciones"] = df
else:
    st.info("Aún no hay operaciones guardadas. Haz clic en 'Actualizar correos ahora' en el menú izquierdo.")
    st.stop()

if df.empty:
    st.warning("Se conectó a Gmail, pero no se encontraron correos de compra o venta de Racional.")
    st.stop()

# 1. Filtro por fecha (últimos 5 días + Todo el historial)
hoy = date.today()
ultimos_5_dias = [(hoy - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)]
dias_5d = sorted(df[df["dia"].isin(ultimos_5_dias)]["dia"].dropna().unique().tolist(), reverse=True)

opciones_fecha = ["Todos (últimos 5 días)", "Todo el historial"] + dias_5d

with st.sidebar:
    st.divider()
    st.subheader("Filtros")
    opcion_dia = st.selectbox("Fecha", options=opciones_fecha)

if opcion_dia == "Todos (últimos 5 días)":
    df_fecha = df[df["dia"].isin(ultimos_5_dias)].copy()
elif opcion_dia == "Todo el historial":
    df_fecha = df.copy()
else:
    df_fecha = df[df["dia"] == opcion_dia].copy()

# 2. Filtro por ticker (ordenado alfabéticamente)
tickers_disponibles = sorted(df_fecha["ticker"].dropna().unique().tolist())
with st.sidebar:
    opcion_ticker = st.selectbox("Ticker / Acción", options=["Todos"] + tickers_disponibles)

if opcion_ticker == "Todos":
    df_filtrado = df_fecha.copy()
else:
    df_filtrado = df_fecha[df_fecha["ticker"] == opcion_ticker].copy()

if df_filtrado.empty:
    st.warning("No hay operaciones para la combinación de filtros seleccionada.")
    st.stop()

# Separar compras para el Panel de Salidas Rápidas
compras = df_filtrado[df_filtrado["tipo"] == "COMPRA"].copy()

if not compras.empty:
    tickers_con_compras = sorted(compras["ticker"].dropna().unique().tolist())
    if opcion_ticker == "Todos" and len(tickers_con_compras) > 1:
        ticker_panel = st.selectbox("Ticker para el Panel de Salidas Rápidas:", options=tickers_con_compras)
    else:
        ticker_panel = tickers_con_compras[0]

    grupo = compras[compras["ticker"] == ticker_panel].sort_values("fecha").reset_index(drop=True)
    total_acciones = grupo["acciones"].sum()
    total_invertido = grupo["monto_usd"].sum()
    precio_prom = total_invertido / total_acciones if total_acciones > 0 else 0.0

    # Obtener precio actual y cierre anterior desde Yahoo Finance
    try:
        tk = yf.Ticker(ticker_panel)
        hist_1m = tk.history(period="1d", interval="1m")
        precio_actual = float(hist_1m["Close"].iloc[-1]) if not hist_1m.empty else float(tk.fast_info["last_price"])
        cierre_anterior = float(tk.fast_info["previous_close"])
    except Exception:
        precio_actual = None
        cierre_anterior = precio_prom

    pnl_actual_usd = (precio_actual - precio_prom) * total_acciones if precio_actual else None
    pnl_actual_pct = ((precio_actual - precio_prom) / precio_prom) * 100 if precio_actual and precio_prom > 0 else None

    # 1. CONFIGURACIÓN INICIAL (Tarjetas con P&L en vivo)
    st.subheader("1. Configuración Inicial y P&L en Vivo")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Ticker / Acción", ticker_panel)
    c2.metric("Precio Cierre Anterior", f"${cierre_anterior:,.2f}")
    c3.metric("Precio Promedio", f"${precio_prom:,.2f}")
    if precio_actual and cierre_anterior > 0:
        var_dia_usd = precio_actual - cierre_anterior
        var_dia_pct = (var_dia_usd / cierre_anterior) * 100
        c4.metric("Precio Actual", f"${precio_actual:,.2f}", f"{var_dia_usd:+.2f} ({var_dia_pct:+.2f}%)")
    else:
        c4.metric("Precio Actual", f"${precio_actual:,.2f}" if precio_actual else "N/A")
    if pnl_actual_usd is not None:
        c5.metric("P&L en Vivo (USD)", f"${pnl_actual_usd:+,.2f}", f"{pnl_actual_pct:+.2f}%")
    else:
        c5.metric("P&L en Vivo (USD)", "N/A")

    # 2. COMPRAS EJECUTADAS (igual a tu Excel)
    st.subheader("2. Compras Ejecutadas")
    tabla_compras = pd.DataFrame({
        "N°": range(1, len(grupo) + 1),
        "Cant. Acciones": grupo["acciones"].round(6),
        "Precio Compra ($)": grupo["precio"].round(2),
        "Inversión ($)": grupo["monto_usd"].round(2),
    })
    fila_resumen = pd.DataFrame([{
        "N°": "RESUMEN",
        "Cant. Acciones": round(total_acciones, 6),
        "Precio Compra ($)": round(precio_prom, 2),
        "Inversión ($)": round(total_invertido, 2),
    }])
    df_compras_show = pd.concat([tabla_compras, fila_resumen], ignore_index=True)

    st.dataframe(
        df_compras_show.style.format({
            "Precio Compra ($)": "${:,.2f}",
            "Inversión ($)": "${:,.2f}",
        }),
        use_container_width=True,
        hide_index=True,
    )

    # 3. ESCALERA DE SALIDAS CADA $50 USD
    st.subheader("3. Tabla de Salidas Rápidas (cada $50 USD)")
    niveles = list(range(-int(rango_max), int(rango_max) + 1, 50))
    escalera = []
    for obj in niveles:
        precio_obj = precio_prom + (obj / total_acciones) if total_acciones > 0 else 0.0
        var_pantalla = ((precio_obj - cierre_anterior) / cierre_anterior) * 100 if cierre_anterior > 0 else 0.0

        if obj == 0:
            accion = "Breakeven (Cero Pérdida)"
        elif obj == meta_usd:
            accion = "META MÍNIMA ALCANZADA"
        elif obj > 0:
            accion = "Escala de Ganancia"
        else:
            accion = "Escala de Pérdida"

        escalera.append({
            "Objetivo Ganancia ($)": obj,
            "Precio Objetivo ($)": round(precio_obj, 2),
            "% Variación en Pantalla": round(var_pantalla, 2),
            "Acción Sugerida": accion,
        })

    df_escalera = pd.DataFrame(escalera)

    def _estilo_fila(row):
        obj = row["Objetivo Ganancia ($)"]
        if obj == 0:
            return ["background-color: #E5E7EB; color: #111827; font-weight: bold"] * len(row)
        elif obj == meta_usd:
            return ["background-color: #D1FAE5; color: #065F46; font-weight: bold"] * len(row)
        return [""] * len(row)

    st.dataframe(
        df_escalera.style.apply(_estilo_fila, axis=1).format({
            "Objetivo Ganancia ($)": "${:,.0f}",
            "Precio Objetivo ($)": "${:,.2f}",
            "% Variación en Pantalla": "{:+.2f}%",
        }),
        use_container_width=True,
        hide_index=True,
        height=550,
    )
else:
    st.info("No hay compras en el filtro de los últimos 5 días. Cambia el filtro de Fecha en la barra lateral a 'Todo el historial' para ver tus compras anteriores.")

# 4. Detalle de movimientos capturados (sin comisión ni horario)
st.subheader("4. Detalle de movimientos capturados")
st.dataframe(
    df_filtrado[["fecha", "tipo", "ticker", "acciones", "precio", "monto_usd"]],
    use_container_width=True,
    hide_index=True,
)
