# vigilante-entradas

Revisa cada 3 minutos noticias, redes sociales, boleterías y páginas oficiales, y avisa al teléfono (ntfy.sh) y por correo
(issues de GitHub) cuando hay novedades sobre la venta de entradas de un concierto. No compra nada ni llena formularios.

Evento actual: **Rawayana en Caracas, 2 y 3 de abril de 2027**.

## Para vigilar otro concierto
Cambia solo `config.json` (artista, alias, fechas, ciudad, búsquedas y fuentes) y borra `estado.json`.
La primera vuelta guarda lo que ya existe sin avisar.

## Uso
- Secreto del repo `NTFY_TOPIC`: tema largo y aleatorio de ntfy.
- Opcional, para compartir con amigos: secretos `TELEGRAM_TOKEN` (bot) y `TELEGRAM_CHAT` (canal).
- Opcional, alarma en iPhone: secreto `BARK_KEY` (clave de la app Bark).
- Opcional: secreto `NTFY_TOPIC_AMIGOS`, tema aparte para compartir (solo recibe avisos del evento).
- Actions > *Vigilar entradas* > *Run workflow*: `vigilar`, `prueba` (aviso urgente de prueba) o `diagnostico`.
- Para apagarlo: Actions > *Vigilar entradas* > `...` > *Disable workflow*.
- Pruebas: `python -m unittest`.

## En la PC (Windows)
`escucha_pc.ps1` revisa el tema cada 20 segundos: con un aviso urgente suena una alarma, abre las páginas de venta
y muestra una ventana. Necesita el tema en `%USERPROFILE%\secretos\vigilante-entradas-ntfy.txt`.
Se enciende con doble clic en `escuchar.cmd`. Para que arranque con Windows, pon un acceso directo
de ese archivo en la carpeta de Inicio (`shell:startup`).

Para manejarlo todo (estado, prueba, sumar amigos a Bark, revisar sin VPN, apagar y encender): doble clic en `panel.cmd`.

## Avisos
Los botones y la PC abren solo las páginas donde el vigilante vio la venta.

Con `solo_venta_confirmada: true` (así está ahora) solo suenan fecha de venta, preventa, entradas a la venta
o una boletería publicando el evento. Lo demás queda en el registro sin avisar.

- **Urgente** (prioridad máxima + issue): boletería o banco publica el evento, o noticia de venta, preventa, precios o plataforma.
  Las que son solo rumor o precios suenan fuerte como máximo una vez cada 6 horas; el resto llega como normal.
- **Venta abierta:** se repite cada hora hasta que se cierre el issue.
- Una fuente que falla 6 veces seguidas avisa una sola vez. A las 9 a. m. llega "Sigo vigilando".
