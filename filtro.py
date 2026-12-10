"""Decide qué hacer con cada novedad: ignorar, aviso normal o urgente."""
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlparse

FUERTES = [
    r"\b(esta|estan|sale|salen|saldran|salio|salieron) a la venta\b",
    r"\ba la venta (desde|a partir|el|este|hoy|manana)\b",
    r"\b(habilit\w+|activ\w+|abre|abren|abrio|inicia\w*|inicio|arranc\w+|comienz\w+|comenzo|empiez\w+|empezo|anunci\w+|revel\w+|confirm\w+) (\w+ ){0,4}(venta|preventa|pre venta)\b",
    r"\b(venta|preventa|pre venta) (\w+ ){0,5}(inicia\w*|arranca\w*|comienza\w*|empieza\w*|abre|abrio|disponible|habilitada|abierta)\b",
    r"\bfecha (\w+ ){0,3}(venta|preventa|pre venta)\b",
    r"\b(venta|preventa|pre venta) (\w+ ){0,6}\d{1,2} de (diciembre|enero|febrero|marzo)\b",
    r"\b(como|donde) comprar\b",
    r"\b(venta|preventa|pre venta) (\w+ ){0,5}(este|el|el proximo) (lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b",
]
ABIERTA = [
    r"\b(ya )?(estan|salieron|salio) a la venta\b",
    r"\bhabilitaron (la )?(venta|preventa)\b",
    r"\b(inicio|arranco|comenzo|abrio) (\w+ ){0,3}(la )?(venta|preventa)\b",
    r"\b(venta|preventa) (\w+ ){0,3}(ya )?(disponible|habilitada|abierta)\b",
]
DUDA = r"\b(desconoce|no se ha|no ha|aun no|todavia no|sin fecha|por anunciar|por confirmar|podria|tendria|seria|rumor\w*|especul\w+|se espera|a la espera|lo que se sabe|posible)\b"
DEBILES = r"\b(venta|ventas|preventa|pre venta|precio|precios|cuanto cuesta\w*|plataforma|boleteria|ticketera|ticketlive|ticketmundo|ticketplate|mitickera|maketicket|passline|tuentrada)\b"


def normalizar(texto):
    sin_acentos = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sin_acentos.lower()).split())


def contiene(texto_normal, frases):
    rodeado = f" {texto_normal} "
    return any(f" {normalizar(f)} " in rodeado for f in frases)


def separar_medio(titulo):
    """Google Noticias pone ' - Nombre del medio' al final del título."""
    partes = (titulo or "").rsplit(" - ", 1)
    return (partes[0], partes[1]) if len(partes) == 2 else (titulo or "", "")


def es_reventa(item, cfg):
    host = urlparse(item.get("url", "")).netloc.lower()
    medio = separar_medio(item.get("titulo", ""))[1]
    donde = f"{host} {normalizar(medio)}"
    return any(r in donde for r in cfg["reventa"])


def es_viejo_por_anio(texto_normal, cfg):
    return contiene(texto_normal, cfg["anios_viejos"]) and not contiene(texto_normal, [cfg["anio_evento"]])


def senales_de_venta(texto_normal, titulo_normal):
    """Devuelve (fuerte, abierta, debil)."""
    fuerte = abierta = False
    duda_en_titulo = bool(re.search(DUDA, titulo_normal))
    for patron in FUERTES + ABIERTA:
        for m in re.finditer(patron, texto_normal):
            alrededor = texto_normal[max(0, m.start() - 60):m.end() + 20]
            if duda_en_titulo or re.search(DUDA, alrededor):
                continue
            fuerte = True
            if patron in ABIERTA:
                abierta = True
    return fuerte, abierta, bool(re.search(DEBILES, texto_normal))


def nivel(urgencia, abierta=False, fuerte=False):
    return {"urgencia": urgencia, "abierta": abierta, "fuerte": fuerte}


def clasificar_noticia(item, cfg):
    titulo = normalizar(separar_medio(item["titulo"])[0])
    texto = f"{titulo} {normalizar(item.get('resumen', ''))}".strip()
    if es_reventa(item, cfg) or not contiene(texto, [cfg["artista"]]):
        return None
    fecha = item.get("fecha")
    corte = datetime.fromisoformat(cfg["ignorar_antes_de"]).replace(tzinfo=timezone.utc)
    if fecha and fecha < corte:
        return None
    if es_viejo_por_anio(titulo, cfg) and not contiene(texto, [cfg["anio_evento"]]):
        return None
    en_ciudad = contiene(texto, cfg["claves_ciudad"])
    if contiene(texto, cfg["otras_ciudades"]) and not en_ciudad:
        return None
    fuerte, abierta, debil = senales_de_venta(texto, titulo)
    if fuerte:
        return nivel("urgente", abierta, True)
    if debil:
        return nivel("urgente")
    return nivel("normal") if en_ciudad else None


def menciona_artista_en_enlace(item, cfg):
    junto = normalizar(f"{item.get('titulo', '')} {item.get('url', '')} {item.get('resumen', '')}")
    if cfg["artista"] in junto:
        return True
    # los demás alias deben empezar palabra: "jueves en casa" no es "es en casa"
    return any(re.search(rf"\b{normalizar(a)}", junto) for a in cfg["alias_en_enlaces"])


def clasificar_publicacion(item, cfg):
    """Publicación en una red social. Las cuentas de la banda no necesitan nombrarse."""
    texto = normalizar(item.get("titulo", ""))
    if not texto or es_viejo_por_anio(texto, cfg):
        return None
    if not item.get("propia") and not contiene(texto, cfg["nombres_en_redes"]):
        return None
    en_ciudad = contiene(texto, cfg["claves_ciudad"] + ["venezuela"]) or "\U0001F1FB\U0001F1EA" in item["titulo"]
    if contiene(texto, cfg["otras_ciudades"]) and not en_ciudad:
        return None
    fuerte, abierta, debil = senales_de_venta(texto, texto)
    if item.get("compra") or fuerte or debil or re.search(r"\b(entradas|tickets|boletos)\b", texto):
        confirmada = bool(fuerte or item.get("compra") or item.get("propia"))
        return nivel("urgente", abierta or bool(item.get("compra")), confirmada)
    return nivel("normal") if en_ciudad else None


def clasificar(item, cfg):
    tipo = item["tipo"]
    if tipo == "noticias":
        return clasificar_noticia(item, cfg)
    if tipo == "red":
        return clasificar_publicacion(item, cfg)
    if es_reventa(item, cfg):
        return None
    texto = normalizar(f"{item.get('titulo', '')} {item.get('url', '')}")
    if es_viejo_por_anio(texto, cfg):
        return None
    en_ciudad = contiene(texto, ["caracas", "venezuela", "monumental"]) or bool(
        re.search(r",\s*VE(?![a-z])", item.get("titulo", "")))

    if tipo == "oficial":
        if not en_ciudad:
            return None
        propio = urlparse(item.get("url", "")).netloc.endswith(("rawayana.com", "dondeeselafter.com"))
        return nivel("normal") if propio else nivel("urgente", True, True)

    # boletería o banco: tiene que nombrar al artista
    if not menciona_artista_en_enlace(item, cfg):
        return None
    if contiene(texto, cfg["otras_ciudades"]) and not en_ciudad:
        return None
    if tipo == "banco":
        return nivel("urgente", False, True)
    return nivel("urgente", True, True)
