import json
import os
import re
import smtplib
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

PALABRAS_COMBO = ["combo", "pack", "set ", "2x1", "3x2", "dúo", "duo", "kit ", "x2", "x3"]
PALABRAS_TARJETA = ["tarjeta", "oh!", "cmr", "ripley", "cencosud", "interbank", "bbva", "bcp"]
PALABRAS_EXCLUIDAS = [
    "laptop",
    "laptops",
    "macbook",
    "macbooks",
    "notebook",
    "notebooks",
    "teclado",
    "teclados",
]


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
        print("[ALERTA LOCAL]", mensaje)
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
        print("Error enviando a Telegram:", e)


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
        print("Resumen enviado por Gmail.")
    except Exception as e:
        print("Error enviando Gmail:", e)


def limpiar_precio(texto):
    if not texto:
        return None
    limpio = re.sub(r"[^\d.]", "", texto.replace(",", ""))
    try:
        return float(limpio) if limpio else None
    except ValueError:
        return None


def es_combo(titulo):
    t = titulo.lower()
    return any(p in t for p in PALABRAS_COMBO)


def es_precio_tarjeta(texto):
    t = texto.lower()
    return any(p in t for p in PALABRAS_TARJETA)


def es_excluido(titulo, url=""):
    texto = f"{titulo or ''} {url or ''}".lower()
    return any(p in texto for p in PALABRAS_EXCLUIDAS)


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


def cumple_regla_oferta(precio, descuento):
    if descuento >= 70:  # Super gangas tipo 90% en cualquier categoría
        return True
    if precio <= 80.0 and descuento >= 20:
        return True
    if precio > 80.0 and descuento >= 50:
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
        print("Error leyendo updates de Telegram:", e)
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

    config_actual = cargar_json(ARCHIVO_CONFIG, {"descuento_minimo_porcentaje": 20, "productos_clave": []})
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
        print("Error Gemini comandos:", e)


def buscar_vtex(tienda, dominio, keyword):
    """Consulta la API pública interna de tiendas VTEX (Plaza Vea, Promart, Oechsle, Bata) sin Playwright."""
    items = []
    url = f"https://{dominio}/api/catalog_system/pub/products/search/{urllib.parse.quote(keyword)}?_from=0&_to=11"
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
            if precio <= 0:
                continue
            descuento = round((1 - precio / precio_lista) * 100) if precio_lista > precio else 0
            imgs = skus[0].get("images", [])
            raw_img = imgs[0].get("imageUrl", "") if imgs else ""
            imagen_url = normalizar_imagen_url(raw_img, f"https://{dominio}")
            items.append({
                "fuente": tienda,
                "titulo": nombre[:140],
                "precio": precio,
                "precio_tarjeta": None,
                "solo_tarjeta": False,
                "descuento": max(0, descuento),
                "url": link,
                "imagen": imagen_url,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            })
        print(f"{tienda} ({keyword}): {len(items)} productos vía API")
    except Exception as e:
        print(f"Error {tienda} ({keyword}):", e)
    return items


