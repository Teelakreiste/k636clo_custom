# Arquitectura

```text
                ┌──────────────────────── k636-gui (PySide6) ─────────────────────────┐
                │  KeyboardView (vista previa + selección)    pestañas de ajustes      │
                │  Settings (%APPDATA%/k636/settings.json)    icono en la bandeja      │
                └───────┬──────────────────────┬──────────────────────┬───────────────┘
                        │ effect               │ push_external         │ push_external
                        ▼                      │ (prioridad 2)         │ (prioridad 1)
 effects.py ──► LiveEngine (hilo k636-live) ◄──┴── OpenRGBServer ◄─────┼── Artemis / clientes OpenRGB
                        │                                              │
                        │                                   ChromaBroadcast ◄── Synapse (5 colores)
                        ▼
                  driver.K636 ── lista blanca ── hidapi ── USB (report 0x08, RAM)

 cli.py ──► driver.K636 ── (solo con --persistente) ── reports 0x05/0x06 (flash)
```

## Módulos

| Módulo | Responsabilidad |
|---|---|
| `driver.py` | Transporte HID, **lista blanca de paquetes**, firma, configuración, frames por tecla y frame en vivo. Única puerta al USB. |
| `keymap.py` | 94 teclas → `packet_slot` (matriz persistente), `cfg_slot` (frame en vivo) y posición en pantalla. Generado desde el `Cfg.ini`. |
| `effects.py` | Efectos calculados en el PC (`render(t) -> {tecla: rgb}`), brillo por software, `distribute` (pocos colores → zonas). |
| `engine.py` | `LiveEngine`: hilo dueño del dispositivo, ritmo fijo de frames, composición de fuentes por prioridad, reconexión y paradas de seguridad. |
| `openrgb_server.py` | Servidor TCP del SDK de OpenRGB (protocolo ≤ 4), solo modo *Direct*. |
| `chroma_broadcast.py` | Cliente ctypes de `RzChromaBroadcastAPI64.dll`. |
| `settings.py` | Preferencias con escritura atómica; construye el efecto activo. |
| `gui/` | Ventana, vista del teclado, bandeja, inicio automático. |
| `cli.py` | Línea de comandos. Lo persistente exige `--persistente`. |

## Hilos

- **Interfaz (Qt):** nunca toca el USB. Recibe estado y frames del motor por señales Qt
  (`Bridge`), que son seguras entre hilos.
- **`k636-live`:** el único que usa el `K636`. Compone, escala el brillo, envía y duerme hasta el
  siguiente tick (`time.monotonic`). Si se atrasa (p. ej. al volver de una suspensión), se
  resincroniza en vez de enviar en ráfaga.
- **OpenRGB:** un hilo que acepta conexiones y otro por cliente. Solo actualizan un diccionario
  bajo lock y llaman a `push_external`.
- **Chroma Broadcast:** callbacks en un hilo de Razer. Solo calculan zonas y llaman a `push_external`.

## Composición de fuentes

En cada tick, el motor elige la fuente externa válida con mayor prioridad (a igualdad, la más
reciente). Si no hay ninguna, usa el efecto local.

| Fuente | Prioridad | Caducidad |
|---|---|---|
| OpenRGB | 2 | hasta que se desconecta el último cliente |
| Chroma Broadcast | 1 | hasta `NOT_LIVE` |
| Efecto local | — | siempre |

## Estados del motor y recuperación

| Estado | Cuándo | Qué hace |
|---|---|---|
| `buscando teclado` | No está conectado, o se desconectó | Revisa cada 1 s; al volver, comprueba la firma otra vez |
| `conectado` | Firma correcta | Envía frames a `fps` |
| `fallo` | Firma incorrecta, o 3 errores seguidos **con el teclado presente** | Se detiene. Solo sigue con *Reintentar* |
| `detenido` | Pausa o salida | — |

Un error aislado (p. ej. al reanudar tras la suspensión) se reintenta con espera exponencial
(1 → 10 s). El contador vuelve a cero tras 10 s transmitiendo bien.

## Tests

| Archivo | Qué cubre |
|---|---|
| `test_vs_capturas.py` | El driver genera byte a byte los paquetes del software oficial |
| `test_engine.py` | Stream, brillo, prioridad y caducidad, reconexión, firma incorrecta, parada por errores |
| `test_openrgb_server.py` | Formato en versiones 0–4 y cliente real `openrgb-python` |
| `test_chroma_broadcast.py` | GUID, estructura, callback y errores con una DLL simulada |
| `test_gui.py` | La ventana con motor simulado: stream, pintado, brillo, OpenRGB de punta a punta |

Ningún test toca el teclado real.
