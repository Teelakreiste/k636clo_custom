# Registro de pruebas en hardware

Teclado: Redragon K636CLO, cable USB, Windows 11. Software oficial: Redragon K636WGC-RGB
(`KeyboardDrv.exe`), cerrado durante todas las pruebas. Cada prueba la aprobó el usuario antes
de ejecutarse.

## 2026-11-19 — Identificación (solo lectura)

| Prueba | Envío | Resultado |
|---|---|---|
| Enumerar HID | — | `258A:0049`, interfaz 1 con features 0x05 (5 B), 0x06 (1031 B), 0x08 (381 B) |
| Report descriptors | — | Leídos; sin enviar reportes |

## 2026-11-20 — Driver v0.1.0

| # | Prueba | Paquetes | Resultado observado |
|---|---|---|---|
| 1 | `info` | `05 05 81`, `05 83 b6` | Firma `05 01 02 00 00 00 01 5d` ✅. Config de 262 B con marcadores ✅. Efecto: Reaction, velocidad 3, brillo 3. |
| 2 | Un frame en vivo, Esc FF0000 | 1 × `08 0a 7a 01` | Sin cambio visible (el teclado estaba en Reaction, apagado). |
| 2b | Stream en vivo, Esc FF0000, 5 s | 119 × `08 0a 7a 01` cada 36 ms | **Esc rojo** ✅ → orden R,G,B. Al parar, **el rojo se queda**. |
| 2c | Desconectar y reconectar | — | Vuelve a Reaction ✅ → **el frame en vivo no se guarda en la flash**. |
| 3 | Persistente: Esc FF0000 | `05 83 b6`, `09 bc`, `09 c0`, `03 b6` (cambios `0x14: 0→1`, `0x15: 0x0c→0x15`) | Esc rojo, resto apagado ✅. Config leída de nuevo: Self-define ✅. Copia previa: `backups/config_20261120_130119.bin`. |
| 3b | Desconectar y reconectar | — | **Esc sigue rojo** ✅ (persistente). Firma y config se leen bien. |
| 4 | Restaurar Reaction | `05 83 b6`, `03 b6` (cambios `0x14: 1→0`, `0x15: 0x15→0x0c`) | Reaction ✅. Config **idéntica byte a byte** a la copia previa ✅. |

## 2026-11-20 — Aplicación de escritorio v0.2.0

| # | Prueba | Resultado observado |
|---|---|---|
| 5 | `k636-gui` con el efecto Ola arcoíris (30 fps en vivo) | La ola se ve en el teclado igual que en la ventana ✅ |
| 6 | Cambiar efectos, brillo, velocidad, pintar selección | Todo se aplica al instante ✅ |
| 7 | Desconectar y reconectar con la aplicación abierta | Vuelve sola ✅. El envío falló cuando Windows aún listaba el teclado y se contó como "error 1/3" → **corregido** (espera 0,5 s y vuelve a comprobar antes de contar). |
| 7b | Tres desconexiones seguidas, con la corrección | Las tres se detectan como "Teclado desconectado", sin errores. Retoma en 4–13 s ✅ |

## 2026-11-20 — Razer Chroma de punta a punta (Artemis)

Software: Razer Synapse 4 (Chroma SDK 3.40), Artemis RGB con el proveedor OpenRGB y el plugin
*Chroma Reader* 2.0, Wallpaper Engine como app Chroma.

