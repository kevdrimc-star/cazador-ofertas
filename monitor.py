import json
import os
import re
import smtplib
import unicodedata
import urllib.parse
from collections import Counter
from datetime import datetime
from email.mime.text import MIMEText
import requests
from playwright.sync_api import sync_playwright

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")

ARCHIVO_CONFIG = "config.json"
ARCHIVO_VISTOS = "vistos.json"
ARCHIVO_OFERTAS = "ofertas.json"
ARCHIVO_HISTORIAL = "historial.json"
ARCHIVO_CUPONES = "cupones.json"
ARCHIVO_OFFSET = "telegram_offset.txt"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-PE,es;q=0.9",
}

PRECIO_MAX_GLOBAL = 350.0
LIMITE_OFERTAS = 1000

PALABRAS_COMBO_RE = re.compile(r"\b(combo|pack|2x1|3x2|kit|duo)\b")

PALABRAS_TARJETA = [
    "exclusivo con sip",
    "tarjeta sip",
    "sip",
    "exclusivo con tarjeta",
    "tarjeta oh!",
    "tarjeta oh",
    "oh!",
    "agora",
    "cmr",
    "ripley",
    "interbank",
    "bcp",
    "bbva",
    "cencosud",
    "tarjeta",
]

PALABRAS_ONLINE = [
    "precio online",
    "exclusivo web",
    "internet",
]

# Textos de banners / términos y condiciones / cupones que NO son productos
BANNERS_O_TC_PATTERNS = [
    re.compile(r"ver\s+t&c"),
    re.compile(r"terminos\s+y\s+condiciones"),
    re.compile(r"compra\s+aqui"),
    re.compile(r"\busando\s+"),
    re.compile(r"codigo\s+promocional"),
    re.compile(r"por\s+compras?\s+desde"),
]

# Rutas de ayuda / soporte / legales que se ignoran en URLs
URLS_IGNORADAS = ("/help/", "/terminos", "/ayuda", "/tyc-")

# Exclusiones generales (basura de otras categorías + arena de gatos/mascotas)
EXCLUSIONES_GENERALES = [
    "laptop",
    "laptops",
    "macbook",
    "macbooks",
    "notebook",
    "notebooks",
    "teclado",
    "teclados",
    "funda",
    "carcasa",
    "case",
    "cable",
    "cargador",
    "audifonos",
    "cat litter",
    "arena de gato",
    "arena de gatos",
    "arena para gato",
    "arena para gatos",
    "arenero",
    "pipi",
    "deo pies",
    "deopies",
    "respaldar",
    "respaldo",
    "cojin",
    "acolchado",
    "acolchada",
    "masajeador",
]

# Marcas/líneas de catálogo femenino excluidas siempre
EXCLUSIONES_MARCAS_FEMENINAS = [
    "yanbal",
    "natura mujer",
    "avon",
]

# Exclusiones de productos de mujer/femenino (se permite unisex u hombre si mencionan ambos)
EXCLUSIONES_MUJER = [
    "mujer",
    "mujeres",
    "dama",
    "damas",
    "femenino",
    "femenina",
    "women",
    "woman",
    "ella",
]

# Exclusiones para Zapatillas (solo adulto). NO se excluyen: limpiador, espuma, kit de limpieza.
EXCLUSIONES_ZAPATILLAS = [
    # Accesorios
    "spray",
    "impermeabilizante",
    "desodorante para calzado",
    "desodorante de zapatos",
    "pasadores",
    "cordones",
    "plantilla",
    "plantillas",
    "talonera",
    "protector",
    "cepillo",
    "horma",
    "bolsa",
    "mochila",
    "gym sack",
    "estuche",
    # Ropa interior y otros
    "media",
    "medias",
    "calcetin",
    "calcetines",
    "tobilleras",
    "llavero",
    "gorra",
    # Calzado que no es zapatilla
    "sandalia",
    "sandalias",
    "ojota",
    "ojotas",
    "chancla",
    "chanclas",
    "pantufla",
    "pantuflas",
    "bota",
    "botin",
    "zapato escolar",
    "balerina",
    "tacon",
    "taco",
    # Niño/bebé/junior
    "niño",
    "niña",
    "niños",
    "niñas",
    "infant",
    "infantil",
    "bebe",
    "bebes",
    "kids",
    "girly",
    "toddler",
    "junior",
    "juniors",
    "escolar",
    "colegio",
]

# Exclusiones para Bloqueador solar
EXCLUSIONES_BLOQUEADOR = [
    "sachet",
    "sobre",
    "muestra",
    "mini",
    "travel size",
    "10ml",
    "15ml",
    "20ml",
    "labial",
    "balsamo labial",
    "gloss",
    "base de maquillaje",
    "polvo compacto",
    "bb cream",
    "cc cream",
    "corrector",
    "rimel",
    "delineador",
    "esmalte",
    "toallitas",
    "after sun",
    "bronceador",
    "autobronceador",
    "aceite bronceador",
]

# Exclusiones para Desodorante (incluye mascotas, arena de gatos y respaldares/cojines)
EXCLUSIONES_DESODORANTE = [
    "ambientador",
    "aromatizante",
    "desodorante ambiental",
    "para auto",
    "para pies",
    "para calzado",
    "para zapatillas",
    "inodoro",
    "baño",
    "repuesto",
    "sachet",
    "mini",
    "gato",
    "gatos",
    "cat",
    "litter",
    "arena",
    "perro",
    "perros",
    "dog",
    "mascota",
    "mascotas",
    "pet",
    "pets",
    "arenero",
    "pipi",
    "deo pies",
    "deopies",
    "pies",
    "respaldar",
    "respaldo",
    "asiento",
    "cojin",
    "acolchada",
    "acolchado",
    "bambu",
    "silla",
    "carro",
    "masajeador",
]

# Alias de compatibilidad
PALABRAS_EXCLUIDAS = EXCLUSIONES_GENERALES + EXCLUSIONES_MARCAS_FEMENINAS + EXCLUSIONES_MUJER + [
    "gato", "gatos", "cat", "litter", "arena", "perro", "perros",
    "dog", "mascota", "mascotas", "pet", "pets", "arenero", "pipi",
]

TOPES_CATEGORIA_DEFECTO = {
    "Zapatillas": 350.0,
    "Bloqueador solar": 150.0,
    "Desodorante": 100.0,
}

AHORRO_MIN_CATEGORIA_DEFECTO = {
    "Zapatillas": 15.0,
    "Desodorante": 5.0,
    "Bloqueador solar": 0.0,
}

# Parámetros de tracking que causan URLs duplicadas
PARAMS_TRACKING = {"sponsoredclickdata", "fbclid", "gclid", "ref", "srsltid"}


def normalizar_texto(texto):
    """Pasa a minúsculas y quita tildes conservando la 'ñ'."""
    if not texto:
        return ""
    s = str(texto).lower().replace("ñ", "\x00")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("\x00", "ñ")


def _compilar_patron_terminos(terminos):
    partes = [re.escape(normalizar_texto(t)) for t in terminos]
    return re.compile(r"\b(?:" + "|".join(partes) + r")\b")


