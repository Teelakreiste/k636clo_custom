# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [Sin publicar]

### Añadido

- Modo ahorro: si los colores no cambian, el motor reenvía a 5 fps; cualquier cambio vuelve a la
  frecuencia completa en el siguiente tick. Activado por defecto tras probarlo en hardware.
- `tools/chroma_prueba.py`: patrón de prueba por la API REST del Chroma SDK.
- Sección de solución de problemas en el README.
- Fuente **Prismatik**: el teclado sigue al ambilight leyendo su API (solo lectura), con realce de
  saturación e intensidad.
- Mezcla por capas en el motor: con `transparent_black`, el negro de una fuente deja ver la de abajo
  (Chroma de Artemis encima de Prismatik).
- Pestañas con desplazamiento; pestaña renombrada a "Chroma / Ambi".
- Ejecutable para Windows con PyInstaller (`packaging/build_exe.py`), autocomprobación `--check`
  y actualización automática de la entrada de inicio con Windows.

### Corregido

- El botón *Pintar selección* no hacía nada (recibía el bool de `clicked` como color).
- Una desconexión del teclado ya no cuenta como error del motor.
- Documentación: Artemis sí reintenta la conexión cada 30 s.

## [0.2.0] — 2026-11-20

### Añadido

- `LiveEngine`: stream continuo en vivo con prioridad de fuentes, brillo por software,
  reconexión automática (desconexión y suspensión) y paradas de seguridad.
- Efectos por software: ola arcoíris, espectro, respiración, estrellas, color fijo, degradado,
  por tecla y apagado. `distribute` reparte pocos colores en zonas (columnas, filas, principal).
- Servidor del SDK de OpenRGB (protocolo ≤ 4, solo modo Direct, 127.0.0.1): el K636 aparece en
  Artemis y otros clientes, que permiten Razer Chroma por tecla.
- Cliente de Razer Chroma Broadcast (5 colores) con App ID configurable.
- Aplicación de escritorio `k636-gui` (PySide6): vista previa en vivo, pintado por tecla, efectos,
  integraciones, bandeja del sistema, instancia única, inicio con Windows, registro en archivo.
- Excepciones `DeviceNotFound` y `SignatureError`.
- Documentación: `docs/CHROMA.md` y `docs/ARQUITECTURA.md`.
- Tests del motor, del servidor OpenRGB (con cliente real), de Chroma Broadcast y de la interfaz.

### Cambiado

- `live` del CLI envía a 28 fps por defecto (un frame suelto no se ve en el teclado).
- `K636.open()` cierra siempre los handles ya abiertos si falla.

## [0.1.0] — 2026-11-20

### Añadido

- Protocolo del K636 a partir de 13 capturas USBPcap del software oficial (`docs/PROTOCOLO.md`).
- Mapa de 94 teclas a sus índices de LED, generado desde el `Cfg.ini` oficial (`k636/keymap.py`).
- Clase `K636`: `identify`, `get_state`, `set_key_color`, `set_all_colors`, `set_effect`,
  `set_brightness`, `set_speed`, `live_frame` y `live_slots`.
- Lista blanca de paquetes, firma obligatoria y parada al primer error (`docs/SEGURIDAD.md`).
- CLI `k636`; los comandos persistentes exigen `--persistente`.
- 13 tests que comparan el driver con las capturas byte a byte, usando fixtures filtrados.
- Herramientas: enumeración HID, descriptores, analizador de pcapng, extractor de fixtures y
  generador del mapa.
- Registro de pruebas en hardware (`docs/PRUEBAS_HARDWARE.md`).
