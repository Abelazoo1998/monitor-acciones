import streamlit as st
import pandas as pd
import yfinance as yf
from datetime import date
import os
from lector_racional import sincronizar_correos, CSV_PATH

st.set_page_config(page_title="Monitor de Operaciones Racional", layout="wide")
st.title("Monitor de Operaciones Racional (Day Trading)")

# Barra lateral de configuración
with st.sidebar:
    st.header("Configuración")
    meta_pct = st.number_input("Rentabilidad mínima esperada (%)", min_value=0.1, max_value=50.0, value=2.0, step=0.1)
    solo_hoy = st.checkbox("Mostrar solo movimientos de hoy", value=True)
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
    df = st.session_state["df_operaciones"]
elif os.path.exists(CSV_PATH):
    df = pd.read_csv(CSV_PATH)
    st.session_state["df_operaciones"] = df
else:
    st.info("Aún no hay operaciones guardadas. Haz clic en 'Actualizar correos ahora' en el menú izquierdo.")
    st.stop()

if df.empty:
    st.warning("Se conectó a Gmail, pero no se encontraron correos de compra o venta de Racional.")
    st.stop()

if solo_hoy:
    df_filtrado = df[df["dia"] == date.today().strftime("%Y-%m-%d")].copy()
else:
    df_filtrado = df.copy()

if df_filtrado.empty:
    st.warning("No hay operaciones registradas para el filtro actual. Desmarca 'Mostrar solo movimientos de hoy' para ver el historial.")
    st.stop()

# Resumen por ticker (compras)
compras = df_filtrado[df_filtrado["tipo"] == "COMPRA"].copy()
if compras.empty:
    st.info("No hay compras en el filtro seleccionado.")
else:
    resumen_rows = []

    for ticker, grupo in compras.groupby("ticker"):
        total_acciones = grupo["acciones"].sum()
        total_invertido = grupo["monto_usd"].sum()
        precio_prom = total_invertido / total_acciones if total_acciones > 0 else 0.0
        precio_objetivo = precio_prom * (1 + meta_pct / 100.0)

        # Precio de mercado actual desde Yahoo Finance
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period="1d", interval="1m")
            precio_actual = float(hist["Close"].iloc[-1]) if not hist.empty else float(tk.fast_info["last_price"])
        except Exception:
            precio_actual = None

        if precio_actual:
            rend_pct = ((precio_actual - precio_prom) / precio_prom) * 100
            falta_pct = ((precio_objetivo - precio_actual) / precio_actual) * 100
            falta_usd = precio_objetivo - precio_actual
            estado = "Objetivo alcanzado" if precio_actual >= precio_objetivo else "En espera"
        else:
            rend_pct = falta_pct = falta_usd = None
            estado = "Sin precio"

        resumen_rows.append({
            "Ticker": ticker,
            "Acciones": round(total_acciones, 6),
            "Monto Invertido (USD)": round(total_invertido, 2),
            "Precio Promedio (USD)": round(precio_prom, 2),
            "Precio Actual (USD)": round(precio_actual, 2) if precio_actual else None,
            f"Objetivo +{meta_pct}% (USD)": round(precio_objetivo, 2),
            "Rend. Actual (%)": round(rend_pct, 2) if rend_pct is not None else None,
            "Falta (%)": round(falta_pct, 2) if falta_pct is not None else None,
            "Falta (USD/acción)": round(falta_usd, 2) if falta_usd is not None else None,
            "Estado": estado,
        })

    st.subheader("Posiciones y precio objetivo")
    st.dataframe(pd.DataFrame(resumen_rows), use_container_width=True, hide_index=True)

st.subheader("Detalle de movimientos capturados")
st.dataframe(
    df_filtrado[["fecha", "tipo", "ticker", "acciones", "precio", "monto_usd", "comision_usd", "horario"]],
    use_container_width=True,
    hide_index=True
)