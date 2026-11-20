# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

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
