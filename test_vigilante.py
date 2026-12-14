import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import vigilante
from filtro import clasificar

CFG = vigilante.cargar("config.json")
HOY = datetime(2026, 12, 10, 15, tzinfo=timezone.utc)


def noticia(titulo, resumen="", url="https://eldiario.com/x", fecha=HOY):
    return {"id": titulo, "tipo": "noticias", "titulo": titulo, "resumen": resumen, "url": url,
            "fecha": fecha, "fuente": "prueba"}


def enlace(url, titulo="", tipo="boleteria"):
    return {"id": url, "tipo": tipo, "titulo": titulo or url, "url": url, "fuente": "prueba"}


class Filtro(unittest.TestCase):
    def test_venta_nueva_es_urgente_y_abierta(self):
        j = clasificar(noticia("Ya están a la venta las entradas de Rawayana en Caracas"), CFG)
        self.assertEqual((j["urgencia"], j["abierta"]), ("urgente", True))

    def test_fecha_de_preventa_es_urgente_fuerte(self):
        j = clasificar(noticia("Rawayana en Caracas: la preventa Banesco inicia el 15 de diciembre"), CFG)
        self.assertEqual((j["urgencia"], j["fuerte"], j["abierta"]), ("urgente", True, False))

    def test_precios_es_urgente_pero_no_fuerte(self):
        j = clasificar(noticia("Revelan los precios para Rawayana en Caracas"), CFG)
        self.assertEqual((j["urgencia"], j["fuerte"]), ("urgente", False))

    def test_rumor_no_cuenta_como_venta_confirmada(self):
        j = clasificar(noticia("Rawayana en Caracas: Banesco tendría la preventa exclusiva"), CFG)
        self.assertEqual((j["fuerte"], j["abierta"]), (False, False))

    def test_otra_novedad_de_caracas_es_normal(self):
        j = clasificar(noticia("Rawayana cuelga una pancarta gigante en Caracas"), CFG)
        self.assertEqual(j["urgencia"], "normal")

    def test_noticia_vieja_se_ignora(self):
        vieja = datetime(2024, 11, 1, tzinfo=timezone.utc)
        self.assertIsNone(clasificar(noticia("Salen a la venta entradas de Rawayana en Caracas", fecha=vieja), CFG))
        self.assertIsNone(clasificar(noticia("Reembolso de entradas de Rawayana en Caracas 2024"), CFG))

    def test_otra_ciudad_se_ignora(self):
        self.assertIsNone(clasificar(noticia("Ya están a la venta las entradas de Rawayana en Lima"), CFG))
        self.assertIsNone(clasificar(enlace("https://ticketplate.com/rawayana-miami-2704"), CFG))

    def test_el_nombre_del_medio_no_cuenta_como_ciudad(self):
        j = clasificar(noticia("Rawayana anuncia conciertos en Caracas - Noticias Barquisimeto"), CFG)
        self.assertEqual(j["urgencia"], "normal")

    def test_reventa_se_ignora(self):
        self.assertIsNone(clasificar(noticia("Rawayana Caracas tickets", url="https://www.viagogo.com/x"), CFG))
        self.assertIsNone(clasificar(noticia("Entradas Rawayana Caracas - StubHub"), CFG))
        self.assertIsNone(clasificar(enlace("https://seatgeek.com/rawayana-tickets"), CFG))

    def test_otro_artista_se_ignora(self):
        self.assertIsNone(clasificar(noticia("Salen a la venta entradas de Shakira en Caracas"), CFG))
        self.assertIsNone(clasificar(enlace("https://lasso2027.ticketmundo.com.ve/"), CFG))

    def test_boleteria_publica_el_evento(self):
        j = clasificar(enlace("https://rawayana2027.ticketmundo.com.ve/"), CFG)
        self.assertEqual((j["urgencia"], j["abierta"]), ("urgente", True))

    def test_alias_no_coincide_a_mitad_de_palabra(self):
        self.assertIsNone(clasificar(enlace("https://www.banesco.com/promociones/jueves-en-casa", tipo="banco"), CFG))
        self.assertIsNotNone(clasificar(enlace("https://es-en-casa.ticketmundo.com.ve/"), CFG))

    def test_web_oficial_con_boton_de_caracas(self):
        j = clasificar(enlace("https://boleteria.com/e/1", "ABR 2Caracas, VEEstadio MonumentalTickets", "oficial"), CFG)
        self.assertEqual(j["abierta"], True)
        self.assertIsNone(clasificar(enlace("https://eticket.cr/e", "DIC 12San José, CRParque VivaTickets", "oficial"), CFG))


