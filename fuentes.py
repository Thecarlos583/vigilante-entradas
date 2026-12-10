"""Lee cada fuente y la convierte en una lista de novedades."""
import email.utils
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, quote_plus, urlparse

from filtro import menciona_artista_en_enlace, normalizar

AGENTE = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

# Texto de cada enlace junto con el de su fila (ej. "DIC 12 San José, CR Tickets").
JS_ENLACES = """els => els.map(a => {
  let n = a, t = "";
  for (let i = 0; i < 4 && n; i++) { t = (n.innerText || "").trim(); if (t.length > 12) break; n = n.parentElement; }
  return [a.href, t.slice(0, 200).replace(/\\s+/g, " ")];
})"""


def descargar(url):
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept-Language": "es-VE,es"})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


class Navegador:
    """Chromium que se abre solo si alguna fuente lo necesita."""

    def __init__(self):
        self._pw = self._browser = None

    def abrir(self, url):
        if not self._browser:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch()
        pagina = self._browser.new_page(user_agent=AGENTE, locale="es-VE", timezone_id="America/Caracas")
        try:
            r = pagina.goto(url, timeout=45000, wait_until="domcontentloaded")
            if r and r.status >= 400:
                raise RuntimeError(f"respondió {r.status}")
            pagina.wait_for_timeout(5000)
            enlaces = pagina.eval_on_selector_all("a[href]", JS_ENLACES)
            if not enlaces:
                raise RuntimeError("la página no mostró enlaces")
            return enlaces, pagina.inner_text("body")
        finally:
            pagina.close()

    def cerrar(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()


def url_real(enlace):
    """Bing envuelve el enlace de la noticia; se saca el original."""
    partes = urlparse(enlace)
    if partes.netloc.endswith("bing.com"):
        return parse_qs(partes.query).get("url", [enlace])[0]
    return enlace


def leer_rss(xml, nombre):
    items = []
    for nodo in ET.fromstring(xml).findall(".//item"):
        titulo = (nodo.findtext("title") or "").strip()
        resumen = html.unescape(re.sub(r"<[^>]+>", " ", nodo.findtext("description") or ""))
        try:
            fecha = email.utils.parsedate_to_datetime(nodo.findtext("pubDate"))
        except (TypeError, ValueError):
            fecha = None
        sin_medio = titulo.rsplit(" - ", 1)[0]
        items.append({"id": normalizar(sin_medio)[:90], "titulo": titulo, "resumen": resumen[:600],
                      "url": url_real(nodo.findtext("link") or ""), "fecha": fecha,
                      "fuente": nombre, "tipo": "noticias"})
    return items


def fuentes_de_noticias(cfg):
    for motor in cfg["motores_noticias"]:
        for i, busqueda in enumerate(cfg["busquedas_noticias"], 1):
            yield {"id": f"{motor['id']}-{i}", "nombre": f"{motor['nombre']}: {busqueda}", "tipo": "noticias",
                   "modo": "rss", "url": motor["url"].format(q=quote_plus(busqueda))}


def todas(cfg):
    return list(fuentes_de_noticias(cfg)) + cfg["fuentes"]


def leer(fuente, navegador):
    """Devuelve (items, enlaces_de_la_pagina). Lanza una excepción si la fuente falla."""
    modo = fuente["modo"]
    if modo == "rss":
        return leer_rss(descargar(fuente["url"]), fuente["nombre"]), []

    if modo == "sitemap":
        enlaces = [[html.unescape(u.strip()), ""] for u in re.findall(r"<loc>(.*?)</loc>", descargar(fuente["url"]), re.S)]
        if not enlaces:
            raise RuntimeError("sitemap vacío")
        texto = ""
    else:
        enlaces, texto = navegador.abrir(fuente["url"])

    items = [{"id": url, "titulo": rotulo or url, "url": url, "fuente": fuente["nombre"], "tipo": fuente["tipo"]}
             for url, rotulo in enlaces if url.startswith("http")]
    return items, [i["url"] for i in items] if fuente["tipo"] != "oficial" else []


def pagina_habla_del_artista(url, cfg, navegador):
    """Para páginas nuevas de una boletería cuyo enlace no dice el nombre del artista."""
    try:
        _, texto = navegador.abrir(url)
    except Exception:
        return None
    if cfg["artista"] not in normalizar(texto):
        return None
    return " ".join(texto.split())[:200]


def enlace_de_compra(url_noticia, cfg):
    """Busca dentro de una noticia un enlace directo a una boletería."""
    try:
        pagina = descargar(url_noticia)
    except Exception:
        return None
    for enlace in re.findall(r"""href=["'](https?://[^"']+)""", pagina):
        enlace = html.unescape(enlace)
        partes = urlparse(enlace)
        if any(partes.netloc == d or partes.netloc.endswith("." + d) for d in cfg["dominios_boleterias"]):
            if menciona_artista_en_enlace({"url": enlace}, cfg):
                return enlace
    return None
