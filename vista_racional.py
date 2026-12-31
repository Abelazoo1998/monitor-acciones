import streamlit as st
import pandas as pd
import yfinance as yf
from datetime import date, timedelta
import os
from lector_racional import sincronizar_correos, CSV_PATH

st.set_page_config(page_title="Monitor de Operaciones Racional", layout="wide")
st.title("Monitor de Operaciones Racional — Panel de Salidas Rápidas")

# Listas de seguimiento
WATCHLISTS = {
    "IA": [
        "MRVL", "AMD", "INTC", "TSLA", "SPCX", "NVDA", "SMCI", "DELL",
        "MU", "MSTR", "MAN", "ORCL", "MSFT", "META", "AAPL", "NFLX", "ANT",
    ],
    "Cyber": ["PANW", "FTNT", "CRWD", "OKTA"],
}

# Funciones auxiliares
def cargar_datos():
    if "df_operaciones" in st.session_state:
        return st.session_state["df_operaciones"].copy()
    elif os.path.exists(CSV_PATH):
        df_local = pd.read_csv(CSV_PATH)
        st.session_state["df_operaciones"] = df_local
        return df_local.copy()
    return pd.DataFrame()

def obtener_precio_yfinance(ticker_symbol: str, incluir_extendido: bool):
    """Obtiene precio actual (con opción de pre/after-market) y cierre anterior."""
    try:
        tk = yf.Ticker(ticker_symbol)
        cierre_anterior = float(tk.fast_info["previous_close"])

        hist = tk.history(period="5d", interval="1m", prepost=incluir_extendido)
        if not hist.empty:
            precio_actual = float(hist["Close"].iloc[-1])
            hora_ultimo = hist.index[-1]
        else:
            precio_actual = float(tk.fast_info["last_price"])
            hora_ultimo = None

        return precio_actual, cierre_anterior, hora_ultimo
    except Exception:
        return None, None, None

# Barra lateral de configuración
with st.sidebar:
    st.header("Configuración")
    incluir_extendido = st.toggle("Incluir Pre-Market y After-Market", value=True)
    auto_sync = st.toggle(
        "Auto-sincronizar Gmail (cada 60s)",
        value=False,
        help="Si está activo, revisa nuevos correos de Racional cada 60 segundos mientras la pestaña esté abierta.",
    )

    st.divider()
    meta_usd = st.number_input("Meta de Ganancia Mínima (USD)", min_value=25.0, max_value=5000.0, value=200.0, step=25.0)
    rango_max = st.number_input("Rango escalera P&L (+/- USD)", min_value=25, max_value=500, value=500, step=25)
    paso_escalera = st.selectbox("Salto de la escalera (USD)", options=[25, 50, 100], index=1)

    if st.button("Actualizar correos ahora", use_container_width=True):
        with st.spinner("Leyendo correos de Racional..."):
            try:
                df_sync = sincronizar_correos()
                st.session_state["df_operaciones"] = df_sync
                st.success(f"Listo. {len(df_sync)} operaciones en base de datos.")
            except Exception as e:
                st.error(f"Error al leer Gmail: {e}")

# Auto-sincronización opcional cada 60 segundos
@st.fragment(run_every="60s")
def sync_en_segundo_plano():
    if auto_sync:
        try:
            df_prev = st.session_state.get("df_operaciones", pd.DataFrame())
            df_sync = sincronizar_correos()
            if len(df_sync) != len(df_prev):
                st.session_state["df_operaciones"] = df_sync
                st.toast(f"Nueva operación detectada ({len(df_sync)} total).", icon="🔔")
                st.rerun()
        except Exception:
            pass

if auto_sync:
    sync_en_segundo_plano()

# Cargar operaciones
df = cargar_datos()

# Tres pestañas: Panel en Vivo, Historial y Listas de Seguimiento
tab_vivo, tab_historial, tab_watchlist = st.tabs([
    "Panel en Vivo (Salidas Rápidas)",
    "Historial de Movimientos",
    "Listas de Seguimiento (IA / Cyber)",
])

