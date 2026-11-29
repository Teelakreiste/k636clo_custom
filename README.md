# k636 — driver abierto de iluminación para el Redragon K636

Control de la iluminación RGB por tecla del teclado **Redragon K636** (USB `258A:0049`,
chip Sinowealth BYK916) sin el software oficial, con aplicación de escritorio, efectos propios e
integración con **Razer Chroma** (por tecla vía Artemis, o 5 colores vía Chroma Broadcast).

El protocolo se obtuvo capturando el tráfico USB del software oficial (`KeyboardDrv.exe`).
El driver **solo envía paquetes con la forma exacta de esas capturas**.

> ⚠️ **El VID/PID `258A:0049` lo comparten muchos teclados distintos** (Redragon K617, K622,
> K631, K668, FL Esports F11, BY Tech GK850…). Herramientas que asumieron la disposición de
> otro modelo **han brickeado teclados**. Este driver comprueba la firma del K636 antes de
> escribir, pero úsalo solo con un K636. Lee [docs/SEGURIDAD.md](docs/SEGURIDAD.md).

## Estado

| Función | Estado |
|---|---|
| Identificación y lectura de configuración | ✅ Probado en hardware |
| Colores **en vivo** (RAM, sin escribir en la flash) | ✅ Probado en hardware |
| Colores por tecla persistentes (Self-define) | ✅ Probado en hardware (una tecla) |
| Efectos, brillo, velocidad (persistentes) | ✅ Bytes idénticos a las capturas · ✅ cambio de efecto probado en hardware |
| Color fijo de los efectos (paleta) | ⛔ No implementado: falta una captura que cambie la paleta |
| Aplicación de escritorio (efectos, pintado por tecla, bandeja) | ✅ Probada en hardware (efectos, pintado, reconexión) |
| Razer Chroma vía Artemis (servidor SDK de OpenRGB) | ✅ Probado en hardware de punta a punta (Wallpaper Engine → Chroma → Artemis → K636) |
| Seguir al ambilight Prismatik (sin segunda captura) | ✅ Probado en hardware |
| Razer Chroma Broadcast (5 colores por zonas) | ✅ Tests con DLL simulada · requiere App ID de Razer |

El detalle de cada prueba está en [docs/PRUEBAS_HARDWARE.md](docs/PRUEBAS_HARDWARE.md).

## Instalación

Requisitos: Windows 10/11, Python ≥ 3.10 y el K636 conectado por **cable USB**.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[gui]"        # o ".[dev]" para desarrollar (tests, cliente OpenRGB)
```

**Cierra el software oficial** (`KeyboardDrv.exe`, también desde la bandeja del sistema)
antes de usar el driver, para que los dos no escriban a la vez.

## Uso

### Aplicación de escritorio

```bash
k636-gui            # o: python -m k636.gui
```

- **Iluminación:** ola arcoíris, espectro, respiración, estrellas, color fijo, degradado, por
  tecla y apagado, con velocidad, dirección y brillo.
- **Pintar por tecla:** selecciona teclas (clic o arrastrar; Ctrl para sumar) → *Pintar selección*.
- **Chroma / Ambi:** seguir a Prismatik (ambilight), servidor para Artemis (Chroma por tecla) y Razer Chroma Broadcast. Ver [docs/CHROMA.md](docs/CHROMA.md).
- **Opciones:** fps, ahorro en reposo (5 fps cuando los colores no cambian; activado por defecto), apagar al salir, iniciar minimizado, iniciar con Windows.
- Sigue funcionando en la bandeja del sistema al cerrar la ventana. Se reconecta sola si
  desconectas el teclado o la PC vuelve de la suspensión.

Todo lo que hace la aplicación va al teclado **en vivo**: no escribe en la flash.

### Ejecutable para Windows (sin Python)

```bash
pip install -e ".[dev]"
python packaging/build_exe.py      # → dist/K636 Lighting/K636 Lighting.exe
```

Copia la carpeta `dist/K636 Lighting` entera a donde quieras y abre `K636 Lighting.exe`.
`"K636 Lighting.exe" --check` verifica la instalación sin abrir el teclado. Si el inicio con Windows
estaba activado con otra instalación, el .exe lo actualiza solo al abrirse.

### Línea de comandos

```bash
k636 info                          # solo lectura: firma del modelo y efecto actual
k636 live Esc=ff0000 W=00ff00      # colores en vivo durante 5 s (no se guardan)
k636 list-keys                     # nombres de tecla válidos
k636 list-effects                  # efectos de hardware

# Los comandos que escriben en la flash exigen --persistente:
k636 --persistente key Esc=ff0000  # una tecla, conserva las demás
k636 --persistente all 0000ff      # todas las teclas
k636 --persistente effect 3        # Rainbow
k636 --persistente brightness 2    # 0..4, efecto activo
k636 --persistente speed 4         # 1..4, efecto activo

k636 --dry-run -v --persistente all ff0000   # muestra los paquetes sin abrir el teclado
```

### Desde Python

```python
import time
from k636 import K636

with K636() as kb:
    kb.identify()                                  # obligatorio: verifica la firma del K636
    print(kb.get_state())

    # En vivo: hay que mandar frames de forma continua (~28 fps); el último se queda al parar.
    for _ in range(100):
        kb.live_frame({"Esc": (255, 0, 0), "W": (0, 255, 0)})
        time.sleep(0.036)

    # Persistente (flash): úsalo poco, nunca para animaciones.
    kb.set_key_color("Esc", (255, 0, 0))
    kb.set_effect(12)                              # Reaction
