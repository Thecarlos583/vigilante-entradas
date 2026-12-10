"""Lee cada fuente y la convierte en una lista de novedades."""
import email.utils
import html
import json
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

    def pagina(self, url):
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
        except Exception:
            pagina.close()
            raise
        return pagina

    def abrir(self, url):
        pagina = self.pagina(url)
        try:
            enlaces = pagina.eval_on_selector_all("a[href]", JS_ENLACES)
            if not enlaces:
                raise RuntimeError("la página no mostró enlaces")
            return enlaces, " ".join(pagina.inner_text("body").split())
        finally:
            pagina.close()

    def cerrar(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()


# Cada publicación de Threads: sube hasta el bloque que contiene un solo post.
JS_THREADS = """els => {
  const ruta = a => (a.getAttribute("href").match(/\\/@[^/]+\\/post\\/[^/?]+/) || [""])[0];
  return els.map(a => {
    let n = a;
    while (n.parentElement && new Set([...n.parentElement.querySelectorAll('a[href*="/post/"]')].map(ruta)).size === 1) n = n.parentElement;
    return [ruta(a), n.innerText.replace(/\\s+/g, " ").slice(0, 600), [...n.querySelectorAll("a[href^=http]")].map(x => x.href)];
  });
}"""


def salida(enlace):
    """Threads envuelve los enlaces externos en l.threads.com/?u=..."""
    partes = urlparse(enlace)
    return parse_qs(partes.query).get("u", [enlace])[0] if partes.netloc.startswith("l.") else enlace


def es_boleteria(enlace, dominios):
    host = urlparse(enlace).netloc.lower()
    return any(host == d or host.endswith("." + d) for d in dominios)


def videos_tiktok(url):
    """La página incrustada del perfil trae cada video con su texto."""
    m = re.search(r'<script[^>]*id="__FRONTITY_CONNECT_STATE__"[^>]*>(.*?)</script>', descargar(url), re.S)
    if not m:
        raise RuntimeError("TikTok no entregó los videos")
    videos, pendientes = {}, [json.loads(m.group(1))]
    while pendientes:
        nodo = pendientes.pop()
        if isinstance(nodo, dict):
            if "desc" in nodo and str(nodo.get("id", "")).isdigit():
                videos[str(nodo["id"])] = nodo["desc"]
            pendientes += nodo.values()
        elif isinstance(nodo, list):
            pendientes += nodo
    if not videos:
        raise RuntimeError("TikTok no entregó los videos")
    return videos


def leer_red(fuente, navegador):
    modo, base = fuente["modo"], {"fuente": fuente["nombre"], "tipo": "red", "propia": fuente.get("propia", False)}
    if modo == "tiktok":
        usuario = fuente["url"].rsplit("@", 1)[1]
        return [{**base, "id": v, "titulo": texto, "url": f"https://www.tiktok.com/@{usuario}/video/{v}"}
                for v, texto in videos_tiktok(fuente["url"]).items()]
    pagina = navegador.pagina(fuente["url"])
    try:
        if modo == "threads":
            posts = {r: (t, e) for r, t, e in pagina.eval_on_selector_all('a[href*="/post/"]', JS_THREADS) if r}
            items = []
            for ruta, (texto, externos) in posts.items():
                compra = next((u for u in map(salida, externos) if es_boleteria(u, fuente["dominios"])), None)
                items.append({**base, "id": ruta, "titulo": texto, "url": "https://www.threads.net" + ruta, "compra": compra})
        elif modo == "facebook":
            items = []
            for bloque in pagina.inner_text("body").split(f"\n{fuente['pagina']}\n")[1:]:
                texto = " ".join(bloque.split("\n")[1:])  # sin la fecha, que cambia sola
                clave = re.sub(r"[^a-z]+", "", normalizar(texto))[:80]
                if len(clave) > 8:
                    items.append({**base, "id": clave, "titulo": texto[:600], "url": fuente["enlace"]})
        else:  # instagram: sin sesión solo se ve cuántas publicaciones tiene
            m = re.search(r"([\d.,]+)\s+(publicaciones|publicación|posts?)\b", pagina.inner_text("body"))
            if not m:
                raise RuntimeError("no mostró el número de publicaciones")
            n = int(re.sub(r"\D", "", m.group(1)))
            return [{**base, "id": f"publicaciones-{n}", "numero": n, "titulo": f"{fuente['nombre']} publicó algo nuevo",
                     "url": fuente["enlace"]}]
        if not items:
            raise RuntimeError("no mostró publicaciones")
        return items
    finally:
        pagina.close()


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
    extra = {"artista": cfg.get("artista", ""), "dominios": cfg.get("dominios_boleterias", [])}
    return list(fuentes_de_noticias(cfg)) + [{**f, **extra} for f in cfg["fuentes"]]


def leer(fuente, navegador):
    """Devuelve (items, enlaces_de_la_pagina). Lanza una excepción si la fuente falla."""
    modo = fuente["modo"]
    if modo == "rss":
        return leer_rss(descargar(fuente["url"]), fuente["nombre"]), []

    if modo in ("threads", "tiktok", "facebook", "instagram"):
        return leer_red(fuente, navegador), []

    if modo == "sitemap":
        enlaces = [[html.unescape(u.strip()), ""] for u in re.findall(r"<loc>(.*?)</loc>", descargar(fuente["url"]), re.S)]
        if not enlaces:
            raise RuntimeError("sitemap vacío")
        texto = ""
    else:
        enlaces, texto = navegador.abrir(fuente["url"])

    items = [{"id": url, "titulo": rotulo or url, "url": url, "fuente": fuente["nombre"], "tipo": fuente["tipo"]}
             for url, rotulo in enlaces if url.startswith("http")]
    # la portada nombra al artista aunque ningún enlace lo diga (por ejemplo, un afiche)
    donde = texto.lower().find(fuente.get("artista") or "\0")
    if donde >= 0 and fuente["tipo"] != "oficial":
        items.append({"id": "portada:" + fuente["url"], "titulo": texto[max(0, donde - 60):donde + 120],
                      "url": fuente["url"], "fuente": fuente["nombre"], "tipo": fuente["tipo"]})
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
