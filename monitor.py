import json
import os
import re
import requests
from bs4 import BeautifulSoup

# Credenciales de Telegram (se leen desde variables de entorno por seguridad)
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

ARCHIVO_CONFIG = "config.json"
ARCHIVO_VISTOS = "vistos.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-PE,es;q=0.9",
}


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
        requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print("Error enviando a Telegram:", e)


def limpiar_precio(texto):
    """Convierte 'S/ 87.90' a float 87.90"""
    if not texto:
        return None
    limpio = re.sub(r"[^\d.]", "", texto.replace(",", ""))
    try:
        return float(limpio) if limpio else None
    except ValueError:
        return None


def revisar_knasta(keywords_globales):
    """Consulta búsquedas en Knasta.pe"""
    resultados = []
    for kw in keywords_globales:
        url = f"https://knasta.pe/results?q={requests.utils.quote(kw)}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            # Knasta muestra tarjetas de producto con enlaces y precios S/
            for a in soup.find_all("a", href=True):
                texto = " ".join(a.get_text(" ", strip=True).split())
                if "S/" not in texto or len(texto) < 15:
                    continue
                href = a["href"]
                if not href.startswith("http"):
                    href = "https://knasta.pe" + href

                # Extraer precios y % de descuento si aparecen en la tarjeta
                precios = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto)]
                precios = [p for p in precios if p]
                desc_match = re.search(r"-(\d{1,2})%", texto)
                descuento = int(desc_match.group(1)) if desc_match else 0

                if precios:
                    resultados.append({
                        "fuente": "Knasta",
                        "titulo": texto[:140],
                        "precio": min(precios),
                        "descuento": descuento,
                        "url": href,
                    })
        except Exception as e:
            print(f"Error consultando Knasta ({kw}):", e)
    return resultados


def revisar_compy(keywords_globales):
    """Consulta búsquedas en Compy.pe"""
    resultados = []
    for kw in keywords_globales:
        url = f"https://compy.pe/buscar?q={requests.utils.quote(kw)}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                texto = " ".join(a.get_text(" ", strip=True).split())
                if "S/" not in texto or len(texto) < 15:
                    continue
                href = a["href"]
                if not href.startswith("http"):
                    href = "https://compy.pe" + href

                precios = [limpiar_precio(m) for m in re.findall(r"S/\s*[\d,]+\.?\d*", texto)]
                precios = [p for p in precios if p]
                desc_match = re.search(r"(\d{1,2})%", texto)
                descuento = int(desc_match.group(1)) if desc_match else 0

                if precios:
                    resultados.append({
                        "fuente": "Compy",
                        "titulo": texto[:140],
                        "precio": min(precios),
                        "descuento": descuento,
                        "url": href,
                    })
        except Exception as e:
            print(f"Error consultando Compy ({kw}):", e)
    return resultados


def main():
    config = cargar_json(ARCHIVO_CONFIG, {})
    vistos = set(cargar_json(ARCHIVO_VISTOS, []))
    desc_min = config.get("descuento_minimo_porcentaje", 25)
    grupos = config.get("productos_clave", [])

    # Reunir todas las palabras clave únicas
    todas_keywords = []
    for g in grupos:
        todas_keywords.extend(g["keywords"])

    ofertas = revisar_knasta(todas_keywords) + revisar_compy(todas_keywords)
    print(f"Total de ofertas leídas: {len(ofertas)}")
    nuevos_vistos = set(vistos)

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
                break

    guardar_json(ARCHIVO_VISTOS, list(nuevos_vistos)[-500:])


if __name__ == "__main__":
    main()
