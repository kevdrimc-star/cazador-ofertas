import json
import os
import re
import smtplib
import unicodedata
import urllib.parse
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

# Exclusiones generales (basura de otras categorías)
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
    # Niño/bebé
    "niño",
    "niña",
    "niños",
    "niñas",
    "infantil",
    "bebe",
    "kids",
    "toddler",
    "junior",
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

# Exclusiones para Desodorante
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
    "mascotas",
    "repuesto",
    "sachet",
    "mini",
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
    limpio = re.sub(r"[^\d.]", "", texto.replace(",", ""))
    try:
        return float(limpio) if limpio else None
    except ValueError:
        return None


def es_combo(titulo):
    t = normalizar_texto(titulo)
    t_sin_kit_limpieza = re.sub(r"\bkit\s+de\s+limpieza\b", "", t)
    return bool(PALABRAS_COMBO_RE.search(t_sin_kit_limpieza))


def detectar_tipo_precio(texto):
    t = normalizar_texto(texto)
    for p in PALABRAS_TARJETA:
        p_norm = normalizar_texto(p)
        if re.search(rf"\b{re.escape(p_norm)}", t) if p_norm in ("oh!", "cmr", "bcp", "bbva") else p_norm in t:
            return "tarjeta"
    if any(normalizar_texto(p) in t for p in PALABRAS_ONLINE):
        return "online"
    return "normal"


def es_precio_tarjeta(texto):
    return detectar_tipo_precio(texto) == "tarjeta"


def es_basura_general(titulo, url=""):
    texto = normalizar_texto(f"{titulo or ''} {url or ''}")
    return bool(EXCLUSIONES_GENERALES_RE.search(texto))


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
                "url": link,
                "imagen": imagen_url,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            })
        print(f"{tienda} ({keyword}): {len(items)} productos vía API", flush=True)
    except Exception as e:
        print(f"Error {tienda} ({keyword}):", e, flush=True)
    return items