EXCLUSIONES_GENERALES_RE = _compilar_patron_terminos(EXCLUSIONES_GENERALES)
EXCLUSIONES_MARCAS_FEMENINAS_RE = _compilar_patron_terminos(EXCLUSIONES_MARCAS_FEMENINAS)
EXCLUSIONES_MUJER_RE = _compilar_patron_terminos(EXCLUSIONES_MUJER)
EXCLUSIONES_ZAPATILLAS_RE = _compilar_patron_terminos(EXCLUSIONES_ZAPATILLAS)
EXCLUSIONES_BLOQUEADOR_RE = re.compile(
    r"(?:\b(?:"
    + "|".join(re.escape(normalizar_texto(t)) for t in EXCLUSIONES_BLOQUEADOR)
    + r")\b|\b(?:10|15|20)\s*ml\b)"
)
EXCLUSIONES_DESODORANTE_RE = _compilar_patron_terminos(EXCLUSIONES_DESODORANTE)


def cargar_json(ruta, defecto):
    if os.path.exists(ruta):
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    return defecto


def guardar_json(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def enviar_telegram(mensaje, imagen_url=None):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("[ALERTA LOCAL]", mensaje, flush=True)
        return
    try:
        if imagen_url and imagen_url.startswith("http"):
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto",
                json={
                    "chat_id": TELEGRAM_CHAT_ID,
                    "photo": imagen_url,
                    "caption": mensaje,
                    "parse_mode": "HTML",
                },
                timeout=15,
            )
        else:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                json={
                    "chat_id": TELEGRAM_CHAT_ID,
                    "text": mensaje,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": False,
                },
                timeout=15,
            )
    except Exception as e:
        print("Error enviando a Telegram:", e, flush=True)


def enviar_gmail(asunto, cuerpo_html):
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        return
    try:
        msg = MIMEText(cuerpo_html, "html", "utf-8")
        msg["Subject"] = asunto
        msg["From"] = GMAIL_USER
        msg["To"] = GMAIL_USER
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            s.sendmail(GMAIL_USER, [GMAIL_USER], msg.as_string())
        print("Resumen enviado por Gmail.", flush=True)
    except Exception as e:
        print("Error enviando Gmail:", e, flush=True)


def limpiar_precio(texto):
    if not texto:
        return None
    limpio = re.sub(r"[^\d.]", "", str(texto).replace(",", ""))
    try:
        return float(limpio) if limpio else None
    except ValueError:
        return None


def es_url_imagen_valida(url):
    return isinstance(url, str) and url.strip().startswith(("http://", "https://"))