```

## Modos de iluminación

| | En vivo (`live_frame`) | Persistente (`set_all_colors`, `set_effect`…) |
|---|---|---|
| Dónde se guarda | RAM del teclado | Flash del teclado |
| Al desconectar el teclado | Vuelve al efecto guardado | Se mantiene |
| Frecuencia | Continua, ~28 fps | Puntual (como el botón "Aplicar") |
| Uso | Chroma, animaciones, interfaz | Efecto o colores por defecto |

## Estructura

```text
k636/                 paquete Python
  driver.py           clase K636: transporte con lista blanca, config, por tecla, en vivo
  keymap.py           94 teclas → índices de LED (generado desde el Cfg.ini oficial)
  effects.py          efectos por software y reparto de pocos colores en zonas
  engine.py           motor en vivo: stream, prioridades, reconexión, paradas de seguridad
  openrgb_server.py   servidor del SDK de OpenRGB (Artemis y otros clientes)
  chroma_broadcast.py cliente de Razer Chroma Broadcast
  prismatik.py        lector de la API de Prismatik (ambilight)
  settings.py         preferencias de la aplicación
  gui/                aplicación de escritorio (PySide6)
  cli.py              línea de comandos
  data/               plantillas de paquetes constantes extraídas de las capturas
tools/                utilidades de investigación (enumerar HID, descriptores, captura, mapa)
tests/                tests que comparan el driver con las capturas byte a byte
  fixtures/           feature reports del teclado extraídos de las capturas (sin pulsaciones)
docs/
  ARQUITECTURA.md     módulos, hilos, prioridades y estados
  CHROMA.md           integración con Razer Chroma (Artemis, Broadcast) y opciones descartadas
  PROTOCOLO.md        especificación del protocolo
  HALLAZGOS.md        identificación del chip y comparación con drivers existentes
  CAPTURA.md          cómo capturar el tráfico del software oficial
  SEGURIDAD.md        reglas de seguridad del proyecto
  PRUEBAS_HARDWARE.md registro de pruebas en el teclado real
```

## Desarrollo

```bash
pytest                                    # 38 tests, ninguno toca el teclado real
python tools/enumerar_hid.py              # lista interfaces HID (solo lectura)
python tools/descriptores.py              # report descriptors del K636 (solo lectura)
python tools/analizar_captura.py capturas/02_esc_rojo.pcapng --dev 3
python tools/extraer_fixtures.py          # regenera tests/fixtures desde capturas/
python tools/generar_mapa.py              # regenera k636/keymap.py desde el Cfg.ini
python tools/chroma_prueba.py 30          # patrón de prueba vía Chroma (Esc rojo, WASD verde…)
```

Las capturas `.pcapng` completas **no se versionan**: USBPcap registra todo el bus USB,
incluidas las pulsaciones de teclas. Los tests usan solo los feature reports filtrados.

Toda contribución que envíe un paquete nuevo al teclado debe venir con la captura del software
oficial que lo origina (ver [docs/SEGURIDAD.md](docs/SEGURIDAD.md)).

## Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| Las letras no escriben y hacen atajos (abren ventanas, seleccionan…); las flechas sí funcionan | Una tecla modificadora (Ctrl, Alt, Shift, Win) quedó "pegada" en Windows, por ejemplo al desconectar el teclado con una tecla pulsada | Pulsar y soltar cada modificadora en ambos lados, o Ctrl+Alt+Supr → Esc, o reconectar el teclado. Si pasa **sin** haber desconectado y con k636 abierto, repórtalo: se probaría a bajar los fps |
| La aplicación dice "buscando teclado" | Teclado desconectado o en otro modo | Conectarlo por cable; se reconecta solo |
| La aplicación está en "fallo" | Firma incorrecta o 3 errores USB seguidos | Desconectar y reconectar el teclado y pulsar *Reintentar* |
| Artemis no muestra el K636 | k636 no está abierto, o lleva menos de 30 s | Abrir k636 (o activar *Iniciar con Windows*); Artemis reintenta cada 30 s |
| Chroma no llega al teclado | Artemis no está al final de la prioridad de Chroma | Ver [docs/CHROMA.md](docs/CHROMA.md), paso 4 |
| "No se pudo abrir el puerto 6742" | OpenRGB tiene su servidor abierto | Cerrar OpenRGB o cambiar el puerto en los dos programas |

## Hoja de ruta

1. Reparto más nítido para Prismatik (zonas más definidas) o modo "colores puros".
2. Efecto reactivo a las teclas pulsadas.
3. Captura del cambio de color de un efecto, para implementar la paleta.

## Referencias

- [redragon_k622_rgb_cli](https://github.com/Saka-CS/redragon_k622_rgb_cli): misma familia, protocolo e informe de incidente.
- [k668-re](https://github.com/ejrydhfs/k668-re): ingeniería inversa de `KeyboardDrv.exe`, `SendMusicData`.
- [drakelight](https://github.com/DavidMakin/drakelight): enfoque de lectura, validación y escritura mínima.
- [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB): detector `258A:0049` desactivado por bricks.

Proyecto no oficial, sin relación con Redragon ni Razer. Úsalo bajo tu propio riesgo.

## Licencia

[MIT](LICENSE). Sin relación con Redragon ni Razer; úsalo bajo tu responsabilidad (ver [docs/SEGURIDAD.md](docs/SEGURIDAD.md)).
