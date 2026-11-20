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

Pendiente de probar en hardware: cambio de brillo y velocidad (bytes ya idénticos a las
capturas 09 y 10), frecuencia mínima estable del modo en vivo y comportamiento tras suspender la PC.