def normalizar_url_canonica(url):
    """Elimina parámetros de tracking (ej. sponsoredClickData, utm_*) para deduplicar mejor."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlsplit(url.strip())
        q_pairs = [
            (k, v)
            for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in PARAMS_TRACKING and not k.lower().startswith("utm_")
        ]
        new_query = urllib.parse.urlencode(q_pairs)
        return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), new_query, ""))
    except Exception:
        return url.strip()


def es_url_ignorada(url):
    u = str(url or "").lower()
    return any(p in u for p in URLS_IGNORADAS)


def es_banner_o_tc(texto, url=""):
    if es_url_ignorada(url):
        return True
    t = normalizar_texto(texto)
    return any(pat.search(t) for pat in BANNERS_O_TC_PATTERNS)


CODIGOS_CUPON_IGNORADOS = {
    "DEL", "CON", "POR", "DESDE", "WEB", "APP", "PARA", "EXCLUSIVO", "ONLINE",
    "GRATIS", "AQUI", "EN", "DE", "EL", "LA", "LOS", "LAS", "UN", "UNA", "MAS",
    "TUS", "VER", "SOLO", "ESTE", "ESTA", "VALIDO", "PROMOCIONAL", "CUPON",
    "CODIGO", "COMPRAS", "COMPRA", "SIN", "MINIMO", "HASTA",
}

PATRONES_CUPON_TEXTO = [
    re.compile(r"cup[oó]n\s+[A-Z0-9][A-Z0-9_-]{2,20}(?:\s+desde\s*S/?\s*[\d,]+\.?\d*)?", re.IGNORECASE),
    re.compile(r"obt[eé]n\s*S/?\s*[\d,]+\.?\d*\s+por\s+compras?\s+desde\s*S/?\s*[\d,]+\.?\d*(?:\s+usando\s+[A-Za-z0-9_-]{3,20})?", re.IGNORECASE),
    re.compile(r"c[oó]digo\s+promocional[^.\n]{0,60}", re.IGNORECASE),
    re.compile(r"\busando\s+(?:el\s+cup[oó]n\s+|el\s+c[oó]digo\s+)?[A-Z][A-Z0-9_-]{2,20}\b"),
]


def es_texto_cupon(texto):
    t = str(texto or "").strip()
    if len(t) < 8 or len(t) > 260:
        return False
    return any(pat.search(t) for pat in PATRONES_CUPON_TEXTO) or es_banner_o_tc(t)


def extraer_codigo_cupon(texto):
    t = str(texto or "")
    for pat in (
        re.compile(r"\bcup[oó]n\s+([A-Z0-9][A-Z0-9_-]{2,20})\b", re.IGNORECASE),
        re.compile(r"\bc[oó]digo(?:\s+promocional)?\s*:?\s*([A-Z0-9][A-Z0-9_-]{2,20})\b", re.IGNORECASE),
        re.compile(r"\busando\s+(?:el\s+cup[oó]n\s+|el\s+c[oó]digo\s+)?([A-Z][A-Z0-9_-]{2,20})\b"),
    ):
        for m in pat.finditer(t):
            cand = m.group(1).upper().strip(".,;:()")
            if cand in CODIGOS_CUPON_IGNORADOS:
                continue
            # Evitar falsos positivos como palabras comunes en minúsculas
            if re.search(r"\d", cand) or m.group(1).isupper():
                return cand
    return ""


def limpiar_resumen_cupon(texto):
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    t = re.sub(r"\s*(?:ver\s+t&c|t[eé]rminos\s+y\s+condiciones|compra\s+aqu[ií])\.?", "", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t).strip(" .-")[:180]


def extraer_cupones_de_texto(texto, tienda, url=""):
    """Extrae cupones/promociones tanto de banners completos como embebidos en tarjetas de producto."""
    resultados = []
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    if not t:
        return resultados

    url_limpia = url if es_url_imagen_valida(url) else ""

    # 1. Frases explícitas de cupón embebidas (ej. Inkafarma "CUPÓN GRATI35 DESDE S/199 ...")
    for pat in (
        re.compile(r"cup[oó]n\s+[A-Z0-9][A-Z0-9_-]{2,20}(?:\s+desde\s*S/?\s*[\d,]+\.?\d*)?", re.IGNORECASE),
        re.compile(r"obt[eé]n\s*S/?\s*[\d,]+\.?\d*\s+por\s+compras?\s+desde\s*S/?\s*[\d,]+\.?\d*(?:\s+usando\s+[A-Z0-9][A-Z0-9_-]{2,20})?", re.IGNORECASE),
    ):
        for m in pat.finditer(t):
            resumen = limpiar_resumen_cupon(m.group(0))
            codigo = extraer_codigo_cupon(resumen)
            if resumen and (codigo or "compras desde" in normalizar_texto(resumen) or "desde s/" in normalizar_texto(resumen)):
                resultados.append({
                    "tienda": tienda,
                    "texto": resumen,
                    "codigo": codigo,
                    "url": url_limpia,
                })

    # 2. Si todo el texto es un banner/T&C independiente y no se extrajo ya en (1)
    if not resultados and len(t) <= 220 and es_texto_cupon(t):
        resumen = limpiar_resumen_cupon(t)
        codigo = extraer_codigo_cupon(resumen)
        if resumen and (codigo or re.search(r"c[oó]digo\s+promocional|por\s+compras?\s+desde", resumen, flags=re.IGNORECASE)):
            resultados.append({
                "tienda": tienda,
                "texto": resumen,
                "codigo": codigo,
                "url": url_limpia,
            })

    return resultados


def deduplicar_cupones(cupones):
    unicos = {}
    for c in cupones:
        if not isinstance(c, dict):
            continue
        tienda = str(c.get("tienda") or "").strip()
        texto = limpiar_resumen_cupon(c.get("texto", ""))
        codigo = str(c.get("codigo") or "").strip().upper()
        url = str(c.get("url") or "").strip()
        if url and not url.startswith(("http://", "https://")):
            url = ""
        if not tienda or not texto:
            continue
        clave = (normalizar_texto(tienda), codigo if codigo else normalizar_texto(texto)[:80])
        prev = unicos.get(clave)
        if prev is None:
            unicos[clave] = {"tienda": tienda, "texto": texto, "codigo": codigo, "url": url}
        else:
            # Preferir registro con URL válida o texto más completo
            if (not prev["url"] and url) or (len(texto) > len(prev["texto"]) and len(texto) <= 180):
                unicos[clave] = {
                    "tienda": tienda,
                    "texto": texto if len(texto) >= len(prev["texto"]) else prev["texto"],
                    "codigo": codigo or prev["codigo"],
                    "url": url or prev["url"],
                }
    return list(unicos.values())


def limpiar_texto_promos(texto):
    """Elimina frases de cupones, delivery gratis, ahorros, '2do a X%' y 'bajo su precio habitual'."""
    t = str(texto or "")
    # Promociones condicionadas ("2do a 70%", "2da a 50%", "2do al 50%", "segunda unidad", "llevando 2")
    t = re.sub(
        r"\b(?:2d[oa]|segund[ao]\s+unidad)\s*(?:a|al)?\s*\d{1,2}\s*%",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"\bllevando\s+\d+[^.,;]{0,25}?\d{1,2}\s*%",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    # Knasta: "S/10.20 bajo su precio habitual" (incluso pegado o truncado) y "S/7 de descuento/menos/ahorro"
    t = re.sub(
        r"S/\s*\d+(?:[.,]\d+)?\s*bajo\s+su\s+prec\w*(?:\s+habit\w*)?",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"S/\s*\d+(?:[.,]\d+)?\s*(?:de\s+descuento|menos|ahorro)\b",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    # Knasta aumentos: "Subió S/3..."
    t = re.sub(
        r"\b(?:subi[oó]|aument[oó])\s*S/\s*\d+(?:[.,]\d+)?",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    # Cupones, delivery, envío, gratis con "DESDE S/ ..."
    t = re.sub(
        r"(?:cup[oó]n|delivery|env[ií]o|despacho|gratis)[^.,;]{0,40}?\bdesde\s*S/?\s*[\d,]+\.?\d*",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    # "DESDE S/ 189" o "DESDE S/ 199" suelto (típico monto mínimo de delivery/cupón en Inkafarma)
    t = re.sub(r"\bdesde\s*S/?\s*(?:189|199)(?:\.00)?\b", " ", t, flags=re.IGNORECASE)
    # "por compras desde S/ ...", "compras mayores a S/ ..."
    t = re.sub(
        r"(?:por\s+)?compras?\s+(?:desde|mayores?\s+a)\s*S/?\s*[\d,]+\.?\d*",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    # "obtén S/ 100", "recibe S/ 50"
    t = re.sub(r"\b(?:obt[eé]n|recibe)\s*S/?\s*[\d,]+\.?\d*", " ", t, flags=re.IGNORECASE)
    # "bajó S/ ...", "ahorro S/ ..."
    t = re.sub(
        r"\b(?:baj[oó]|ahorr[ao])(?:\s+hasta)?\s*S/?\s*[\d,]+\.?\d*",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    # Cuotas: "12 cuotas de S/ 25.00" o "6 x S/ 30"
    t = re.sub(
        r"\d+\s*(?:cuotas?|x)\s*(?:de|sin\s*inter[eé]s)?\s*S/?\s*[\d,]+\.?\d*",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    return t


def extraer_precios_y_descuento(texto, precio_tachado=None, fuente=""):
    """
    Extrae (precio_actual, precio_lista, descuento, precios_count) evitando falsos descuentos por
    cupones, delivery, promos '2do a X%' o montos 'bajo su precio habitual'.
    """
    texto_limpio = limpiar_texto_promos(texto)

    # Prioridad 1: Par exacto junto al porcentaje del mismo producto (ej. Triathlon: "S/159.90 -20% S/199.90")
    m_par = re.search(
        r"S/\s*([\d,]+\.?\d*)\s*-\s*(\d{1,2})\s*%\s*(?:S/\s*([\d,]+\.?\d*))?",
        texto_limpio,
    )
    if (
        m_par
        and fuente != "Inkafarma"
        and len(re.findall(r"-\s*\d{1,2}\s*%", texto_limpio)) == 1
        and not re.search(r"\bantes\s+S/", texto_limpio, flags=re.IGNORECASE)
        and not re.search(r"exclusivo\s+con\s+sip", texto_limpio, flags=re.IGNORECASE)
    ):
        p_act = limpiar_precio(m_par.group(1))
        d_par = int(m_par.group(2))
        p_lst = limpiar_precio(m_par.group(3)) if m_par.group(3) else None
        if p_act and p_act > 1.0 and 0 < d_par <= 90:
            if p_lst and p_lst > p_act:
                return p_act, p_lst, d_par, 2
            return p_act, None, d_par, 1

    # Prioridad 2: Formato Knasta con "Antes S/ X"
    m_antes = re.search(r"\bantes\s+S/\s*(\d+(?:[.,]\d+)?)", texto_limpio, flags=re.IGNORECASE)
    precio_anterior_antes = limpiar_precio(m_antes.group(1)) if m_antes else None

    if m_antes and precio_anterior_antes:
        texto_antes = texto_limpio[:m_antes.start()]
        precios_antes = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto_antes)]
        precios_antes = [p for p in precios_antes if p and p > 1.0]
        if not precios_antes:
            return None, None, 0, 0
        precio_actual = precios_antes[0]
        if precio_anterior_antes <= precio_actual:
            return precio_actual, None, 0, len(precios_antes)
        precio_lista = precio_anterior_antes
        precios_count = len(precios_antes) + 1
    else:
        precios = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto_limpio)]
        precios = [p for p in precios if p and p > 1.0]
        if not precios:
            return None, None, 0, 0
        precios_count = len(set(round(p, 2) for p in precios))
        precio_actual = min(precios)
        precio_lista = None
        if precio_tachado and precio_tachado > precio_actual:
            precio_lista = float(precio_tachado)
        else:
            m_reg = re.search(
                r"precio\s+(?:regular|normal|lista)\s*:?\s*S/\s*([\d,]+\.?\d*)",
                texto_limpio,
                flags=re.IGNORECASE,
            )
            if m_reg:
                p_reg = limpiar_precio(m_reg.group(1))
                if p_reg and p_reg > precio_actual:
                    precio_lista = p_reg

    # Badges explícitos de porcentaje (-34%, -37%, 30% dscto, 30% off)
    descuentos_explicitos = [
        int(m) for m in re.findall(r"-\s*(\d{1,2})\s*%", texto_limpio)
    ] + [
        int(m) for m in re.findall(r"\b(\d{1,2})\s*%\s*(?:dscto|dcto|desc|descuento|off)\b", texto_limpio, flags=re.IGNORECASE)
    ]
    descuentos_explicitos = [d for d in descuentos_explicitos if 0 < d <= 90]
    descuento_badge = max(descuentos_explicitos) if descuentos_explicitos else 0

    descuento_tachado = 0
    if precio_lista and precio_lista > precio_actual:
        calc = round((1 - precio_actual / precio_lista) * 100)
        if 0 < calc <= 90:
            descuento_tachado = calc

    # Si no hay badge explícito ni precio tachado/regular real, NO inventar descuento
    descuento = max(descuento_badge, descuento_tachado)
    if descuento <= 0:
        return precio_actual, None, 0, precios_count

    return precio_actual, precio_lista, descuento, precios_count


def es_combo(titulo):
    t = normalizar_texto(titulo)
    t_sin_kit_limpieza = re.sub(r"\bkit\s+de\s+limpieza\b", "", t)
    return bool(PALABRAS_COMBO_RE.search(t_sin_kit_limpieza))


def detectar_tipo_precio(texto):
    t = normalizar_texto(texto)
    for p in PALABRAS_TARJETA:
        p_norm = normalizar_texto(p)
        if p_norm in ("sip", "oh!", "cmr", "bcp", "bbva"):
            if re.search(rf"\b{re.escape(p_norm)}(?:\b|(?=\s|$))", t):
                return "tarjeta"
        elif p_norm in t:
            return "tarjeta"
    if any(normalizar_texto(p) in t for p in PALABRAS_ONLINE):
        return "online"
    return "normal"


def es_precio_tarjeta(texto):
    return detectar_tipo_precio(texto) == "tarjeta"


def es_basura_general(titulo, url=""):
    texto = normalizar_texto(f"{titulo or ''} {url or ''}")
    return bool(EXCLUSIONES_GENERALES_RE.search(texto))


def es_producto_mujer(titulo, url=""):
    texto = normalizar_texto(f"{titulo or ''} {url or ''}")
    if EXCLUSIONES_MARCAS_FEMENINAS_RE.search(texto):
        return True
    if not EXCLUSIONES_MUJER_RE.search(texto):
        return False
    # No bloquear productos unisex ni de hombre que mencionen ambos
    if re.search(r"\b(unisex|hombre|hombres|men|man)\b", texto):
        return False
    return True


def es_excluido_categoria(nombre_categoria, titulo, url=""):
    texto = normalizar_texto(f"{titulo or ''} {url or ''}")
    cat = normalizar_texto(nombre_categoria)
    if "zapatilla" in cat:
        return bool(EXCLUSIONES_ZAPATILLAS_RE.search(texto))
    if "bloqueador" in cat or "solar" in cat:
        return bool(EXCLUSIONES_BLOQUEADOR_RE.search(texto))
    if "desodorante" in cat:
        return bool(EXCLUSIONES_DESODORANTE_RE.search(texto))
    return False


def normalizar_imagen_url(img_url, base_url=""):
    if not img_url:
        return ""
    img_url = img_url.strip()
    if not img_url or img_url.startswith("data:"):
        return ""
    if img_url.startswith("//"):
        return "https:" + img_url
    if img_url.startswith("http://") or img_url.startswith("https://"):
        return img_url
    if base_url:
        return base_url.rstrip("/") + "/" + img_url.lstrip("/")
    return ""


def clave_titulo_precio(titulo, precio):
    """Clave normalizada (título limpio sin prefijo de tienda + precio redondeado) para deduplicar."""
    t = normalizar_texto(titulo or "")
    t = re.sub(
        r"^(?:wong|metro|plazavea|plaza\s+vea|platanitos|shopstar|oechsle|falabella|saga\s+falabella|ripley|tottus|promart|inkafarma|mifarma|bata|adidas|puma|nike|marathon|triathlon|knasta|compy)\b\s*",
        "",
        t,
    )
    t = re.sub(r"^su\s+mejor\s+precio\s+", "", t)
    t = re.sub(r"s/\s*[\d,]+\.?\d*", " ", t)
    t = re.sub(r"-?\s*\d{1,2}\s*%", " ", t)
    t = re.sub(r"\b(patrocinado|retira\s+manana|retira\s+mañana|agregar\s+al\s+carrito|regalo\s+por\s+compra|ver\s+producto|de\s+descuento|antes|bajo\s+su\s+precio(?:\s+habitual)?)\b", " ", t)
    t = re.sub(r"\bpor\s+[a-z0-9 ]+$", " ", t)
    t = re.sub(r"[^a-z0-9ñ ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()[:80]
    return (t, round(float(precio or 0)))


def calcular_ahorro_soles(precio, descuento, precio_lista=None):
    if precio_lista and precio_lista > precio:
        return round(precio_lista - precio, 2)
    if 0 < descuento < 100:
        precio_original_est = precio / (1 - descuento / 100.0)
        return round(precio_original_est - precio, 2)
    return 0.0


def cumple_regla_oferta(precio, descuento, es_combo_flag=False, tope_global=PRECIO_MAX_GLOBAL):
    if precio <= 1.0 or precio > tope_global or descuento > 90:
        return False
    if descuento >= 70:
        return True
    if es_combo_flag and descuento >= 40:
        return True
    if descuento >= 50:
        return True
    return False


def procesar_comandos_gemini():
    """Lee mensajes nuevos en Telegram para actualizar config.json o responder consultas."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID or not GEMINI_API_KEY:
        return

    offset = 0
    if os.path.exists(ARCHIVO_OFFSET):
        try:
            offset = int(open(ARCHIVO_OFFSET).read().strip() or "0")
        except ValueError:
            offset = 0

    try:
        r = requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates",
            params={"offset": offset, "timeout": 5},
            timeout=15,
        )
        updates = r.json().get("result", [])
    except Exception as e:
        print("Error leyendo updates de Telegram:", e, flush=True)
        return

    mensajes = []
    nuevo_offset = offset
    for u in updates:
        nuevo_offset = max(nuevo_offset, u["update_id"] + 1)
        msg = u.get("message", {})
        if str(msg.get("chat", {}).get("id")) == str(TELEGRAM_CHAT_ID) and msg.get("text"):
            txt = msg["text"].strip()
            if txt.lower() not in ["/start", "hola"]:
                mensajes.append(txt)

    with open(ARCHIVO_OFFSET, "w") as f:
        f.write(str(nuevo_offset))

    if not mensajes:
        return

    config_actual = cargar_json(
        ARCHIVO_CONFIG,
        {
            "descuento_minimo_porcentaje": 20,
            "precio_maximo_global": PRECIO_MAX_GLOBAL,
            "limite_ofertas": LIMITE_OFERTAS,
            "productos_clave": [],
        },
    )
    ofertas_guardadas = cargar_json(ARCHIVO_OFERTAS, [])[:15]
    solicitud = " | ".join(mensajes)

    try:
        from google import genai
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = f"""Eres el asistente de un bot cazador de ofertas en Perú.
Configuración actual: {json.dumps(config_actual, ensure_ascii=False)}
Últimas 15 ofertas guardadas: {json.dumps(ofertas_guardadas, ensure_ascii=False)}

Mensaje del usuario en Telegram: "{solicitud}"

Si el usuario pide CAMBIAR productos, categorías, keywords o precios máximos, devuelve:
{{"accion": "config", "config": <nuevo_config_json>, "respuesta": "<confirmación breve>"}}
Si el usuario hace una PREGUNTA (ej. qué bloqueador está más barato), devuelve:
{{"accion": "chat", "respuesta": "<respuesta breve y útil>"}}

Devuelve ÚNICAMENTE JSON válido sin markdown."""
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        data = json.loads(resp.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        if data.get("accion") == "config" and data.get("config"):
            guardar_json(ARCHIVO_CONFIG, data["config"])
        enviar_telegram(f"🤖 {data.get('respuesta', 'Listo.')}")
    except Exception as e:
        print("Error Gemini comandos:", e, flush=True)


def buscar_vtex(tienda, dominio, keyword):
    """Consulta la API pública interna de tiendas VTEX (Bata) sin Playwright."""
    print(f"[VTEX] Buscando en {tienda} ({keyword})...", flush=True)
    items = []
    url = f"https://{dominio}/api/catalog_system/pub/products/search/{urllib.parse.quote(keyword)}?_from=0&_to=15"
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code not in (200, 206):
            return items
        for prod in r.json():
            nombre = prod.get("productName", "")
            link = prod.get("link", "")
            skus = prod.get("items", [])
            if not skus:
                continue
            oferta = skus[0].get("sellers", [{}])[0].get("commertialOffer", {})
            precio = float(oferta.get("Price") or 0)
            precio_lista = float(oferta.get("ListPrice") or precio)
            if precio <= 1.0:
                continue
            descuento = round((1 - precio / precio_lista) * 100) if precio_lista > precio else 0
            imgs = skus[0].get("images", [])
            raw_img = imgs[0].get("imageUrl", "") if imgs else ""
            imagen_url = normalizar_imagen_url(raw_img, f"https://{dominio}")
            if not es_url_imagen_valida(imagen_url):
                continue
            tipo_precio = detectar_tipo_precio(nombre)
            items.append({
                "fuente": tienda,
                "titulo": nombre[:140],
                "precio": precio,
                "precio_lista": precio_lista if precio_lista > precio else None,
                "precio_tarjeta": precio if tipo_precio == "tarjeta" else None,
                "solo_tarjeta": tipo_precio == "tarjeta",
                "tipo_precio": tipo_precio,
                "descuento": max(0, descuento),
                "url": normalizar_url_canonica(link),
                "imagen": imagen_url,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            })
        print(f"{tienda} ({keyword}): {len(items)} productos vía API", flush=True)
    except Exception as e:
        print(f"Error {tienda} ({keyword}):", e, flush=True)
    return items


def extraer_tarjetas(page, fuente, base_url, cupones_out=None):
    # Scroll de 6 pasos de 900px en tiendas grandes para cargar más productos sin volver lento el workflow
    tiendas_scroll_largo = {"Knasta", "Compy", "Marathon", "Adidas", "Puma", "Inkafarma"}
    es_largo = fuente in tiendas_scroll_largo
    step_px = 900 if es_largo else 800
    max_pasos = 6 if es_largo else 3
    max_scroll_px = 5400 if es_largo else 2400
    wait_step_ms = 180 if es_largo else 200
    page.evaluate(
        f"""async () => {{
            const step = {step_px};
            const maxScroll = Math.min(Math.max((document.body && document.body.scrollHeight) || 0, {step_px}), {max_scroll_px});
            let pasos = 0;
            for (let y = step; y <= maxScroll && pasos < {max_pasos}; y += step, pasos++) {{
                window.scrollTo(0, y);
                await new Promise(r => setTimeout(r, {wait_step_ms}));
            }}
        }}"""
    )
    page.wait_for_timeout(400 if es_largo else 500)

    # Capturar banners superiores de cupones/promociones (ej. Nike NIKE100) sin mezclarlos con productos
    if cupones_out is not None:
        try:
            banners = page.eval_on_selector_all(
                "header a, nav a, [role='banner'] a, [role='banner'] div, .top-banner, .promo-banner, a",
                r"""els => els.map(e => {
                    const txt = (e.innerText || '').replace(/\s+/g, ' ').trim();
                    const href = e.tagName === 'A'
                        ? (e.getAttribute('href') || '')
                        : ((e.querySelector('a[href]') || {}).getAttribute ? e.querySelector('a[href]').getAttribute('href') || '' : '');
                    return { text: txt, href };
                }).filter(x => x.text.length >= 10 && x.text.length <= 220 && /cup[oó]n|usando\s+[A-Z0-9]|obt[eé]n\s*S\/|c[oó]digo\s+promocional|ver\s+t&c/i.test(x.text)).slice(0, 20)""",
            )
            for b in banners:
                b_href = b.get("href") or ""
                if b_href and not b_href.startswith("http"):
                    b_href = base_url.rstrip("/") + "/" + b_href.lstrip("/")
                b_href = normalizar_url_canonica(b_href) if b_href else base_url
                cupones_out.extend(extraer_cupones_de_texto(b["text"], fuente, b_href))
        except Exception:
            pass

    selector_tarjetas = "li.product-item, .product-item-info" if fuente == "Triathlon" else "article, div, li"
    tarjetas = page.eval_on_selector_all(
        selector_tarjetas,
        r"""els => {
            const isRealImg = (u) => {
                if (!u) return false;
                const v = u.trim();
                return v && !v.startsWith('data:') && !/placeholder|spacer|blank\.gif|loading/i.test(v);
            };
            const pickImg = (card) => {
                const imgs = Array.from(card.querySelectorAll('img'));
                for (const img of imgs) {
                    const srcset = img.getAttribute('srcset') || img.getAttribute('data-srcset') || '';
                    const firstSrcset = srcset.split(',')[0].trim().split(/\s+/)[0] || '';
                    const candidates = [
                        img.currentSrc,
                        img.getAttribute('src'),
                        img.getAttribute('data-src'),
                        img.getAttribute('data-original'),
                        img.getAttribute('data-lazy-src'),
                        firstSrcset,
                    ];
                    for (const c of candidates) {
                        if (isRealImg(c)) return c.trim();
                    }
                }
                return '';
            };
            const pickTachado = (card) => {
                const nodes = Array.from(card.querySelectorAll('del, s, strike, span, div, p'));
                for (const n of nodes) {
                    if (n.children.length > 2) continue;
                    const t = (n.innerText || '').trim();
                    if (!/S\/\s*[\d,]+/.test(t) || t.length > 25) continue;
                    const tag = n.tagName;
                    const deco = (window.getComputedStyle(n).textDecorationLine || '').toLowerCase();
                    if (tag === 'DEL' || tag === 'S' || tag === 'STRIKE' || deco.includes('line-through')) {
                        return t;
                    }
                }
                return '';
            };
            const hasTarjetaMeta = (card) => {
                const reMeta = /\b(sip|oh!?|agora|cmr|exclusivo\s+con\s+sip)\b/i;
                const nodes = card.querySelectorAll('img, span, div, p, i, svg');
                for (const n of nodes) {
                    const attrs = [
                        n.getAttribute('alt') || '',
                        n.getAttribute('title') || '',
                        n.getAttribute('src') || '',
                        typeof n.className === 'string' ? n.className : '',
                    ].join(' ');
                    if (reMeta.test(attrs)) return true;
                }
                return false;
            };
            return els.filter(e => {
                if (e.closest('header, nav, [role="banner"], .top-banner, .promo-banner')) return false;
                if (e.querySelectorAll('article, li.product-item').length > 1) return false;
                return true;
            }).map(e => {
                const txt = (e.innerText || '').replace(/\s+/g, ' ').trim();
                const a = e.querySelector('a[href]');
                return {
                    text: txt,
                    href: a ? (a.getAttribute('href') || '') : '',
                    img: pickImg(e),
                    tachado: pickTachado(e),
                    tarjetaMeta: hasTarjetaMeta(e),
                    hasSoles: /S\/\s*[\d,]+/.test(txt)
                };
            }).filter(x => x.hasSoles && x.href && x.text.length >= 20 && x.text.length <= 350);
        }""",
    )
    items_por_url = {}
    for el in tarjetas:
        texto = el["text"]
        href = el["href"]
        if not href.startswith("http"):
            href = base_url.rstrip("/") + "/" + href.lstrip("/")
        href = normalizar_url_canonica(href)

        if cupones_out is not None:
            cupones_out.extend(extraer_cupones_de_texto(texto, fuente, href))

        if es_banner_o_tc(texto, href):
            continue

        imagen_url = normalizar_imagen_url(el.get("img", ""), base_url)
        if not es_url_imagen_valida(imagen_url):
            continue

        if href in items_por_url:
            if not es_url_imagen_valida(items_por_url[href]["imagen"]) and es_url_imagen_valida(imagen_url):
                items_por_url[href]["imagen"] = imagen_url
            continue

        precio_tachado = limpiar_precio(el.get("tachado", ""))
        precio_actual, precio_lista, descuento, precios_count = extraer_precios_y_descuento(texto, precio_tachado, fuente=fuente)
        if not precio_actual or descuento <= 0:
            continue

        tipo_precio = detectar_tipo_precio(texto)
        if el.get("tarjetaMeta") or (fuente == "Inkafarma" and precios_count >= 3):
            tipo_precio = "tarjeta"

        items_por_url[href] = {
            "imagen": imagen_url,
            "fuente": fuente,
            "titulo": texto[:140],
            "precio": precio_actual,
            "precio_lista": precio_lista,
            "precio_tarjeta": precio_actual if tipo_precio == "tarjeta" else None,
            "solo_tarjeta": tipo_precio == "tarjeta",
            "tipo_precio": tipo_precio,
            "descuento": descuento,
            "url": href,
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
    return list(items_por_url.values())


def formatear_etiquetas_telegram(item):
    etiquetas = []
    tipo = item.get("tipo_precio", "normal")
    if tipo == "tarjeta":
        if re.search(r"\bsip\b", normalizar_texto(item.get("titulo", ""))):
            etiquetas.append("💳 Con Sip/Tarjeta")
        else:
            etiquetas.append("💳 Con Tarjeta")
    elif tipo == "online":
        etiquetas.append("🌐 Precio Online")
    if item.get("es_combo"):
        etiquetas.append("📦 Combo/Pack")
    return f"\n<b>Tipo:</b> {' · '.join(etiquetas)}" if etiquetas else ""


def construir_tareas_playwright(todas_kw):
    """Construye la lista optimizada de (fuente, kw_label, url, base) evitando duplicados y búsquedas irrelevantes."""
    tareas = []
    kw_farmacia = [kw for kw in todas_kw if any(p in normalizar_texto(kw) for p in ("bloqueador", "protector", "desodorante", "antitranspirante"))]
    kw_zapatillas = [kw for kw in todas_kw if "zapatilla" in normalizar_texto(kw)]

    # Agregadores principales (cubren Plaza Vea, Oechsle, Promart, Saga Falabella, etc.)
    for kw in todas_kw:
        q = urllib.parse.quote(kw)
        tareas.append(("Knasta", kw, f"https://knasta.pe/results?q={q}", "https://knasta.pe"))
        tareas.append(("Compy", kw, f"https://compy.pe/galeria?search={q}&pagesize=24&page=1&sort=search&view=list", "https://compy.pe"))
        tareas.append(("Tottus", kw, f"https://tottus.falabella.com.pe/tottus-pe/search?Ntt={q}", "https://tottus.falabella.com.pe"))

    # Paginación (página 2) y búsquedas específicas de alto valor en Knasta y Compy
    kw_pag2 = [kw for kw in ("bloqueador solar", "desodorante", "zapatillas") if kw in todas_kw] or todas_kw[:3]
    for kw in kw_pag2:
        q = urllib.parse.quote(kw)
        tareas.append(("Knasta", f"{kw} pág 2", f"https://knasta.pe/results?q={q}&page=2", "https://knasta.pe"))
        tareas.append(("Compy", f"{kw} pág 2", f"https://compy.pe/galeria?search={q}&pagesize=24&page=2&sort=search&view=list", "https://compy.pe"))

    for kw_extra in ("zapatillas running hombre", "zapatillas urbanas hombre", "protector solar facial", "desodorante pack"):
        if kw_extra not in todas_kw:
            q = urllib.parse.quote(kw_extra)
            tareas.append(("Knasta", kw_extra, f"https://knasta.pe/results?q={q}", "https://knasta.pe"))
            tareas.append(("Compy", kw_extra, f"https://compy.pe/galeria?search={q}&pagesize=24&page=1&sort=search&view=list", "https://compy.pe"))

    # Inkafarma: bloqueador solar, desodorante y packs/combos
    for kw in kw_farmacia:
        q = urllib.parse.quote(kw)
        tareas.append(("Inkafarma", kw, f"https://inkafarma.pe/buscador?keyword={q}", "https://inkafarma.pe"))

    # Tiendas deportivas directas: zapatillas
    for kw in kw_zapatillas:
        q = urllib.parse.quote(kw)
        tareas.append(("Adidas", kw, f"https://www.adidas.pe/search?q={q}", "https://www.adidas.pe"))
        tareas.append(("Puma", kw, f"https://pe.puma.com/search?q={q}&prefn1=gender&prefv1=Hombre%7CUnisex", "https://pe.puma.com"))
        tareas.append(("Triathlon", kw, f"https://www.triathlon.com.pe/catalogsearch/result/?q={q}", "https://www.triathlon.com.pe"))

    # Marathon: solo zapatillas de hombre
    tareas.append(
        ("Marathon", "zapatillas hombre", "https://www.marathon.store/pe/productos/hombre/zapatillas/c/HCAL", "https://www.marathon.store")
    )

    # Nike Perú: solo zapatillas de hombre y descuentos
    tareas.extend([
        ("Nike", "zapatillas hombre", "https://www.nike.com.pe/productos/calzado/zapatillas-hombre", "https://www.nike.com.pe"),
        ("Nike", "descuentos", "https://www.nike.com.pe/productos/descuentos", "https://www.nike.com.pe"),
    ])

    return tareas


def es_oferta_valida(o, descuento_minimo=20, tope_global=PRECIO_MAX_GLOBAL):
    """Valida si una oferta cumple todas las reglas de calidad (usado al guardar y limpiar ofertas.json)."""
    url = o.get("url", "")
    titulo = o.get("titulo", "")
    imagen = o.get("imagen", "")
    precio = float(o.get("precio") or 0)
    descuento = int(o.get("descuento") or 0)
    categoria = o.get("categoria", "")

    if not url or not es_url_imagen_valida(imagen):
        return False
    if es_banner_o_tc(titulo, url):
        return False
    if es_basura_general(titulo, url):
        return False
    if es_producto_mujer(titulo, url):
        return False

    titulo_norm = normalizar_texto(titulo)
    cat_norm = normalizar_texto(categoria)

    # Promos condicionadas ("2do a 70%", "2da a 50%", "segunda unidad", "llevando 2")
    if re.search(r"\b(?:2d[oa]|segund[ao]\s+unidad)\s*(?:a|al)?\s*\d{1,2}\s*%", titulo_norm):
        return False
    if re.search(r"\bllevando\s+\d+[^.,;]{0,25}?\d{1,2}\s*%", titulo_norm):
        return False

    # Tarjetas mezcladas de Triathlon (2 productos concatenados en el mismo bloque)
    if o.get("fuente") == "Triathlon" and (
        len(re.findall(r"s/\s*[\d,]+\.?\d*", titulo_norm)) >= 3
        or (len(re.findall(r"\b(?:adidas|puma|nike|reebok|asics|new balance|fila)\b", titulo_norm)) >= 2)
    ):
        return False

    if "desodorante" in cat_norm or "desodorante" in titulo_norm or "antitranspirante" in titulo_norm:
        if es_excluido_categoria("Desodorante", titulo, url):
            return False
    if "zapatilla" in cat_norm or "zapatilla" in titulo_norm:
        if es_excluido_categoria("Zapatillas", titulo, url):
            return False
    if "bloqueador" in cat_norm or "solar" in cat_norm:
        if es_excluido_categoria("Bloqueador solar", titulo, url):
            return False

    if "de aumento" in titulo_norm or "subio s/" in titulo_norm:
        return False
    if "bajo su prec" in titulo_norm or re.search(r"\bantes\s+s/", titulo_norm):
        p_re, _, d_re, _ = extraer_precios_y_descuento(titulo)
        if not p_re or abs(p_re - precio) > 0.5 or d_re < descuento_minimo:
            return False
    if precio <= 1.0 or precio > tope_global:
        return False
    if descuento < descuento_minimo or descuento > 90:
        return False
    return True


def deduplicar_y_ordenar(ofertas, descuento_minimo=20, tope_global=PRECIO_MAX_GLOBAL, limite=LIMITE_OFERTAS):
    """Deduplica por URL canónica y por (título limpio + precio redondeado), priorizando imagen válida."""
    def elegir_mejor(actual, nueva):
        if actual is None:
            return nueva
        score_a = (
            1 if es_url_imagen_valida(actual.get("imagen", "")) else 0,
            int(actual.get("descuento") or 0),
            -float(actual.get("precio") or 0),
        )
        score_n = (
            1 if es_url_imagen_valida(nueva.get("imagen", "")) else 0,
            int(nueva.get("descuento") or 0),
            -float(nueva.get("precio") or 0),
        )
        return nueva if score_n > score_a else actual

    por_url = {}
    for o in ofertas:
        if not es_oferta_valida(o, descuento_minimo=descuento_minimo, tope_global=tope_global):
            continue
        o["url"] = normalizar_url_canonica(o["url"])
        if not o.get("tipo_precio") or o.get("tipo_precio") == "normal":
            o["tipo_precio"] = detectar_tipo_precio(o.get("titulo", ""))
            o["solo_tarjeta"] = o["tipo_precio"] == "tarjeta"
        por_url[o["url"]] = elegir_mejor(por_url.get(o["url"]), o)

    por_titulo_precio = {}
    for o in por_url.values():
        clave = clave_titulo_precio(o.get("titulo", ""), o.get("precio", 0))
        por_titulo_precio[clave] = elegir_mejor(por_titulo_precio.get(clave), o)

    return sorted(
        por_titulo_precio.values(),
        key=lambda x: (-int(x.get("descuento") or 0), float(x.get("precio") or 999999)),
    )[:limite]


def main():
    procesar_comandos_gemini()

    config = cargar_json(ARCHIVO_CONFIG, {})
    descuento_minimo = int(config.get("descuento_minimo_porcentaje", 20))
    tope_global = float(config.get("precio_maximo_global", PRECIO_MAX_GLOBAL))
    limite_ofertas = int(config.get("limite_ofertas", LIMITE_OFERTAS))
    vistos = cargar_json(ARCHIVO_VISTOS, {})
    if isinstance(vistos, list):  # compatibilidad con versión anterior
        vistos = {}
    historial = cargar_json(ARCHIVO_HISTORIAL, {})
    grupos = config.get("productos_clave", [])

    # Reunimos todas las keywords únicas (hasta 6 para no demorar)
    todas_kw = []
    for g in grupos:
        for kw in g.get("keywords", [])[:2]:
            if kw not in todas_kw:
                todas_kw.append(kw)
    todas_kw = todas_kw[:6]

    ofertas = []
    cupones_detectados = cargar_json(ARCHIVO_CUPONES, [])
    if not isinstance(cupones_detectados, list):
        cupones_detectados = []
    # 1. Tienda directa rápida VTEX (sin navegador): Bata
    kw_bata = [kw for kw in todas_kw if "zapatilla" in normalizar_texto(kw)] or todas_kw
    for kw in kw_bata:
        ofertas.extend(buscar_vtex("Bata", "www.bata.pe", kw))

    # 2. Agregadores (Knasta, Compy) + tiendas directas (Tottus, Inkafarma, Adidas, Puma, Triathlon, Marathon, Nike)
    tareas_pw = construir_tareas_playwright(todas_kw)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="es-PE",
        )
        page = context.new_page()

        for fuente, kw_label, url, base in tareas_pw:
            print(f"[Playwright] Visitando {fuente} ({kw_label})...", flush=True)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(1800)
                encontrados = extraer_tarjetas(page, fuente, base, cupones_out=cupones_detectados)
                print(f"{fuente} ({kw_label}): {len(encontrados)} tarjetas", flush=True)
                ofertas.extend(encontrados)
            except Exception as e:
                print(f"Error {fuente} ({kw_label}):", e, flush=True)
        browser.close()

    cupones_finales = deduplicar_cupones(cupones_detectados)
    print(f"Total de ofertas leídas: {len(ofertas)} | Cupones detectados: {len(cupones_finales)}", flush=True)
    ofertas_guardadas = cargar_json(ARCHIVO_OFERTAS, [])
    alertas_nuevas = []
    crudas_por_tienda = Counter()
    sobrevivientes_por_tienda = Counter()
    hoy = datetime.now().strftime("%Y-%m-%d")

    for item in ofertas:
        fuente_item = item.get("fuente", "Desconocida")
        crudas_por_tienda[fuente_item] += 1
        precio = float(item.get("precio") or 0)
        url_item = normalizar_url_canonica(item.get("url", ""))
        item["url"] = url_item
        titulo_item = item.get("titulo", "")

        if precio <= 1.0 or precio > tope_global:
            continue
        if not es_url_imagen_valida(item.get("imagen", "")):
            continue
        if es_banner_o_tc(titulo_item, url_item):
            continue
        if es_basura_general(titulo_item, url_item):
            continue
        if es_producto_mujer(titulo_item, url_item):
            continue

        # Guardar historial de precios (solo productos reales válidos)
        puntos = historial.get(url_item, [])
        if not puntos or puntos[-1]["precio"] != precio or puntos[-1]["fecha"] != hoy:
            puntos.append({"fecha": hoy, "precio": precio})
            historial[url_item] = puntos[-30:]

        precio_max_hist = max(p["precio"] for p in historial[url_item])
        desc_hist = round((1 - precio / precio_max_hist) * 100) if precio_max_hist > precio else 0
        descuento = max(int(item.get("descuento") or 0), desc_hist)

        # Descartar descuentos irreales (> 90%) o sin descuento
        if descuento <= 0 or descuento > 90:
            continue

        item["precio"] = precio
        item["descuento"] = descuento
        item["precio_min_hist"] = min(p["precio"] for p in historial[url_item])
        item["precio_max_hist"] = precio_max_hist
        item["es_combo"] = es_combo(titulo_item)
        if item.get("tipo_precio") != "tarjeta":
            item["tipo_precio"] = detectar_tipo_precio(titulo_item)
        item["solo_tarjeta"] = item["tipo_precio"] == "tarjeta"
        precio_ref = max(
            p for p in (item.get("precio_lista") or 0, precio_max_hist) if p >= 0
        ) or None
        item["ahorro_soles"] = calcular_ahorro_soles(precio, descuento, precio_ref)

        titulo_norm = normalizar_texto(titulo_item)
        coincide_grupo = any(
            normalizar_texto(kw) in titulo_norm for g in grupos for kw in g.get("keywords", [])
        )

        # Super Gangas >= 70% en cualquier categoría (respetando tope global y limpieza de ruido)
        if descuento >= 70 and not coincide_grupo:
            if ("desodorante" in titulo_norm or "antitranspirante" in titulo_norm) and es_excluido_categoria("Desodorante", titulo_item, url_item):
                continue
            if "zapatilla" in titulo_norm and es_excluido_categoria("Zapatillas", titulo_item, url_item):
                continue
            item_ganga = {**item, "categoria": "🔥 Super Ganga (70%+)"}
            if not es_oferta_valida(item_ganga, descuento_minimo=descuento_minimo, tope_global=tope_global):
                continue
            sobrevivientes_por_tienda[fuente_item] += 1
            ultimo = vistos.get(url_item)
            baja_real_ganga = (
                ultimo is None
                or precio <= ultimo - 5.0
                or precio <= ultimo * 0.95
            )
            if baja_real_ganga:
                ofertas_guardadas.insert(0, item_ganga)
                linea_tipo = formatear_etiquetas_telegram(item_ganga)
                enviar_telegram(
                    f"<b>🚨 SUPER GANGA -{descuento}% en {item['fuente'].upper()}</b>\n"
                    f"{titulo_item}\n<b>Precio:</b> S/ {precio:.2f}{linea_tipo}\n"
                    f"<a href='{url_item}'>Ver producto</a>",
                    item.get("imagen"),
                )
                vistos[url_item] = precio
                alertas_nuevas.append(item_ganga)
            continue

        for g in grupos:
            if not any(normalizar_texto(kw) in titulo_norm for kw in g.get("keywords", [])):
                continue

            nombre_grupo = g["nombre"]
            if es_excluido_categoria(nombre_grupo, titulo_item, url_item):
                break

            tope_cat = float(g.get("precio_maximo", TOPES_CATEGORIA_DEFECTO.get(nombre_grupo, tope_global)))
            if item["es_combo"] and "precio_maximo_combo" in g:
                tope_cat = float(g["precio_maximo_combo"])
            elif item["es_combo"] and "bloqueador" in normalizar_texto(nombre_grupo):
                tope_cat = max(tope_cat, 200.0)
            tope_cat = min(tope_cat, tope_global)
            if precio > tope_cat:
                break

            ahorro_min = float(g.get("ahorro_minimo_soles", AHORRO_MIN_CATEGORIA_DEFECTO.get(nombre_grupo, 0.0)))
            if descuento >= descuento_minimo and item["ahorro_soles"] < ahorro_min:
                break

            categoria = "Combos 2x1 / Packs" if item["es_combo"] else nombre_grupo
            item_registro = {**item, "categoria": categoria}

            ultimo_precio_alertado = vistos.get(url_item)
            baja_real = (
                ultimo_precio_alertado is None
                or precio <= ultimo_precio_alertado - 5.0
                or precio <= ultimo_precio_alertado * 0.95
            )

            if descuento >= descuento_minimo and es_oferta_valida(item_registro, descuento_minimo=descuento_minimo, tope_global=tope_global):
                ofertas_guardadas.insert(0, item_registro)
                sobrevivientes_por_tienda[fuente_item] += 1

            if baja_real and cumple_regla_oferta(precio, descuento, item["es_combo"], tope_global):
                linea_tipo = formatear_etiquetas_telegram(item_registro)
                etiqueta_ganga = " 🚨 SUPER GANGA" if descuento >= 70 else ""
                msg = (
                    f"<b>🔥{etiqueta_ganga} {item['fuente'].upper()} ({categoria})</b>\n"
                    f"{titulo_item}\n"
                    f"<b>Precio:</b> S/ {precio:.2f}{linea_tipo}\n"
                    f"<b>Descuento:</b> {descuento}% (Ahorro aprox: S/ {item['ahorro_soles']:.2f})\n"
                    f"<a href='{url_item}'>Ver producto</a>"
                )
                enviar_telegram(msg, item.get("imagen"))
                vistos[url_item] = precio
                alertas_nuevas.append(item_registro)
            break

    ofertas_finales = deduplicar_y_ordenar(
        ofertas_guardadas,
        descuento_minimo=descuento_minimo,
        tope_global=tope_global,
        limite=limite_ofertas,
    )

    if alertas_nuevas:
        top5 = sorted(alertas_nuevas, key=lambda x: x["descuento"], reverse=True)[:5]
        html_top = "<h3>🔥 Top 5 Mejores Ofertas Detectadas</h3><ul>"
        for t in top5:
            html_top += f"<li><b>-{t['descuento']}%</b> | {t['fuente']} | S/ {t['precio']:.2f} - <a href='{t['url']}'>{t['titulo'][:70]}</a></li>"
        html_top += "</ul>"
        enviar_gmail(f"🔥 Top {len(top5)} Ofertas Reales - Cazador Perú", html_top)

    print("=== Resumen por tienda (crudas -> sobrevivieron filtros) ===", flush=True)
    for t in sorted(set(crudas_por_tienda) | set(sobrevivientes_por_tienda)):
        print(f"  - {t}: {crudas_por_tienda[t]} crudas -> {sobrevivientes_por_tienda[t]} válidas", flush=True)

    print(
        f"Alertas nuevas enviadas: {len(alertas_nuevas)} | Ofertas guardadas: {len(ofertas_finales)} | Cupones guardados: {len(cupones_finales)}",
        flush=True,
    )
    guardar_json(ARCHIVO_VISTOS, vistos)
    guardar_json(ARCHIVO_OFERTAS, ofertas_finales)
    guardar_json(ARCHIVO_HISTORIAL, historial)
    guardar_json(ARCHIVO_CUPONES, cupones_finales)


if __name__ == "__main__":
    main()
