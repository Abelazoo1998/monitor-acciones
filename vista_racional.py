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

# 1. Filtro por fecha (últimos 5 días)
hoy = date.today()
ultimos_5_dias = [(hoy - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)]
df_5d = df[df["dia"].isin(ultimos_5_dias)].copy()

if df_5d.empty:
    df_5d = df.copy()
    etiqueta_todos = "Todos (sin movimientos últimos 5 días, mostrando historial)"
    dias_disponibles = sorted(df_5d["dia"].dropna().unique().tolist(), reverse=True)
else:
    etiqueta_todos = "Todos (últimos 5 días)"
    dias_disponibles = sorted(df_5d["dia"].dropna().unique().tolist(), reverse=True)

with st.sidebar:
    st.divider()
    st.subheader("Filtros")
    opcion_dia = st.selectbox("Fecha", options=[etiqueta_todos] + dias_disponibles)

if opcion_dia == etiqueta_todos:
    df_fecha = df_5d.copy()
else:
    df_fecha = df_5d[df_5d["dia"] == opcion_dia].copy()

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

# Resumen general por ticker (solo compras)
compras = df_filtrado[df_filtrado["tipo"] == "COMPRA"].copy()

if not compras.empty:
    resumen_rows = []
    precios_cache = {}

    for tk_symbol, grupo in compras.groupby("ticker"):
        total_acciones = grupo["acciones"].sum()
        total_invertido = grupo["monto_usd"].sum()
        precio_prom = total_invertido / total_acciones if total_acciones > 0 else 0.0

        # Obtener precio actual y cierre anterior desde Yahoo Finance
        try:
            tk = yf.Ticker(tk_symbol)
            hist_1m = tk.history(period="1d", interval="1m")
            precio_actual = float(hist_1m["Close"].iloc[-1]) if not hist_1m.empty else float(tk.fast_info["last_price"])
            cierre_anterior = float(tk.fast_info["previous_close"])
        except Exception:
            precio_actual = None
            cierre_anterior = precio_prom

        precios_cache[tk_symbol] = {
            "actual": precio_actual,
            "cierre_ant": cierre_anterior,
            "acciones": total_acciones,
            "invertido": total_invertido,
            "prom": precio_prom,
        }

        pnl_usd = (precio_actual - precio_prom) * total_acciones if precio_actual else None
        pnl_pct = ((precio_actual - precio_prom) / precio_prom) * 100 if precio_actual and precio_prom > 0 else None

        resumen_rows.append({
            "Ticker": tk_symbol,
            "Cant. Acciones": round(total_acciones, 6),
            "Inversión Total (USD)": round(total_invertido, 2),
            "Precio Promedio (USD)": round(precio_prom, 2),
            "Cierre Anterior (USD)": round(cierre_anterior, 2) if cierre_anterior else None,
            "Precio Actual (USD)": round(precio_actual, 2) if precio_actual else None,
            "P&L Actual (USD)": round(pnl_usd, 2) if pnl_usd is not None else None,
            "P&L Actual (%)": round(pnl_pct, 2) if pnl_pct is not None else None,
        })

    st.subheader("1. Resumen de Posiciones")
    st.dataframe(pd.DataFrame(resumen_rows), use_container_width=True, hide_index=True)

    # 3. Panel de Salidas Rápidas (escalera cada $50 USD)
    st.subheader("2. Panel de Salidas Rápidas (P&L cada $50 USD)")

    if opcion_ticker == "Todos" and len(tickers_disponibles) > 1:
        ticker_panel = st.selectbox("Selecciona un ticker para ver su escalera de salidas:", options=sorted(precios_cache.keys()))
    else:
        ticker_panel = list(precios_cache.keys())[0]

    info = precios_cache[ticker_panel]
    c_ant = info["cierre_ant"]
    p_prom = info["prom"]
    acc = info["acciones"]
    inv = info["invertido"]
    p_act = info["actual"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ticker / Acción", ticker_panel)
    c2.metric("Cierre Anterior", f"${c_ant:,.2f}")
    c3.metric("Precio Promedio", f"${p_prom:,.2f}")
    if p_act and c_ant > 0:
        var_dia_usd = p_act - c_ant
        var_dia_pct = (var_dia_usd / c_ant) * 100
        c4.metric("Precio Actual", f"${p_act:,.2f}", f"{var_dia_usd:+.2f} ({var_dia_pct:+.2f}%)")
    else:
        c4.metric("Precio Actual", f"${p_act:,.2f}" if p_act else "N/A")

    niveles = list(range(-int(rango_max), int(rango_max) + 1, 50))
    escalera = []
    for obj in niveles:
        precio_obj = (inv + obj) / acc if acc > 0 else 0.0
        var_pantalla = ((precio_obj - c_ant) / c_ant) * 100 if c_ant > 0 else 0.0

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
    st.info("No hay compras en el filtro seleccionado para calcular la escalera de salidas.")

# 4. Detalle de movimientos (sin comisión ni horario)
st.subheader("3. Detalle de movimientos capturados")
st.dataframe(
    df_filtrado[["fecha", "tipo", "ticker", "acciones", "precio", "monto_usd"]],
    use_container_width=True,
    hide_index=True,
)