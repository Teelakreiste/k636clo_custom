# Protocolo — Redragon K636 (258A:0049, Sinowealth BYK916)

Deducido de 13 capturas USBPcap del software oficial `KeyboardDrv.exe` (carpeta `capturas/`,
analizadas con `tools/analizar_captura.py`). Todo lo marcado **[captura]** aparece byte a byte
en las capturas. Lo marcado **[hipótesis]** todavía no se probó en el teclado.

## 1. Transporte

- Todo va por **peticiones de control HID** a la interfaz 1: `SET_REPORT` (bmRequestType `0x21`,
  bRequest `0x09`) y `GET_REPORT` (`0xA1`, `0x01`), siempre de tipo **FEATURE** (wValue `0x03xx`).
  No hay transferencias interrupt OUT. **[captura]**
- **No hay checksum.** Las cabeceras son fijas y el resto son datos o ceros. **[captura]**
- En Windows cada report vive en una colección HID distinta (`MI_01&Col05`, `Col06`, `Col08`).
  Hay que abrir el path de la colección correcta para cada report.

| Report | Tamaño (con ID) | Uso |
|---|---|---|
| `0x05` | 6 (el software lee 8) | Comandos cortos: elegir qué bloque leer |
| `0x06` | 1032 | Leer/escribir bloques persistentes |
| `0x08` | 382 | Frame RGB en vivo (modo música) |

## 2. Identificación (arranque del software) [captura]

```
SET 05: 05 05 81 00 00 00
GET 05 (wLength 8) -> 05 01 02 00 00 00 01 5d
```

La respuesta coincide con `PSD=2,0,0,0,1,5d` del `Cfg.ini`. El driver **se niega a escribir**
si la respuesta no es exactamente esta. Verificado en el teclado: la respuesta es idéntica. **[hardware]**

## 3. Bloque de configuración `b6`

Lectura [captura]:
```
SET 05: 05 83 b6 00 00 00
GET 06 (wLength 1032) -> 262 bytes: 06 83 b6 00 ...
```

Escritura [captura]: se devuelven **los mismos 262 bytes leídos** con el byte 1 en `0x03`,
completados con ceros hasta 1032:
```
SET 06: 06 03 b6 00 00 ... (bytes leídos 3..261) ... 00 * 770
```

Cada cambio del software oficial modificó **solo** estos bytes (offsets del report completo,
con el ID en el offset 0):

| Offset | Significado | Valores vistos |
|---|---|---|
| `0x0e-0x0f`, `0x4e-0x4f`, `0x89-0x8a` | Marcadores `5a a5` (no tocar; sirven para validar) | fijo |
| `0x14` | Indicador de modo por tecla | `01` en Self-define, `00` en el resto |
| `0x15` | Efecto activo | `00` OFF, `02` Respire, `03` Rainbow, `0c` Reaction, `15` Self-define |
| `0x24 + 2N` | Color del efecto N (1..20): `00..06` = entrada de la paleta, `07` = aleatorio | `07` |
| `0x25 + 2N` | Efecto N: `velocidad << 4 \| brillo` (velocidad 1..4, brillo 0..4) | `0x14→0x11` (brillo 4→1), `0x41→0x11` (velocidad 4→1) |

Self-define (21) no tiene par propio: `0x24+42 = 0x4e` es un marcador `5a a5`.

### Efectos (Cfg.ini `LedOpt` + `Text/en/text.xml`)

| id | Nombre | id | Nombre |
|---|---|---|---|
| 1 | Fixed_on | 11 | Neon_stream |
| 2 | Respire | 12 | Reaction |
| 3 | Rainbow | 13 | Sine_wave |
| 4 | Flash_away | 14 | Retinue scanning |
| 5 | Raindrops | 15 | Rotating windmill |
| 6 | Rainbow_wheel | 16 | Colorful waterfall |
| 7 | Ripples_shining | 17 | Blossoming |
| 8 | Stars_twinkle | 18 | Rotating storm |
| 9 | Shadow_disappear | 19 | Collision |
| 10 | Retro_snake | 20 | Perfect |
| 21 | Self-define (por tecla) | 0 | OFF |

## 4. Paleta `b8` [captura, sin interpretar del todo]

```
SET 06: 06 08 b8 00 40 00 ... (paleta desde el offset 0x1d) ...
```