| # | Prueba | Resultado observado |
|---|---|---|
| 8 | Artemis se conecta a `k636-gui` | Conexión TCP a `127.0.0.1:6742`; Artemis registra *"OpenRGBDeviceProvider added Redragon K636"*; k636 pasa a `fuente: openrgb` ✅ |
| 9 | Cerrar Artemis | k636 vuelve solo al efecto local (`fuente: efecto`) ✅ |
| 10 | Lista de prioridad de Chroma | Artemis estaba **primero** → error *"Artemis is not the last item in the Razer Chroma SDK priority list"*. Se movió al final en Synapse → *Aplicaciones Chroma*; el error desaparece al reiniciar Artemis ✅ |
| 11 | Wallpaper Engine con Razer Chroma activado | Synapse muestra Wallpaper Engine como app en uso; **el K636 sigue los colores del fondo** ✅ |
| 12 | Mapeo por tecla: `tools/chroma_prueba.py 45` (API REST del Chroma SDK, `CHROMA_CUSTOM` 6×22) con Esc rojo, W/A/S/D verde, flechas amarillo, Espacio blanco y resto azul oscuro | Esc, WASD y Espacio correctos ✅. En amarillo salieron **Ctrl derecho, flecha izquierda y flecha abajo**; flecha arriba y derecha no. **Causa: error del script**, que tenía las flechas una columna a la izquierda (`0x050E` es RCTRL; las flechas son `0x0410/0x050F/0x0510/0x0511`). Lo observado coincide con las teclas que el script pidió → la cadena mapea bien |
| 12b | Misma prueba con el script corregido (45 s) | Esc rojo, WASD verde, **las 4 flechas** amarillo, Espacio blanco, Ctrl derecho y resto azul ✅ → **mapeo por tecla correcto** de punta a punta |
| 13 | Inicio con Windows: el comando de `HKCU\…\Run` lanzado desde `C:\Windows\System32` | Arranca, conecta y transmite; servidor en 6742 ✅ |
| 13b | Reinicio de la PC con inicio automático y Artemis | Artemis arranca primero (18:51:21), falla y reintenta cada 30 s; k636 arranca solo (18:52:42); Artemis se conecta en el siguiente reintento (18:52:58) y Chroma vuelve ✅. El orden de arranque no importa |

## 2026-11-20 — Modo ahorro (reposo a 5 fps)

| # | Prueba | Resultado observado |
|---|---|---|
| 14 | Color fijo con el ahorro activado | Pasa a "En reposo" ~1 s después; el teclado se mantiene **estable**, sin parpadeos ni apagones ✅ |
| 15 | Cambiar el color estando en reposo | Cambio **instantáneo** ✅ |
| 16 | Ola arcoíris con el ahorro activado | Vuelve a frecuencia completa; animación **fluida** ✅ |
| 17 | Pintar selección | Fallaba: el botón pasaba el bool de `clicked` como color (`TypeError`) → **corregido** (`ab95a9b`). Tras corregir: las teclas pintadas cambian **al instante** y el motor vuelve a reposo 1 s después ✅ |

Conclusión: el ahorro se activa por defecto.

## 2026-11-20 — Ambilight de Artemis + Chroma en el mismo perfil

| # | Prueba | Resultado observado |
|---|---|---|
| 18 | Capa Ambilight debajo de Chroma Reader, **sin** Transparent Black | Teclado apagado: k636 recibe las 94 teclas en negro (consulta de solo lectura al servidor OpenRGB) → el negro de Chroma tapaba la pantalla |
| 19 | Con Transparent Black activado en la capa Chroma | 94/94 teclas con color y cambiando según la pantalla ✅ |
| 20 | Dead Cells (`deadcells_gl.exe`) | Se registra solo como primero en la prioridad de Chroma; en el menú manda el teclado en negro. Pendiente: comprobar durante una partida |

## 2026-11-20 — Prismatik

Prismatik (Adalight, 49 LEDs: 21 arriba, 14 abajo, 7 por lado; captura DDupl), API en 127.0.0.1:3636.

| # | Prueba | Resultado observado |
|---|---|---|
| 21 | Consulta de solo lectura a la API | `getleds` y `getcolors` disponibles (~4300 respuestas/s); sin clave |
| 22 | k636 sigue a Prismatik | "Prismatik conectado: 49 LEDs", `fuente: prismatik`; el teclado sigue al ambilight ✅ |
| 23 | Colores sin realce | Se ven apagados (promedios de zona) → realce de saturación ×1,6 e intensidad ×1,4 por defecto; "se ve bien", aunque algo suave |
| 24 | Pestaña cortada en ventanas pequeñas | Corregido: pestañas con desplazamiento, Prismatik primero |

Congelamientos de Chrome durante estas pruebas: solo en Chrome, sin carga de CPU/GPU medible;
Windows registra `LiveKernelEvent 141` (timeout del motor de vídeo). Apunta a la aceleración por
hardware de Chrome con el driver de NVIDIA, no a k636 (que no usa la GPU).

Pendiente de probar en hardware: cambio de brillo y velocidad (bytes ya idénticos a las
capturas 09 y 10), frecuencia mínima estable del modo en vivo y comportamiento tras suspender la PC.