# =========================================================
# PESTAÑA 1: PANEL EN VIVO (SOLO COMPRAS + PRE/AFTER MARKET)
# =========================================================
with tab_vivo:
    if df.empty:
        st.info("Aún no hay operaciones guardadas. Haz clic en 'Actualizar correos ahora' en el menú izquierdo.")
    else:
        hoy_str = date.today().strftime("%Y-%m-%d")
        compras_todas = df[df["tipo"] == "COMPRA"].copy()

        if compras_todas.empty:
            st.warning("No hay compras registradas aún. Cuando llegue un correo de compra de Racional aparecerá aquí.")
        else:
            col_f1, col_f2 = st.columns([2, 2])
            with col_f1:
                modo_compras = st.radio(
                    "Mostrar compras de:",
                    options=["Hoy", "Todas las compras registradas"],
                    index=0 if not compras_todas[compras_todas["dia"] == hoy_str].empty else 1,
                    horizontal=True,
                )

            if modo_compras == "Hoy":
                compras_activas = compras_todas[compras_todas["dia"] == hoy_str].copy()
            else:
                compras_activas = compras_todas.copy()

            if compras_activas.empty:
                st.info(
                    f"No hay compras registradas hoy ({hoy_str}). Cambia a 'Todas las compras registradas' "
                    "para revisar posiciones anteriores."
                )
            else:
                tickers_compras = sorted(compras_activas["ticker"].dropna().unique().tolist())
                with col_f2:
                    ticker_panel = st.selectbox("Ticker activo:", options=tickers_compras)

                grupo = compras_activas[compras_activas["ticker"] == ticker_panel].sort_values("fecha").reset_index(drop=True)
                total_acciones = float(grupo["acciones"].sum())
                total_invertido = float(grupo["monto_usd"].sum())
                precio_prom = total_invertido / total_acciones if total_acciones > 0 else 0.0

                precio_actual, cierre_anterior, hora_ultimo = obtener_precio_yfinance(ticker_panel, incluir_extendido)
                if cierre_anterior is None:
                    cierre_anterior = precio_prom

                pnl_actual_usd = (precio_actual - precio_prom) * total_acciones if precio_actual else None
                pnl_actual_pct = ((precio_actual - precio_prom) / precio_prom) * 100 if precio_actual and precio_prom > 0 else None

                etiqueta_sesion = "Pre/After + Regular" if incluir_extendido else "Mercado Regular"
                st.subheader(f"1. Resumen en Vivo — {ticker_panel} ({etiqueta_sesion})")
                if hora_ultimo is not None:
                    st.caption(f"Último dato de precio recibido: {hora_ultimo.strftime('%Y-%m-%d %H:%M')} (hora de la bolsa)")

                c1, c2, c3, c4, c5 = st.columns(5)
                c1.metric("Acciones", f"{total_acciones:,.4f}")
                c2.metric("Cierre Anterior", f"${cierre_anterior:,.2f}")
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

                # Tabla de compras ejecutadas
                st.subheader("2. Compras Ejecutadas")
                tabla_compras = pd.DataFrame({
                    "N°": range(1, len(grupo) + 1),
                    "Fecha": grupo["fecha"],
                    "Cant. Acciones": grupo["acciones"].round(6),
                    "Precio Compra ($)": grupo["precio"].round(2),
                    "Inversión ($)": grupo["monto_usd"].round(2),
                })
                fila_resumen = pd.DataFrame([{
                    "N°": "RESUMEN",
                    "Fecha": "-",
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

                # Escalera de salidas
                st.subheader(f"3. Objetivo de Ganancias — {ticker_panel}")
                niveles = list(range(-int(rango_max), int(rango_max) + 1, int(paso_escalera)))
                escalera = []
                for obj in niveles:
                    precio_obj = precio_prom + (obj / total_acciones) if total_acciones > 0 else 0.0
                    var_pantalla = ((precio_obj - cierre_anterior) / cierre_anterior) * 100 if cierre_anterior > 0 else 0.0
                    monto_total_esperado = total_invertido + obj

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
                        "Monto Total ($)": round(monto_total_esperado, 2),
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
                        "Objetivo Ganancia ($)": "${:+,.0f}",
                        "Monto Total ($)": "${:,.2f}",
                        "Precio Objetivo ($)": "${:,.2f}",
                        "% Variación en Pantalla": "{:+.2f}%",
                    }),
                    use_container_width=True,
                    hide_index=True,
                    height=580,
                )

