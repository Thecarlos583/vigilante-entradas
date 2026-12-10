"""Canales: ntfy (teléfono) e issues de GitHub (correo). Nunca imprime el tema de ntfy."""
import json
import os
import time
import urllib.request


ENVIADOS_TELEGRAM = []  # (chat, mensaje) para poder borrar las pruebas


def _pedir(url, datos=None, cabeceras=None):
    cuerpo = json.dumps(datos).encode() if datos is not None else None
    pedido = urllib.request.Request(url, data=cuerpo, headers={"User-Agent": "vigilante-entradas", **(cabeceras or {})})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def bark(titulo, mensaje, enlace=None):
    """Alarma en el iPhone: suena 30 segundos aunque esté en silencio."""
    claves = [c.strip() for c in os.environ.get("BARK_KEY", "").split(",") if c.strip()]
    for numero, clave in enumerate(claves, 1):
        datos = {"device_key": clave, "title": titulo, "body": mensaje[:1000], "group": "entradas",
                 "level": "critical", "volume": "10", "call": "1", "sound": "alarm"}
        if enlace:
            datos["url"] = enlace
        if titulo.startswith("PRUEBA"):
            datos["isArchive"] = "0"  # que la prueba no quede en el historial de Bark
        try:
            _pedir("https://api.day.app/push", datos, {"Content-Type": "application/json"})
            print(f"Bark teléfono {numero}: enviado")
        except Exception as e:
            print(f"Bark teléfono {numero} falló: {type(e).__name__} {getattr(e, 'code', '')}")


def borrar_telegram():
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    for chat, mensaje in ENVIADOS_TELEGRAM:
        try:
            _pedir(f"https://api.telegram.org/bot{token}/deleteMessage", {"chat_id": chat, "message_id": mensaje},
                   {"Content-Type": "application/json"})
        except Exception as e:
            print(f"Telegram no borró la prueba: {type(e).__name__} {getattr(e, 'code', '')}")


def telegram(titulo, mensaje, enlace=None, urgente=False, botones=()):
    """Canal para compartir con amigos. Lo normal llega en silencio; solo lo urgente suena."""
    token, chat = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT", "").strip()
    if not token or not chat:
        return False
    cabeza = f"\U0001F6A8 {titulo} \U0001F6A8" if urgente else titulo
    texto = "\n\n".join(p for p in (cabeza, enlace if urgente else None, mensaje) if p)
    datos = {"chat_id": chat, "text": texto[:4000], "disable_notification": not urgente}
    unicos = {url: nombre for nombre, url in reversed(list(botones)) if url}
    if unicos:
        datos["reply_markup"] = {"inline_keyboard": [[{"text": n, "url": u}] for u, n in reversed(list(unicos.items()))][:14]}
    llego = False
    for destino in chat.split(","):
        try:
            r = _pedir(f"https://api.telegram.org/bot{token}/sendMessage", {**datos, "chat_id": destino.strip()},
                       {"Content-Type": "application/json"})
            ENVIADOS_TELEGRAM.append((destino.strip(), r.get("result", {}).get("message_id")))
            llego = True
        except Exception as e:  # sin imprimir la URL, que lleva el token
            print(f"Telegram falló: {type(e).__name__} {getattr(e, 'code', '')}")
    return llego


def ntfy(titulo, mensaje, enlace=None, urgente=False, botones=(), compartir=False, silencioso=False):
    if compartir:
        telegram(titulo, mensaje, enlace, urgente, botones)
    if urgente:
        bark(titulo, mensaje, enlace)
    tema = os.environ.get("NTFY_TOPIC", "").strip()
    if not tema:
        print("AVISO: falta el secreto NTFY_TOPIC")
        return False
    datos = {"topic": tema, "title": titulo, "message": mensaje[:3500], "priority": 5 if urgente else 2 if silencioso else 3,
             "tags": ["rotating_light"] if urgente else ["ticket"]}
    if enlace:
        datos["click"] = enlace
    vistos, acciones = set(), []
    for nombre, url in botones:
        if url and url not in vistos and len(acciones) < 3:
            vistos.add(url)
            acciones.append({"action": "view", "label": nombre, "url": url})
    if acciones:
        datos["actions"] = acciones
    llego = _publicar(datos)
    amigos = os.environ.get("NTFY_TOPIC_AMIGOS", "").strip()
    if compartir and amigos:  # tema aparte: lo que escriban ahí no toca tu PC
        _publicar({**datos, "topic": amigos})
    return llego


def _publicar(datos):
    for intento in range(3):
        try:
            _pedir("https://ntfy.sh/", datos, {"Content-Type": "application/json"})
            return True
        except Exception as e:
            print(f"ntfy falló (intento {intento + 1}): {type(e).__name__} {getattr(e, 'code', '')}")
            time.sleep(10 * (intento + 1))
    return False


def _github(ruta, datos=None):
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        raise RuntimeError("sin acceso a GitHub")
    return _pedir(f"https://api.github.com/repos/{repo}{ruta}", datos,
                  {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})


def crear_issue(titulo, cuerpo):
    try:
        return _github("/issues", {"title": titulo[:240], "body": cuerpo})["number"]
    except Exception as e:
        print(f"No se pudo crear el issue: {type(e).__name__} {getattr(e, 'code', '')}")
        return None


def enlace_issue(numero):
    return f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', '')}/issues/{numero}"


def issue_cerrado(numero):
    try:
        return _github(f"/issues/{numero}")["state"] == "closed"
    except Exception as e:
        return getattr(e, "code", None) in (404, 410)
