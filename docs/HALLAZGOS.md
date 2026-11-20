# Hallazgos — Redragon K636CLO

## 1. Identificación (hecho, solo lectura)

| Dato | Valor |
|---|---|
| VID:PID | **258A:0049** (Sinowealth, se reporta como "BY Tech / Gaming Keyboard") |
| MCU probable | Sinowealth SH68F90A / BYK916 (el `Cfg.ini` dice `//K916 RGB`) |
| Software oficial | `C:\Program Files (x86)\Redragon K636WGC-RGB\KeyboardDrv.exe` (misma familia que K617/K622/K631/K668) |

Interfaces (salida de `tools/descriptores.py`):

| Interfaz | Usage page / usage | Report ID | Tipo | Tamaño (sin ID) | Uso |
|---|---|---|---|---|---|
| IF0 | 0x0001 / 0x06 | — | Input | 8 | Teclado normal (no tocar) |
| IF1 Col01 | 0x0001 / 0x80 | 0x01 | Input | 1 | System control |
| IF1 Col02 | 0x000C / 0x01 | 0x02 | Input | 2 | Multimedia |
| IF1 Col03 | 0xFF00 / 0x01 | 0x03 | Input | 3 | Vendor |
| IF1 Col04 | 0x0001 / 0x06 | 0x04 | Input | 15 | Teclas NKRO |
| **IF1 Col05** | 0xFF00 / 0x01 | **0x05** | **Feature** | **5** | Buzón de comandos cortos |
| **IF1 Col06** | 0xFF00 / 0x01 | **0x06** | **Feature** | **1031** | Bloques de config/LEDs (persistentes) |
| IF1 Col07 | 0x0001 / 0x02 | 0x07 | Input | 7 | Ratón (macros) |
| **IF1 Col08** | 0xFF00 / 0x01 | **0x08** | **Feature** | **381** | Frame RGB "en vivo" (modo música), ver abajo |

En Windows cada colección es un "path" HID distinto: para mandar el report 0x06 hay que abrir
el path `...MI_01&Col06...`, para el 0x05 el `Col05`, y para el 0x08 el `Col08`.

> `VID_1A34&PID_F517 "Receiver Update"` **no es el teclado** (es un receptor de otro
> dispositivo con interfaz de actualización). No hay que tocarlo nunca.

## 2. Drivers existentes

| Proyecto | ¿Soporta 258A:0049? | Conclusión |
|---|---|---|
| **OpenRGB** | Tenía el detector "FL ESPORTS F11" con este mismo VID/PID, **desactivado** porque Redragon reutiliza el par VID/PID y escribir con la disposición equivocada **brickeó teclados Redragon**. | No usar su controlador tal cual. |
| **rgb_keyboard (dokutan)** | No. Solo chips Sonix 0x0C45 (K552, K556, K550…). | No aplica. |
| Redragon **K622** CLI (Saka-CS) | Sí, mismo VID/PID y mismo `KeyboardDrv.exe`. Protocolo verificado en hardware. | Mejor referencia para los bloques persistentes (`03 c6`, `08 c8`, `09 cc`). Tiene un **informe de incidente**: un barrido de escrituras al bloque `09 d0` dejó el teclado muerto. |
| Redragon **K668** RE (ejrydhfs) | Sí, y su descriptor **también declara el report 0x08**, igual que el nuestro. | Documenta `SendMusicData` (report 0x08), que sería el modo en vivo. |
| drakelight (K631) | Sí | Buen modelo de seguridad: lee el bloque, valida y cambia ≤3 bytes. |

Fuentes: [OpenRGB SinowealthControllerDetect.cpp](https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/master/Controllers/SinowealthController/SinowealthControllerDetect.cpp),
[rgb_keyboard](https://github.com/dokutan/rgb_keyboard),
[redragon_k622_rgb_cli](https://github.com/Saka-CS/redragon_k622_rgb_cli),
[k668-re](https://github.com/ejrydhfs/k668-re),
[drakelight](https://github.com/DavidMakin/drakelight).

### Por qué igual hay que capturar

Los modelos de esta familia comparten opcodes pero **no direcciones**: el K622 usa
`03 c6` para la config y el K668 usa `03 b6`, y el desplazamiento del byte de modo cambia
entre modelos. Mandar un bloque con la dirección o la disposición equivocada es exactamente
lo que brickeó teclados. Por eso **nada se envía al teclado hasta que la captura del software
oficial del K636 confirme cada cabecera**.

## 3. Mapa de LEDs (hecho)

`tools/generar_mapa.py` lee el `Cfg.ini` oficial y genera `k636/keymap.py` con las 94 teclas.
Cada tecla tiene dos índices:

- `packet_slot` (fila*21 + col): posición en los planos R/G/B de la matriz persistente.
- `cfg_slot` (col*6 + fila): en el K668 es el índice del frame en vivo (report 0x08).

En la fila inferior (Z…RShift) los dos índices no siguen la misma fórmula: el slot 85 está
vacío (es la tecla ISO que este layout no tiene). El proyecto del K622 confirmó en hardware
que vale el índice de la última columna.

Efectos según el `Cfg.ini`: 20 efectos de hardware + "self-define" (por tecla, id 21),
velocidad 1–4 y brillo 0–4.