def extraer_tarjetas(page, fuente, base_url):
    # Scroll gradual para activar imágenes lazy-loaded en todas las tiendas
    page.evaluate(
        """async () => {
            const step = 900;
            const maxScroll = Math.min(Math.max((document.body && document.body.scrollHeight) || 0, 1200), 5400);
            for (let y = 0; y <= maxScroll; y += step) {
                window.scrollTo(0, y);
                await new Promise(r => setTimeout(r, 350));
            }
        }"""
    )
    page.wait_for_timeout(1200)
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

        texto_limpio = re.sub(
            r"(baj[oó]|ahorro).*?(habitual|anterior|real)?",
            "",
            texto,
            flags=re.IGNORECASE,
        )
        precios = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto_limpio)]
        precios = [p for p in precios if p and p > 0]
        desc_match = re.search(r"-?\s*(\d{1,2})\s*%", texto)
        descuento = int(desc_match.group(1)) if desc_match else 0

        if precios:
            solo_tj = es_precio_tarjeta(texto)
            items_por_url[href] = {
                "imagen": imagen_url,
                "fuente": fuente,
                "titulo": texto[:140],
                "precio": precios[0],
                "precio_tarjeta": precios[0] if solo_tj else None,
                "solo_tarjeta": solo_tj,
                "descuento": descuento,
                "url": href,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
    return list(items_por_url.values())


def main():
    procesar_comandos_gemini()

    config = cargar_json(ARCHIVO_CONFIG, {})
    descuento_minimo = int(config.get("descuento_minimo_porcentaje", 20))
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
    # 1. Tiendas directas rápidas VTEX (sin navegador)
    for kw in todas_kw:
        ofertas.extend(buscar_vtex("Plaza Vea", "www.plazavea.com.pe", kw))
        ofertas.extend(buscar_vtex("Promart", "www.promart.pe", kw))
        ofertas.extend(buscar_vtex("Oechsle", "www.oechsle.pe", kw))
        ofertas.extend(buscar_vtex("Bata", "www.bata.pe", kw))

    # 2. Resto de tiendas con Playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="es-PE",
        )
        page = context.new_page()

        for kw in todas_kw:
            q = urllib.parse.quote(kw)
            for fuente, url, base in [
                ("Knasta", f"https://knasta.pe/results?q={q}", "https://knasta.pe"),
                ("Compy", f"https://compy.pe/galeria?search={q}&pagesize=24&page=1&sort=search&view=list", "https://compy.pe"),
                ("Tottus", f"https://tottus.falabella.com.pe/tottus-pe/search?Ntt={q}", "https://tottus.falabella.com.pe"),
                ("Saga Falabella", f"https://www.falabella.com.pe/falabella-pe/search?Ntt={q}", "https://www.falabella.com.pe"),
                ("Adidas", f"https://www.adidas.pe/search?q={q}", "https://www.adidas.pe"),
                ("Puma", f"https://pe.puma.com/search?q={q}", "https://pe.puma.com"),
                ("Triathlon", f"https://www.triathlon.com.pe/catalogsearch/result/?q={q}", "https://www.triathlon.com.pe"),
            ]:
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(3500)
                    encontrados = extraer_tarjetas(page, fuente, base)
                    print(f"{fuente} ({kw}): {len(encontrados)} tarjetas")
                    ofertas.extend(encontrados)
                except Exception as e:
                    print(f"Error {fuente} ({kw}):", e)
        browser.close()

    print(f"Total de ofertas leídas: {len(ofertas)}")
    ofertas_guardadas = cargar_json(ARCHIVO_OFERTAS, [])
    alertas_nuevas = []
    hoy = datetime.now().strftime("%Y-%m-%d")

    for item in ofertas:
        if es_excluido(item.get("titulo", ""), item.get("url", "")):
            continue

        # Guardar historial de precios
        puntos = historial.get(item["url"], [])
        if not puntos or puntos[-1]["precio"] != item["precio"] or puntos[-1]["fecha"] != hoy:
            puntos.append({"fecha": hoy, "precio": item["precio"]})
            historial[item["url"]] = puntos[-30:]

        precio_max_hist = max(p["precio"] for p in historial[item["url"]])
        desc_hist = round((1 - item["precio"] / precio_max_hist) * 100) if precio_max_hist > item["precio"] else 0
        item["descuento"] = max(item["descuento"], desc_hist)
        item["precio_min_hist"] = min(p["precio"] for p in historial[item["url"]])
        item["precio_max_hist"] = precio_max_hist
        item["es_combo"] = es_combo(item["titulo"])

        titulo_lower = item["titulo"].lower()

        # Super Gangas >= 70% en cualquier categoría (sin importar la keyword)
        if item["descuento"] >= 70 and not any(kw.lower() in titulo_lower for g in grupos for kw in g["keywords"]):
            item_ganga = {**item, "categoria": "🔥 Super Ganga (70%+)"}
            ultimo = vistos.get(item["url"])
            if ultimo is None or item["precio"] <= ultimo - 5.0:
                ofertas_guardadas.insert(0, item_ganga)
                enviar_telegram(
                    f"<b>🚨 SUPER GANGA -{item['descuento']}% en {item['fuente'].upper()}</b>\n"
                    f"{item['titulo']}\n<b>Precio:</b> S/ {item['precio']:.2f}\n"
                    f"<a href='{item['url']}'>Ver producto</a>",
                    item.get("imagen"),
                )
                vistos[item["url"]] = item["precio"]

        for g in grupos:
            if not any(kw.lower() in titulo_lower for kw in g["keywords"]):
                continue

            categoria = "Combos 2x1 / Packs" if item["es_combo"] else g["nombre"]
            item_registro = {**item, "categoria": categoria}

            # Evitar duplicados: solo volver a alertar si bajó >= S/ 5 o >= 5% respecto a la última alerta
            ultimo_precio_alertado = vistos.get(item["url"])
            baja_real = (
                ultimo_precio_alertado is None
                or item["precio"] <= ultimo_precio_alertado - 5.0
                or item["precio"] <= ultimo_precio_alertado * 0.95
            )

            if baja_real and item["descuento"] >= descuento_minimo:
                ofertas_guardadas.insert(0, item_registro)

            if baja_real and cumple_regla_oferta(item["precio"], item["descuento"]):
                etiqueta_tj = " 💳(Posible precio tarjeta)" if item["solo_tarjeta"] else ""
                etiqueta_ganga = " 🚨 SUPER GANGA" if item["descuento"] >= 60 else ""
                msg = (
                    f"<b>🔥{etiqueta_ganga} {item['fuente'].upper()} ({categoria})</b>\n"
                    f"{item['titulo']}\n"
                    f"<b>Precio:</b> S/ {item['precio']:.2f}{etiqueta_tj}\n"
                    f"<b>Descuento:</b> {item['descuento']}% (Máx hist: S/ {precio_max_hist:.2f})\n"
                    f"<a href='{item['url']}'>Ver producto</a>"
                )
                enviar_telegram(msg, item.get("imagen"))
                vistos[item["url"]] = item["precio"]
                alertas_nuevas.append(item_registro)
            break

    # Top 5 del momento (por Gmail si está configurado y por Telegram)
    if alertas_nuevas:
        top5 = sorted(alertas_nuevas, key=lambda x: x["descuento"], reverse=True)[:5]
        html_top = "<h3>🔥 Top 5 Mejores Ofertas Detectadas</h3><ul>"
        for t in top5:
            html_top += f"<li><b>-{t['descuento']}%</b> | {t['fuente']} | S/ {t['precio']:.2f} - <a href='{t['url']}'>{t['titulo'][:70]}</a></li>"
        html_top += "</ul>"
        enviar_gmail(f"🔥 Top {len(top5)} Ofertas Reales - Cazador Perú", html_top)

    print(f"Alertas nuevas enviadas: {len(alertas_nuevas)}")
    guardar_json(ARCHIVO_VISTOS, vistos)
    guardar_json(ARCHIVO_OFERTAS, ofertas_guardadas[:400])
    guardar_json(ARCHIVO_HISTORIAL, historial)


if __name__ == "__main__":
    main()