# =========================================================
# PESTAÑA 2: HISTORIAL DE MOVIMIENTOS (SOLO REGISTRO)
# =========================================================
with tab_historial:
    st.subheader("Registro histórico de compras y ventas")
    if df.empty:
        st.info("No hay movimientos registrados todavía.")
    else:
        hoy = date.today()
        ultimos_5_dias = [(hoy - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)]
        dias_5d = sorted(df[df["dia"].isin(ultimos_5_dias)]["dia"].dropna().unique().tolist(), reverse=True)

        col_h1, col_h2 = st.columns(2)
        with col_h1:
            opcion_dia = st.selectbox("Filtrar por fecha:", options=["Todo el historial", "Últimos 5 días"] + dias_5d)
        if opcion_dia == "Últimos 5 días":
            df_hist = df[df["dia"].isin(ultimos_5_dias)].copy()
        elif opcion_dia == "Todo el historial":
            df_hist = df.copy()
        else:
            df_hist = df[df["dia"] == opcion_dia].copy()

        tickers_hist = sorted(df_hist["ticker"].dropna().unique().tolist())
        with col_h2:
            opcion_tk_hist = st.selectbox("Filtrar por ticker:", options=["Todos"] + tickers_hist)

        if opcion_tk_hist != "Todos":
            df_hist = df_hist[df_hist["ticker"] == opcion_tk_hist].copy()

        st.dataframe(
            df_hist[["fecha", "tipo", "ticker", "acciones", "precio", "monto_usd"]].sort_values("fecha", ascending=False),
            use_container_width=True,
            hide_index=True,
        )

# =========================================================
# PESTAÑA 3: LISTAS DE SEGUIMIENTO (IA / CYBER)
# =========================================================
with tab_watchlist:
    st.subheader("Listas de Seguimiento en Vivo")
    col_w1, col_w2 = st.columns([2, 1])
    with col_w1:
        lista_activa = st.selectbox("Selecciona una lista de seguimiento:", options=list(WATCHLISTS.keys()))
    with col_w2:
        st.write("")
        btn_refrescar = st.button("Refrescar precios", use_container_width=True)

    tickers_seguimiento = WATCHLISTS[lista_activa]

    with st.spinner(f"Consultando precios en vivo para {lista_activa}..."):
        filas_wl = []
        for sym in tickers_seguimiento:
            p_act, c_ant, h_ult = obtener_precio_yfinance(sym, incluir_extendido)
            if p_act is not None and c_ant and c_ant > 0:
                var_usd = p_act - c_ant
                var_pct = (var_usd / c_ant) * 100
            else:
                var_usd = None
                var_pct = None

            filas_wl.append({
                "Ticker": sym,
                "Cierre Anterior ($)": round(c_ant, 2) if c_ant else None,
                "Precio Actual ($)": round(p_act, 2) if p_act else None,
                "Variación ($)": round(var_usd, 2) if var_usd is not None else None,
                "Variación (%)": round(var_pct, 2) if var_pct is not None else None,
                "Última actualización": h_ult.strftime("%Y-%m-%d %H:%M") if h_ult is not None else "N/A",
            })

    df_wl = pd.DataFrame(filas_wl)
    st.dataframe(
        df_wl.style.format({
            "Cierre Anterior ($)": "${:,.2f}",
            "Precio Actual ($)": "${:,.2f}",
            "Variación ($)": "{:+,.2f}",
            "Variación (%)": "{:+.2f}%",
        }, na_rep="N/A"),
        use_container_width=True,
        hide_index=True,
    )
