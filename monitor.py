import json
import os
import re
import urllib.parse
import requests
from playwright.sync_api import sync_playwright

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

ARCHIVO_CONFIG = "config.json"
ARCHIVO_VISTOS = "vistos.json"


def cargar_json(ruta, defecto):
    if os.path.exists(ruta):
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    return defecto


def guardar_json(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def enviar_telegram(mensaje):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("[ALERTA LOCAL]", mensaje)
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": mensaje,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        r = requests.post(url, json=payload, timeout=15)
        if r.status_code != 200:
            print("Error Telegram:", r.text)
    except Exception as e:
        print("Error enviando a Telegram:", e)


def limpiar_precio(texto):
    if not texto:
        return None
    limpio = re.sub(r"[^\d.]", "", texto.replace(",", ""))
    try:
        return float(limpio) if limpio else None
    except ValueError:
        return None


def extraer_tarjetas(page, fuente, base_url):
    items = []
    # Busca tarjetas (div, article, li) que contengan un precio en S/ y un enlace
    tarjetas = page.eval_on_selector_all(
        "article, div, li",
        """els => els.map(e => {
            const txt = (e.innerText || '').replace(/\\s+/g, ' ').trim();
            const a = e.querySelector('a[href]');
            return {
                text: txt,
                href: a ? (a.getAttribute('href') || '') : '',
                hasSoles: /S\\/\\s*[\\d,]+/.test(txt)
            };
        }).filter(x => x.hasSoles && x.href && x.text.length >= 20 && x.text.length <= 350)"""
    )

    urls_vistas = set()
    for el in tarjetas:
        texto = el["text"]
        href = el["href"]
        if not href.startswith("http"):
            href = base_url.rstrip("/") + "/" + href.lstrip("/")
        if href in urls_vistas:
            continue

        precios = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto)]
        precios = [p for p in precios if p and p > 0]
        desc_match = re.search(r"-?\s*(\d{1,2})\s*%", texto)
        descuento = int(desc_match.group(1)) if desc_match else 0

        if precios:
            urls_vistas.add(href)
            items.append({
                "fuente": fuente,
                "titulo": texto[:140],
                "precio": min(precios),
                "descuento": descuento,
                "url": href,
            })
    return items


def main():
    config = cargar_json(ARCHIVO_CONFIG, {})
    vistos = set(cargar_json(ARCHIVO_VISTOS, []))
    desc_min = config.get("descuento_minimo_porcentaje", 25)
    grupos = config.get("productos_clave", [])

    # Tomamos la primera keyword de cada grupo para no demorar demasiado
    keywords = list({g["keywords"][0] for g in grupos if g.get("keywords")})
    ofertas = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="es-PE",
        )
        page = context.new_page()

        for kw in keywords:
            q = urllib.parse.quote(kw)

            # 1. Knasta
            url_knasta = f"https://knasta.pe/results?q={q}"
            try:
                page.goto(url_knasta, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(4000)
                print(f"DEBUG {url_knasta} -> titulo: {page.title()} | texto: {page.inner_text('body')[:200]}")
                encontrados = extraer_tarjetas(page, "Knasta", "https://knasta.pe")
                print(f"Knasta ({kw}): {len(encontrados)} tarjetas")
                ofertas.extend(encontrados)
            except Exception as e:
                print(f"Error Knasta ({kw}):", e)

            # 2. Compy
            url_compy = f"https://compy.pe/buscar?q={q}"
            print(f"DEBUG {url_knasta} -> titulo: {page.title()} | texto: {page.inner_text('body')[:200]}")
            try:
                page.goto(url_compy, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(4000)
                encontrados = extraer_tarjetas(page, "Compy", "https://compy.pe")
                print(f"Compy ({kw}): {len(encontrados)} tarjetas")
                ofertas.extend(encontrados)
            except Exception as e:
                print(f"Error Compy ({kw}):", e)

        browser.close()

    print(f"Total de ofertas leídas: {len(ofertas)}")
    nuevos_vistos = set(vistos)
    enviadas = 0

    for item in ofertas:
        clave_unica = f"{item['fuente']}|{item['url']}|{item['precio']}"
        if clave_unica in vistos:
            continue

        titulo_lower = item["titulo"].lower()
        for g in grupos:
            coincide_kw = any(kw.lower() in titulo_lower for kw in g["keywords"])
            cumple_precio = item["precio"] <= g.get("precio_maximo", 999999)
            cumple_desc = item["descuento"] >= desc_min

            if coincide_kw and (cumple_precio or cumple_desc):
                msg = (
                    f"<b>🔥 OFERTA EN {item['fuente'].upper()} ({g['nombre']})</b>\n"
                    f"{item['titulo']}\n"
                    f"<b>Precio:</b> S/ {item['precio']:.2f}\n"
                    f"<b>Descuento detectado:</b> {item['descuento']}%\n"
                    f"<a href='{item['url']}'>Ver producto</a>"
                )
                enviar_telegram(msg)
                nuevos_vistos.add(clave_unica)
                enviadas += 1
                break

    print(f"Alertas enviadas a Telegram: {enviadas}")
    guardar_json(ARCHIVO_VISTOS, list(nuevos_vistos)[-500:])


if __name__ == "__main__":
    main()
