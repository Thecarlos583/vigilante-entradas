"""Una vuelta de vigilancia.  Uso: python vigilante.py [vigilar|prueba|diagnostico]"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import avisos
import fuentes
from filtro import clasificar

RAIZ = Path(__file__).parent
CARACAS = timezone(timedelta(hours=-4))
FALLOS_PARA_AVISAR = 6
PAGINAS_NUEVAS_POR_VUELTA = 8


def cargar(nombre, defecto=None):
    ruta = RAIZ / nombre
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else defecto


def hora(momento):
    return momento.astimezone(CARACAS).strftime("%d-%m-%Y %I:%M %p (Caracas)")


def recolectar(cfg, estado, navegador, ahora):
    """Lee todas las fuentes activas. Devuelve las novedades que avisar y las fuentes que respondieron."""
    nuevas, respondieron, caidas, ya = [], [], [], set(estado.setdefault("noticias_vistas", []))
    por_revisar = PAGINAS_NUEVAS_POR_VUELTA
    for fuente in fuentes.todas(cfg):
        if not fuente.get("activa", True):
            continue
        # Las redes y las noticias se piden menos seguido: más de eso GitHub-IP recibe 429 y se pierde todo el rato.
        cada = cfg.get("cada_n_vueltas", {}).get(fuente["tipo"], 1)
        if cada > 1 and (int(ahora.timestamp() // 120) + sum(map(ord, fuente["id"]))) % cada:
            continue
        memoria = estado.setdefault("fuentes", {}).setdefault(fuente["id"], {"fallos": 0})
        try:
            items, enlaces = fuentes.leer(fuente, navegador)
        except Exception as e:
            memoria["fallos"] += 1
            memoria["desde"] = memoria.get("desde") or ahora.isoformat()
            print(f"FALLA  {fuente['nombre']}: {type(e).__name__}: {str(e)[:90]}")
            caida_horas = (ahora - datetime.fromisoformat(memoria["desde"])).total_seconds() / 3600
            if (memoria["fallos"] >= FALLOS_PARA_AVISAR and caida_horas >= cfg.get("horas_caida_para_avisar", 0)
                    and not memoria.get("avisado")):
                memoria["avisado"] = True
                caidas.append(fuente["nombre"])
            continue
        memoria["fallos"], memoria["avisado"], memoria["desde"], memoria["ultimo_ok"] = 0, False, None, ahora.isoformat()
        respondieron.append(fuente["nombre"])
        primera = not memoria.get("iniciada")
        memoria["iniciada"] = True
        if fuente["modo"] == "instagram":
            post = items[0]
            if not primera and post["numero"] > memoria.get("publicaciones", post["numero"]):
                urge = fuente.get("urgente_si_publica", False)
                nuevas.append({**post, "urgencia": "urgente" if urge else "normal", "abierta": False, "fuerte": urge,
                               "aviso": f"REVISA: {fuente['nombre']} publicó"})
            memoria["publicaciones"] = post["numero"]
            print(f"OK     {fuente['nombre']}: {post['numero']} publicaciones")
            continue
        es_noticia = fuente["tipo"] == "noticias"
        vistos = ya if es_noticia else set(memoria.get("vistos", []))
        conocidos = set(memoria.get("enlaces", []))
        coincidencias = 0

        for item in items:
            juicio = clasificar(item, cfg)
            # página nueva de una boletería que no dice el artista en el enlace: se abre y se lee
            if (not juicio and fuente["tipo"] == "boleteria" and not primera and por_revisar
                    and item["url"] not in conocidos and any(d in item["url"] for d in cfg["dominios_boleterias"])):
                por_revisar -= 1
                texto = fuentes.pagina_habla_del_artista(item["url"], cfg, navegador)
                if texto:
                    item["titulo"] = texto
                    juicio = clasificar(item, cfg)
            if not juicio or item["id"] in vistos:
                continue
            coincidencias += 1
            vistos.add(item["id"])
            if es_noticia:
                estado["noticias_vistas"].append(item["id"])
            atrasada = item.get("fecha") and ahora - item["fecha"] > timedelta(days=3)
            if not primera and not atrasada:
                nuevas.append({**item, **juicio, "visto": ahora.isoformat()})

        if not es_noticia:
            memoria["vistos"] = sorted(vistos)
            memoria["enlaces"] = sorted(conocidos | set(enlaces))[-3000:]
        print(f"OK     {fuente['nombre']}: {len(items)} elementos, {coincidencias} del evento" + (" (primera vez, solo se guardan)" if primera else ""))
    estado["noticias_vistas"] = estado["noticias_vistas"][-1500:]
    return nuevas, respondieron, caidas


def linea(item):
    return f"• {item['titulo'][:150]}\n  Fuente: {item['fuente']}\n  {item['url']}"


def frenar_rumores(nuevas, cfg, estado, ahora):
    """Las noticias sin señal clara de venta suenan fuerte como máximo una vez cada tantas horas."""
    urgentes = [n for n in nuevas if n["urgencia"] == "urgente" and n["fuerte"]]
    rumores = [n for n in nuevas if n["urgencia"] == "urgente" and not n["fuerte"]]
    normales = [n for n in nuevas if n["urgencia"] == "normal"]
    if rumores:
        ultimo = estado.get("ultimo_rumor_urgente")
        espera = timedelta(hours=cfg["horas_entre_urgentes_de_rumor"])
        if ultimo and ahora - datetime.fromisoformat(ultimo) < espera:
            normales, rumores = rumores + normales, []
        else:
            estado["ultimo_rumor_urgente"] = ahora.isoformat()
    return urgentes, rumores, normales


def avisar_urgente(grupo, titulo, cfg, estado, ahora):
    principal = grupo[0]
    if principal["tipo"] == "noticias":
        compra = fuentes.enlace_de_compra(principal["url"], cfg)
    elif principal["tipo"] == "red":
        compra = principal.get("compra")
    else:
        compra = principal["url"]
    destino = compra or principal["url"]
    cuerpo = "\n\n".join(linea(i) for i in grupo[:5])
    if len(grupo) > 5:
        cuerpo += f"\n\n…y {len(grupo) - 5} más."
    cuerpo += f"\n\nVisto: {hora(ahora)}"
    # solo entran las páginas donde de verdad se vio la venta, nunca portadas genéricas
    lugares = estado.setdefault("lugares", {})
    for i in grupo:
        if i["tipo"] == "boleteria" or (i["tipo"] == "oficial" and i["abierta"]):
            lugares[i["url"]] = i["fuente"]
        elif i.get("compra"):
            lugares[i["compra"]] = i["fuente"]
    if compra and principal["tipo"] == "noticias":
        lugares.setdefault(compra, "enlace de la noticia")
    confirmadas = list(lugares)[-6:]
    if confirmadas:
        cuerpo += "\n\nEntradas confirmadas en:\n" + "\n".join(confirmadas)
        destino = compra or confirmadas[-1]
        botones = [(f"COMPRAR en {urlparse(u).netloc.replace('www.', '')}"[:40], u) for u in reversed(confirmadas)]
    else:
        cuerpo += "\n\nTodavía no he visto ninguna página vendiendo."
        botones = [("Ver el anuncio", destino), (cfg["atajos"][0]["nombre"], cfg["atajos"][0]["url"])]
    numero = avisos.crear_issue(
        f"{titulo}: {principal['titulo'][:150]}",
        f"@{cfg['usuario_github']}\n\n## 👉 {destino}\n\n{cuerpo}\n\nCierra este issue para dejar de recibir el recordatorio.")
    llego = avisos.ntfy(titulo, cuerpo, destino, urgente=True, botones=botones, compartir=True)
    if any(i["abierta"] for i in grupo):
        abierta = next(i for i in grupo if i["abierta"])
        estado["venta"] = {"issue": numero, "titulo": abierta["titulo"][:200], "url": destino,
                           "ultimo": ahora.isoformat()}
    if not llego and not numero:
        raise RuntimeError("el aviso urgente no salió por ningún canal")


def repetir_venta(cfg, estado, ahora):
    venta = estado.get("venta")
    if not venta:
        return
    if venta.get("issue") and avisos.issue_cerrado(venta["issue"]):
        estado["venta"] = None
        return
    if ahora - datetime.fromisoformat(venta["ultimo"]) >= timedelta(minutes=58):
        avisos.ntfy("YA HAY ENTRADAS (recordatorio)",
                    f"{venta['titulo']}\n{venta['url']}\n\n{hora(ahora)}\nPara que pare, cierra el issue en GitHub.",
                    venta["url"], urgente=True, botones=[("COMPRAR", venta["url"])], compartir=True)
        venta["ultimo"] = ahora.isoformat()


def recordar(cfg, estado, ahora):
    """Alarmas a hora fija antes de la venta. Sin compartir: no van al grupo ni a los amigos."""
    hechos = estado.setdefault("recordados", [])
    pendientes = [r for r in cfg.get("recordatorios", [])
                  if r["cuando"] not in hechos and timedelta(0) <= ahora - datetime.fromisoformat(r["cuando"]) < timedelta(hours=1)]
    if pendientes:  # si se juntaron varias, suena solo la más reciente
        r = pendientes[-1]
        if avisos.ntfy(r["titulo"], r["mensaje"], r["url"], urgente=True, botones=[("Ticketmundo", r["url"])]):
            hechos.extend(x["cuando"] for x in pendientes)

def vuelta(cfg, estado, ahora, navegador):
    recordar(cfg, estado, ahora)
    repetir_venta(cfg, estado, ahora)
    nuevas, _, caidas = recolectar(cfg, estado, navegador, ahora)
    respondieron = [f["nombre"] for f in fuentes.todas(cfg) if f.get("activa", True) and estado["fuentes"].get(f["id"], {}).get("ultimo_ok")
                    and ahora - datetime.fromisoformat(estado["fuentes"][f["id"]]["ultimo_ok"]) < timedelta(hours=3)]
    urgentes, rumores, normales = frenar_rumores(nuevas, cfg, estado, ahora)
    if cfg.get("solo_venta_confirmada"):
        for item in rumores + normales:
            print(f"Sin aviso (no confirma venta): {item['titulo'][:100]}")
        rumores, normales = [], []

    for item in urgentes[:4]:
        titulo = item.get("aviso") or ("YA HAY ENTRADAS" if item["abierta"] else "FECHA DE VENTA")
        avisar_urgente([item], titulo, cfg, estado, ahora)
    if urgentes[4:]:
        avisar_urgente(urgentes[4:], "FECHA DE VENTA", cfg, estado, ahora)
    if rumores:
        avisar_urgente(rumores, "FECHA DE VENTA / PRECIOS", cfg, estado, ahora)
    if normales:
        avisos.ntfy(f"Rawayana Caracas: {len(normales)} novedad(es)",
                    "\n\n".join(linea(i) for i in normales[:4]) + f"\n\nVisto: {hora(ahora)}",
                    normales[0]["url"], compartir=True)
    if caidas:
        avisos.ntfy("Vigilante: fuentes caídas", "Llevan 6 intentos sin responder:\n" + "\n".join(caidas), silencioso=True)

    local = ahora.astimezone(CARACAS)
    hoy = local.date().isoformat()
    if local.hour >= cfg["hora_latido_caracas"] and estado.get("latido") != hoy:
        noticias = sum(" Noticias: " in n for n in respondieron)
        otras = [n for n in respondieron if " Noticias: " not in n]
        if avisos.ntfy("Sigo vigilando", f"{hora(ahora)}\nBúsquedas de noticias OK: {noticias}\nOtras fuentes OK: {', '.join(otras)}", silencioso=True):
            estado["latido"] = hoy
    print(f"Nuevas: {len(urgentes)} urgentes, {len(rumores)} de precios/venta, {len(normales)} normales")


def diagnostico(cfg, navegador):
    for fuente in fuentes.todas(cfg):
        try:
            items, _ = fuentes.leer(fuente, navegador)
            resultado = f"RESPONDE ({len(items)})"
        except Exception as e:
            resultado = f"NO ({str(e).splitlines()[0][:70]})"
        marca = "activa" if fuente.get("activa", True) else f"APAGADA: {fuente['motivo']}"
        print(f"{fuente['nombre']} | {resultado} | {marca}")


def main(modo):
    cfg = cargar("config.json")
    ahora = datetime.now(timezone.utc)
    if modo == "prueba":
        botones = [(p["nombre"], p["url"]) for p in cfg["atajos"]]
        ok = avisos.ntfy("PRUEBA (no son entradas)", f"Así llega un aviso. Toca un botón para abrir.\n{hora(ahora)}",
                         cfg["atajos"][0]["url"], urgente=True, botones=botones, compartir=True)
        print(f"ntfy: {'enviado' if ok else 'FALLÓ'}")
        if avisos.ENVIADOS_TELEGRAM:
            time.sleep(90)  # tiempo para verla en el grupo antes de borrarla
            avisos.borrar_telegram()
            print("Prueba borrada del grupo de Telegram")
        return
    navegador = fuentes.Navegador()
    try:
        if modo == "diagnostico":
            diagnostico(cfg, navegador)
            return
        estado = cargar("estado.json", {})
        try:
            vuelta(cfg, estado, ahora, navegador)
        finally:
            (RAIZ / "estado.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        navegador.cerrar()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1] if len(sys.argv) > 1 else "vigilar")