def post(texto, propia=False, compra=None):
    return {"id": texto, "tipo": "red", "titulo": texto, "url": "https://www.threads.net/p", "propia": propia,
            "compra": compra, "fuente": "prueba"}


class Redes(unittest.TestCase):
    def test_banda_anuncia_preventa_sin_nombrar_ciudad(self):
        j = clasificar(post("Preventa Banesco este 15 de diciembre", propia=True), CFG)
        self.assertEqual((j["urgencia"], j["fuerte"]), ("urgente", True))

    def test_banda_hablando_de_otro_pais_se_ignora(self):
        self.assertIsNone(clasificar(post("Entradas disponibles en Costa Rica", propia=True), CFG))
        self.assertIsNone(clasificar(post("Gracias por tanto", propia=True), CFG))

    def test_cuenta_ajena_solo_cuenta_si_nombra_a_la_banda(self):
        self.assertIsNone(clasificar(post("Manuel Turizo en Caracas, entradas a la venta"), CFG))
        self.assertEqual(clasificar(post("Rawayana en Caracas: entradas disponibles"), CFG)["urgencia"], "urgente")
        self.assertEqual(clasificar(post("El cierre de Donde es el after es en Venezuela"), CFG)["urgencia"], "normal")

    def test_preventa_con_dia_de_la_semana_es_confirmada(self):
        self.assertTrue(clasificar(noticia("Rawayana Caracas: la preventa sera este lunes"), CFG)["fuerte"])

    def test_enlace_de_boleteria_abre_la_venta(self):
        j = clasificar(post("Es en casa", propia=True, compra="https://x.ticketmundo.com.ve/"), CFG)
        self.assertEqual(j["abierta"], True)


class Vuelta(unittest.TestCase):
    def correr(self, estado, items, ahora=HOY, falla=False):
        cfg = {**CFG, "motores_noticias": [], "fuentes": [{"id": "b", "nombre": "B", "tipo": "boleteria", "modo": "navegador", "url": "x"}]}

        def leer(fuente, navegador):
            if falla:
                raise RuntimeError("caída")
            return [dict(i) for i in items], []

        with mock.patch("fuentes.leer", leer), mock.patch("avisos.ntfy", return_value=True) as ntfy, \
                mock.patch("avisos.crear_issue", return_value=7), mock.patch("avisos.issue_cerrado", return_value=False):
            vigilante.vuelta(cfg, estado, ahora, None)
        return [c.args[0] for c in ntfy.call_args_list if c.args[0] != "Sigo vigilando"]

    def test_primera_vuelta_calla_y_luego_solo_avisa_lo_nuevo(self):
        estado, viejo = {}, enlace("https://x.com/rawayana-caracas-a")
        self.assertEqual(self.correr(estado, [viejo]), [])
        nuevo = enlace("https://x.com/rawayana-caracas-b")
        self.assertEqual(self.correr(estado, [viejo, nuevo]), ["YA HAY ENTRADAS"])
        self.assertEqual(self.correr(estado, [viejo, nuevo]), [])

    def test_venta_abierta_se_repite_cada_hora(self):
        estado = {}
        self.correr(estado, [])
        self.correr(estado, [enlace("https://x.com/rawayana")])
        self.assertEqual(self.correr(estado, [], HOY + timedelta(minutes=20)), [])
        self.assertEqual(self.correr(estado, [], HOY + timedelta(minutes=61)), ["YA HAY ENTRADAS (recordatorio)"])

    def test_el_aviso_solo_trae_paginas_donde_se_vio_la_venta(self):
        estado = {}
        self.correr(estado, [])
        self.correr(estado, [enlace("https://rawayana.ticketmundo.com.ve/")])
        self.assertEqual(list(estado["lugares"]), ["https://rawayana.ticketmundo.com.ve/"])

    def test_recordatorio_de_venta_suena_una_vez_a_su_hora(self):
        estado, hora = {}, datetime.fromisoformat("2026-12-22T09:46:00-04:00")
        self.assertEqual(self.correr(estado, [], hora), ["Venta en 15 min (recordatorio)"])
        self.assertEqual(self.correr(estado, [], hora + timedelta(minutes=2)), [])

    def test_fuente_caida_avisa_una_sola_vez(self):
        estado = {}
        avisos_enviados = [t for i in range(9) for t in self.correr(estado, [], HOY + timedelta(hours=i), falla=True)]
        self.assertEqual(avisos_enviados, ["Vigilante: fuentes caídas"])


if __name__ == "__main__":
    unittest.main()