def extraer_tarjetas(page, fuente, base_url):
    # Scroll corto (máximo 3 pasos hasta 2400px) para activar imágenes lazy-loaded sin demorar
    page.evaluate(
        """async () => {
            const step = 800;
            const maxScroll = Math.min(Math.max((document.body && document.body.scrollHeight) || 0, 800), 2400);
            let pasos = 0;
            for (let y = step; y <= maxScroll && pasos < 3; y += step, pasos++) {
                window.scrollTo(0, y);
                await new Promise(r => setTimeout(r, 200));
            }
        }"""
    )
    page.wait_for_timeout(500)
    tarjetas = page.eval_on_selector_all(
        "article, div, li",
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
            return els.map(e => {
                const txt = (e.innerText || '').replace(/\s+/g, ' ').trim();
                const a = e.querySelector('a[href]');
                return {
                    text: txt,
                    href: a ? (a.getAttribute('href') || '') : '',
                    img: pickImg(e),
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
        imagen_url = normalizar_imagen_url(el.get("img", ""), base_url)
        if href in items_por_url:
            if not items_por_url[href]["imagen"] and imagen_url:
                items_por_url[href]["imagen"] = imagen_url
            continue

        # Limpiar textos de ahorro/envío/cuotas antes de leer precios
        texto_limpio = re.sub(
            r"(baj[oó]|ahorr[ao]).*?(habitual|anterior|real)?",
            "",
            texto,
            flags=re.IGNORECASE,
        )
        texto_limpio = re.sub(
            r"\d+\s*(cuotas?|x)\s*(de|sin\s*inter[eé]s)?\s*S/\s*[\d,]+\.?\d*",
            "",
            texto_limpio,
            flags=re.IGNORECASE,
        )
        precios = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto_limpio)]
        precios = [p for p in precios if p and p > 1.0]
        if not precios:
            continue

        desc_match = re.search(r"-?\s*(\d{1,2})\s*%", texto)
        descuento = int(desc_match.group(1)) if desc_match else 0

        precio_actual = min(precios) if len(precios) == 2 else precios[0]
        precio_lista = max(precios) if len(precios) == 2 and max(precios) > min(precios) else None
        if descuento == 0 and precio_lista and precio_actual > 1.0:
            desc_calc = round((1 - precio_actual / precio_lista) * 100)
            if 0 < desc_calc <= 90:
                descuento = desc_calc

        tipo_precio = detectar_tipo_precio(texto)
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

    # Inkafarma: bloqueador solar, desodorante y packs/combos
    for kw in kw_farmacia:
        q = urllib.parse.quote(kw)
        tareas.append(("Inkafarma", kw, f"https://inkafarma.pe/buscador?keyword={q}", "https://inkafarma.pe"))

    # Tiendas deportivas directas: zapatillas
    for kw in kw_zapatillas:
        q = urllib.parse.quote(kw)
        tareas.append(("Adidas", kw, f"https://www.adidas.pe/search?q={q}", "https://www.adidas.pe"))
        tareas.append(("Puma", kw, f"https://pe.puma.com/search?q={q}", "https://pe.puma.com"))
        tareas.append(("Triathlon", kw, f"https://www.triathlon.com.pe/catalogsearch/result/?q={q}", "https://www.triathlon.com.pe"))

    # Marathon: categorías directas de zapatillas de adulto
    tareas.extend([
        ("Marathon", "zapatillas hombre", "https://www.marathon.store/pe/productos/hombre/zapatillas/c/HCAL", "https://www.marathon.store"),
        ("Marathon", "zapatillas mujer", "https://www.marathon.store/pe/productos/mujer/zapatillas/c/MCAL", "https://www.marathon.store"),
    ])

    # Nike Perú: categorías directas de zapatillas de adulto y descuentos
    tareas.extend([
        ("Nike", "zapatillas hombre", "https://www.nike.com.pe/productos/calzado/zapatillas-hombre", "https://www.nike.com.pe"),
        ("Nike", "zapatillas mujer", "https://www.nike.com.pe/productos/calzado/zapatillas-mujer", "https://www.nike.com.pe"),
        ("Nike", "descuentos", "https://www.nike.com.pe/productos/descuentos", "https://www.nike.com.pe"),
    ])

    return tareas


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
                encontrados = extraer_tarjetas(page, fuente, base)
                print(f"{fuente} ({kw_label}): {len(encontrados)} tarjetas", flush=True)
                ofertas.extend(encontrados)
            except Exception as e:
                print(f"Error {fuente} ({kw_label}):", e, flush=True)
        browser.close()

    print(f"Total de ofertas leídas: {len(ofertas)}", flush=True)
    ofertas_guardadas = cargar_json(ARCHIVO_OFERTAS, [])
    alertas_nuevas = []
    hoy = datetime.now().strftime("%Y-%m-%d")

    for item in ofertas:
        precio = float(item.get("precio") or 0)
        if precio <= 1.0 or precio > tope_global:
            continue
        if es_basura_general(item.get("titulo", ""), item.get("url", "")):
            continue

        # Guardar historial de precios
        puntos = historial.get(item["url"], [])
        if not puntos or puntos[-1]["precio"] != precio or puntos[-1]["fecha"] != hoy:
            puntos.append({"fecha": hoy, "precio": precio})
            historial[item["url"]] = puntos[-30:]

        precio_max_hist = max(p["precio"] for p in historial[item["url"]])
        desc_hist = round((1 - precio / precio_max_hist) * 100) if precio_max_hist > precio else 0
        descuento = max(int(item.get("descuento") or 0), desc_hist)

        # Descartar descuentos irreales (> 90%)
        if descuento > 90:
            continue

        item["precio"] = precio
        item["descuento"] = descuento
        item["precio_min_hist"] = min(p["precio"] for p in historial[item["url"]])
        item["precio_max_hist"] = precio_max_hist
        item["es_combo"] = es_combo(item["titulo"])
        if not item.get("tipo_precio"):
            item["tipo_precio"] = detectar_tipo_precio(item["titulo"])
        item["solo_tarjeta"] = item["tipo_precio"] == "tarjeta"
        precio_ref = max(
            p for p in (item.get("precio_lista") or 0, precio_max_hist) if p >= 0
        ) or None
        item["ahorro_soles"] = calcular_ahorro_soles(precio, descuento, precio_ref)

        titulo_norm = normalizar_texto(item["titulo"])
        coincide_grupo = any(
            normalizar_texto(kw) in titulo_norm for g in grupos for kw in g.get("keywords", [])
        )

        # Super Gangas >= 70% en cualquier categoría (respetando tope global y limpieza de ruido)
        if descuento >= 70 and not coincide_grupo:
            item_ganga = {**item, "categoria": "🔥 Super Ganga (70%+)"}
            ultimo = vistos.get(item["url"])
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
                    f"{item['titulo']}\n<b>Precio:</b> S/ {precio:.2f}{linea_tipo}\n"
                    f"<a href='{item['url']}'>Ver producto</a>",
                    item.get("imagen"),
                )
                vistos[item["url"]] = precio
                alertas_nuevas.append(item_ganga)
            continue

        for g in grupos:
            if not any(normalizar_texto(kw) in titulo_norm for kw in g.get("keywords", [])):
                continue

            nombre_grupo = g["nombre"]
            # Exclusiones específicas por categoría
            if es_excluido_categoria(nombre_grupo, item["titulo"], item["url"]):
                break

            # Tope por categoría (Bloqueador solar hasta S/ 200 si es combo/pack)
            tope_cat = float(g.get("precio_maximo", TOPES_CATEGORIA_DEFECTO.get(nombre_grupo, tope_global)))
            if item["es_combo"] and "precio_maximo_combo" in g:
                tope_cat = float(g["precio_maximo_combo"])
            elif item["es_combo"] and "bloqueador" in normalizar_texto(nombre_grupo):
                tope_cat = max(tope_cat, 200.0)
            tope_cat = min(tope_cat, tope_global)
            if precio > tope_cat:
                break

            # Descartar descuentos cuya diferencia real en soles sea mínima
            ahorro_min = float(g.get("ahorro_minimo_soles", AHORRO_MIN_CATEGORIA_DEFECTO.get(nombre_grupo, 0.0)))
            if descuento >= descuento_minimo and item["ahorro_soles"] < ahorro_min:
                break

            categoria = "Combos 2x1 / Packs" if item["es_combo"] else nombre_grupo
            item_registro = {**item, "categoria": categoria}

            # Evitar duplicados: solo volver a alertar si bajó >= S/ 5 o >= 5% respecto a la última alerta
            ultimo_precio_alertado = vistos.get(item["url"])
            baja_real = (
                ultimo_precio_alertado is None
                or precio <= ultimo_precio_alertado - 5.0
                or precio <= ultimo_precio_alertado * 0.95
            )

            if descuento >= descuento_minimo:
                ofertas_guardadas.insert(0, item_registro)

            if baja_real and cumple_regla_oferta(precio, descuento, item["es_combo"], tope_global):
                linea_tipo = formatear_etiquetas_telegram(item_registro)
                etiqueta_ganga = " 🚨 SUPER GANGA" if descuento >= 70 else ""
                msg = (
                    f"<b>🔥{etiqueta_ganga} {item['fuente'].upper()} ({categoria})</b>\n"
                    f"{item['titulo']}\n"
                    f"<b>Precio:</b> S/ {precio:.2f}{linea_tipo}\n"
                    f"<b>Descuento:</b> {descuento}% (Ahorro aprox: S/ {item['ahorro_soles']:.2f})\n"
                    f"<a href='{item['url']}'>Ver producto</a>"
                )
                enviar_telegram(msg, item.get("imagen"))
                vistos[item["url"]] = precio
                alertas_nuevas.append(item_registro)
            break

    # Deduplicar, limpiar y ordenar por mayor descuento desc y menor precio asc antes de recortar a [:1000]
    ofertas_unicas = {}
    for o in ofertas_guardadas:
        url_o = o.get("url")
        if not url_o:
            continue
        p = float(o.get("precio") or 0)
        d = int(o.get("descuento") or 0)
        if p <= 1.0 or p > tope_global or d < descuento_minimo or d > 90:
            continue
        if es_basura_general(o.get("titulo", ""), url_o):
            continue
        if not o.get("tipo_precio"):
            o["tipo_precio"] = "tarjeta" if o.get("solo_tarjeta") else detectar_tipo_precio(o.get("titulo", ""))
        prev = ofertas_unicas.get(url_o)
        if prev is None or (d, -p) >= (int(prev.get("descuento") or 0), -float(prev.get("precio") or 0)):
            ofertas_unicas[url_o] = o

    ofertas_finales = sorted(
        ofertas_unicas.values(),
        key=lambda x: (-int(x.get("descuento") or 0), float(x.get("precio") or 999999)),
    )[:limite_ofertas]

    # Top 5 del momento (por Gmail si está configurado)
    if alertas_nuevas:
        top5 = sorted(alertas_nuevas, key=lambda x: x["descuento"], reverse=True)[:5]
        html_top = "<h3>🔥 Top 5 Mejores Ofertas Detectadas</h3><ul>"
        for t in top5:
            html_top += f"<li><b>-{t['descuento']}%</b> | {t['fuente']} | S/ {t['precio']:.2f} - <a href='{t['url']}'>{t['titulo'][:70]}</a></li>"
        html_top += "</ul>"
        enviar_gmail(f"🔥 Top {len(top5)} Ofertas Reales - Cazador Perú", html_top)

    print(f"Alertas nuevas enviadas: {len(alertas_nuevas)} | Ofertas guardadas: {len(ofertas_finales)}", flush=True)
    guardar_json(ARCHIVO_VISTOS, vistos)
    guardar_json(ARCHIVO_OFERTAS, ofertas_finales)
    guardar_json(ARCHIVO_HISTORIAL, historial)


if __name__ == "__main__":
    main()