22 bloques de 21 bytes (7 colores × 3 bytes) desde el offset `0x1d`. En todas las capturas
cada bloque es `ff0000 0000ff 00ff00 ffff00 ff00ff 00ffff ffffff`. **El orden de canales no
está confirmado** (puede ser R,B,G), porque la paleta nunca cambió entre capturas. El driver
**no escribe la paleta** hasta tener una captura cambiando un color de efecto.

## 5. Colores por tecla (Self-define) `bc` + `c0` [captura]

Secuencia del software oficial al aplicar:
```
SET 05: 05 83 b6 00 00 00          (lee la config)
GET 06: 06 83 b6 ...               (262 bytes)
SET 06: 06 09 bc 00 40 00 00 00 <R[126]> <G[126]> <B[126]> <cola constante>
SET 06: 06 09 c0 00 40 00 00 00 ... (constante, siempre idéntico)
SET 06: 06 03 b6 ...               (config devuelta sin cambios, o con 0x14=01, 0x15=15)
```

- Plano **R** en los offsets `8..133`, **G** en `134..259`, **B** en `260..385`.
- Índice dentro del plano = `packet_slot` (fila*21 + col, última columna de `[KEY]` en el `Cfg.ini`).
- Verificado: Esc rojo → offset 8; verde → 134; azul → 260. Z rojo → offset 94 (slot 86).
- Los bytes `386..1031` son **idénticos en las 7 capturas** (probablemente grupos de teclas del
  modo juego). Se copian tal cual desde `k636/data/frame_bc_negro.bin`.
- El frame `c0` es idéntico en todas las capturas (`k636/data/frame_c0.bin`).

En `06_numpad_punto_rojo` se encendió el slot 35 porque se eligió NumLock en pantalla
(confirmado por el usuario): el mapa del Cfg.ini es correcto.

El driver reproduce **byte a byte** las secuencias de las capturas 02–10 y 12
(`tests/test_vs_capturas.py`). La única diferencia es que no reenvía la paleta `08 b8`
(el software oficial la reescribe sin cambios en cada cambio de efecto).

Prueba en hardware (2026-11-20): desde Reaction, `set_all_colors({"Esc": (255,0,0)})` envió
`bc` + `c0` + config con solo `0x14: 0→1` y `0x15: 0x0c→0x15`. Resultado: Esc rojo y el resto
apagado; **sigue igual tras desconectar y reconectar**; firma y config se leen bien después.
Copia de la config previa en `backups/config_20261120_130119.bin`. **[hardware]**

Estos bloques son **persistentes** (se guardan en la flash). No sirven para Chroma.

## 6. Frame en vivo (modo música) `08 0a 7a 01` [captura]

```
SET 08: 08 0a 7a 01 <126 × (c0, c1, c2)>      (382 bytes)
```

- El software lo envía cada **~36 ms (~28 fps)** durante el modo música, sin leer ni escribir
  ningún bloque `06` entre frames.
- Índice = `cfg_slot` (col*6 + fila, columna 8 de `[KEY]`). Visto: las barras del ecualizador
  suben desde la fila inferior, columna por columna, y todos los slots encendidos son
  `cfg_slot` de teclas reales.
- Se envió mientras el efecto guardado era Rainbow (`0x15=03`): el frame se dibuja encima del
  efecto sin cambiar la configuración.
Verificado en el teclado (2026-11-20, efecto guardado: Reaction):

- Orden de bytes por LED: **R,G,B** (`ff 00 00` en `4 + cfg_slot*3` → Esc rojo). **[hardware]**
- **Un frame suelto no se vio**; un stream a ~28 fps (cada 36 ms) **sí**. Hay que mandar frames
  de forma continua, igual que el software oficial. **[hardware]**
- Al cortar el stream, **el último frame se queda** en pantalla. **[hardware]**
- Al **desconectar y reconectar** el teclado vuelve a su efecto guardado: el frame en vivo
  **no se guarda en la flash**. **[hardware]**

Este es el modo para **Chroma**.

## 7. Qué NO se envía nunca

- Cualquier cabecera que no esté arriba: keymap (`04 xx`), macros (`05 xx` sobre report 6),
  actualización de firmware y bootloader.
- Ningún barrido ni fuzzing de offsets. En el K622 un barrido del bloque `d0` dejó el teclado
  sin enumerar.
- Report `0x06` con bytes de config distintos de los offsets de la tabla del §3.
