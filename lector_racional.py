import os
import re
import imaplib
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime
import pandas as pd
from dotenv import load_dotenv

load_dotenv()


def _obtener_credencial(clave):
    """Primero busca en Streamlit Cloud (Secrets), y si no existe usa el archivo .env local."""
    try:
        import streamlit as st
        if clave in st.secrets:
            return st.secrets[clave]
    except Exception:
        pass
    return os.getenv(clave)


GMAIL_USER = _obtener_credencial("GMAIL_USER")
GMAIL_APP_PASSWORD = _obtener_credencial("GMAIL_APP_PASSWORD")
CSV_PATH = "operaciones.csv"


def _decodificar_texto(valor):
    if not valor:
        return ""
    partes = decode_header(valor)
    resultado = []
    for texto, encoding in partes:
        if isinstance(texto, bytes):
            resultado.append(texto.decode(encoding or "utf-8", errors="replace"))
        else:
            resultado.append(texto)
    return "".join(resultado)


def _limpiar_html(texto):
    """Elimina etiquetas HTML básicas para dejar el texto plano limpio."""
    texto = re.sub(r"<(script|style).*?>.*?</\1>", " ", texto, flags=re.S | re.I)
    texto = re.sub(r"<br\s*/?>|</p>|</tr>|</td>|</div>", "\n", texto, flags=re.I)
    texto = re.sub(r"<[^>]+>", " ", texto)
    texto = re.sub(r"&nbsp;", " ", texto)
    texto = re.sub(r"[ \t]+", " ", texto)
    return texto


def _extraer_cuerpo(msg):
    cuerpo_texto = ""
    cuerpo_html = ""
    if msg.is_multipart():
        for part in msg.walk():
            tipo = part.get_content_type()
            disp = str(part.get("Content-Disposition", ""))
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decodificado = payload.decode(charset, errors="replace")
            if tipo == "text/plain":
                cuerpo_texto += decodificado + "\n"
            elif tipo == "text/html":
                cuerpo_html += decodificado + "\n"
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decodificado = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                cuerpo_html = decodificado
            else:
                cuerpo_texto = decodificado

    return cuerpo_texto.strip() if cuerpo_texto.strip() else _limpiar_html(cuerpo_html)


def _parsear_operacion(asunto, cuerpo, fecha_dt, message_id):
    # Detectar tipo de operación según tus capturas de Racional
    if "Invertiste en" in asunto or "orden de compra" in cuerpo.lower():
        tipo = "COMPRA"
    elif "Vendiste" in asunto or "orden de venta" in cuerpo.lower():
        tipo = "VENTA"
    else:
        return None

    # Ticker entre paréntesis: ej. (ANT)
    match_ticker = re.search(r"\(([A-Z0-9.\-]+)\)", asunto) or re.search(r"\(([A-Z0-9.\-]+)\)", cuerpo)
    if not match_ticker:
        return None
    ticker = match_ticker.group(1)

    # Extraer valores numéricos del cuerpo
    match_acciones = re.search(r"Acciones\s+(?:compradas|vendidas)\s*[:\n\s]*([\d.,]+)", cuerpo, re.I)
    match_precio = re.search(r"Precio\s+promedio\s*[:\n\s]*US\$\s*([\d.,]+)", cuerpo, re.I)
    match_monto = re.search(r"Monto\s+(?:comprado|vendido)\s*[:\n\s]*US\$\s*([\d.,]+)", cuerpo, re.I)
    match_comision = re.search(r"Comisi[oó]n\s+transacci[oó]n\s*[:\n\s]*US\$\s*([\d.,]+)", cuerpo, re.I)
    match_horario = re.search(r"Horario\s*[:\n\s]*([A-Za-zÁÉÍÓÚáéíóú]+)", cuerpo, re.I)

    if not (match_acciones and match_precio and match_monto):
        return None

    return {
        "message_id": message_id,
        "fecha": fecha_dt.strftime("%Y-%m-%d %H:%M:%S") if fecha_dt else "",
        "dia": fecha_dt.strftime("%Y-%m-%d") if fecha_dt else "",
        "tipo": tipo,
        "ticker": ticker,
        "acciones": float(match_acciones.group(1).replace(",", "")),
        "precio": float(match_precio.group(1).replace(",", "")),
        "monto_usd": float(match_monto.group(1).replace(",", "")),
        "comision_usd": float(match_comision.group(1).replace(",", "")) if match_comision else 0.0,
        "horario": match_horario.group(1).strip() if match_horario else "",
    }


def sincronizar_correos(limite=50):
    """Lee Gmail, extrae operaciones de Racional y actualiza operaciones.csv sin duplicados."""
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        raise ValueError("Faltan GMAIL_USER o GMAIL_APP_PASSWORD en Secrets (o en tu archivo .env local)")

    columnas = [
        "message_id", "fecha", "dia", "tipo", "ticker",
        "acciones", "precio", "monto_usd", "comision_usd", "horario"
    ]
    if os.path.exists(CSV_PATH):
        df_existente = pd.read_csv(CSV_PATH)
        ids_existentes = set(df_existente["message_id"].astype(str))
    else:
        df_existente = pd.DataFrame(columns=columnas)
        ids_existentes = set()

    nuevas_ops = []

    with imaplib.IMAP4_SSL("imap.gmail.com") as mail:
        mail.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        mail.select("INBOX")

        # Busca correos reenviados o redirigidos desde Racional
        status, data = mail.search(None, '(OR SUBJECT "Invertiste en" SUBJECT "Vendiste")')
        if status != "OK" or not data[0]:
            return df_existente

        ids = data[0].split()[-limite:]

        for mail_id in ids:
            _, msg_data = mail.fetch(mail_id, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])

            message_id = msg.get("Message-ID", str(mail_id.decode()))
            if message_id in ids_existentes:
                continue

            asunto = _decodificar_texto(msg.get("Subject", ""))
            fecha_raw = msg.get("Date")
            try:
                fecha_dt = parsedate_to_datetime(fecha_raw) if fecha_raw else None
            except Exception:
                fecha_dt = None

            cuerpo = _extraer_cuerpo(msg)
            op = _parsear_operacion(asunto, cuerpo, fecha_dt, message_id)
            if op:
                nuevas_ops.append(op)
                ids_existentes.add(message_id)

    if nuevas_ops:
        df_nuevas = pd.DataFrame(nuevas_ops)
        df_total = pd.concat([df_existente, df_nuevas], ignore_index=True)
        df_total = df_total.sort_values("fecha", ascending=False).reset_index(drop=True)
        df_total.to_csv(CSV_PATH, index=False)
        return df_total

    return df_existente


if __name__ == "__main__":
    df = sincronizar_correos()
    print(f"Sincronización lista. Total de operaciones guardadas: {len(df)}")
    print(df.head())
