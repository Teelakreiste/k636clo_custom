# Política de seguridad del driver

Este documento explica qué puede enviar el driver al teclado y por qué.
Cualquier cambio que agregue un paquete nuevo debe cumplirlo.

## Contexto: por qué esto importa

- `258A:0049` es un VID/PID genérico de Sinowealth que usan muchos teclados con
  **disposiciones de memoria distintas**. OpenRGB desactivó su detector porque escribir la
  disposición de otro modelo **brickeó teclados Redragon**.
- En un Redragon K622, unas 330 escrituras de prueba al bloque persistente `09 d0` dejaron el
  teclado **sin enumerar por USB**. Una copia de seguridad no sirve si el teclado no aparece
  ([informe del incidente](https://github.com/Saka-CS/redragon_k622_rgb_cli/blob/main/docs/INCIDENT-2026-11-03.md)).
- Un teclado que no enumera solo se recupera por hardware (programador ISP) o por garantía.

## Reglas

1. **Solo paquetes capturados.** Toda cabecera que envía el driver aparece byte a byte en una
   captura del software oficial (`docs/PROTOCOLO.md`). Si un paquete no se entiende, no se envía.
2. **Una sola puerta de salida.** Todo pasa por `K636._send`, que valida contra una lista
   blanca: identificación, lectura de configuración, frame en vivo `08 0a 7a 01`, frame por tecla
   `09 bc` (cola idéntica a la capturada), bloque `09 c0` idéntico y configuración `03 b6`.
3. **Firma obligatoria.** Antes de escribir se lee la firma (`05 05 81` →
   `05 01 02 00 00 00 01 5d`) y los marcadores `5a a5` de la configuración. Si algo no coincide,
   el driver se niega a escribir.
4. **Lectura, modificación mínima, escritura.** La configuración se lee del teclado y se devuelve
   cambiando solo los offsets documentados (efecto, indicador por tecla, color, velocidad y brillo
   de cada efecto).
5. **Detenerse al primer error.** Cualquier fallo de USB marca el dispositivo como roto. No hay
   reintentos; hay que reconectar el teclado.
6. **La flash se usa lo mínimo.** Las animaciones y Chroma usan solo el frame en vivo (RAM). Los
   comandos persistentes del CLI exigen `--persistente`.
7. **Nunca:** firmware, bootloader, actualización, borrado, keymap (`04 xx`), macros, paleta
   (todavía sin captura que la cambie), bloque `09 d0` ni barridos de offsets o valores.
8. **Integraciones solo en vivo.** El servidor OpenRGB expone únicamente el modo *Direct*, ignora
   `UPDATEMODE`/`SAVEMODE` y escucha solo en `127.0.0.1`. Chroma Broadcast solo aporta colores.
   Ninguna integración puede escribir en la flash.
9. **El motor se detiene solo.** Con firma incorrecta, o con 3 errores seguidos estando el teclado
   conectado, pasa a `fallo` y no reintenta hasta que el usuario lo pide.
10. **No interrumpir una escritura.** No desconectes el teclado mientras se ejecuta un comando
   persistente (dura unos 200 ms).

## Cómo agregar un paquete nuevo

1. Capturar el software oficial haciendo **una sola acción** (`docs/CAPTURA.md`).
2. Analizarla con `tools/analizar_captura.py` y documentarla en `docs/PROTOCOLO.md`.
3. Extraer los fixtures (`tools/extraer_fixtures.py`) y agregar un test que compare el paquete
   generado con el capturado, byte a byte.
4. Ampliar la lista blanca de `_validate_out` lo justo para ese paquete.
5. Probarlo en hardware con **una tecla o un valor**, con copia previa de la configuración, y
   anotarlo en `docs/PRUEBAS_HARDWARE.md`.

## Recuperación

| Situación | Qué hacer |
|---|---|
| Colores o efecto raros, el teclado funciona | `k636 --persistente effect <n>` o el software oficial. Si no basta, reset de fábrica (Fn+Esc unos 3 s). |
| El driver dice "hubo un error antes" | Desconectar y reconectar el teclado. |
| Restaurar la configuración anterior | Las copias están en `backups/` (aún sin comando de restauración). |
| El teclado no aparece en USB | Otro cable o puerto. Si sigue igual: garantía, o recuperación ISP de Sinowealth (avanzado). |
