# Guía de captura USB (Wireshark + USBPcap)

Objetivo: ver exactamente qué bytes manda el software oficial al K636, para replicar
**solo** paquetes ya vistos.

## 1. Instalación

1. Descarga Wireshark para Windows (x64) desde https://www.wireshark.org/download.html
2. En el instalador, **marca "Install USBPcap"**. Acepta el driver.
3. **Reinicia Windows** (USBPcap lo necesita).
4. `tshark` queda en `C:\Program Files\Wireshark\tshark.exe`. Con eso analizo las capturas.

## 2. Elegir la interfaz correcta

1. Abre Wireshark **como administrador**.
2. Verás `USBPcap1`, `USBPcap2`… (uno por controlador USB). Haz clic en el engranaje
   de cada uno y busca en el árbol el dispositivo **"BY Tech Gaming Keyboard"** o
   `258A:0049`. Usa ese USBPcap.
3. En las opciones de ese USBPcap deja **"Capture from all devices connected"** activado
   (es más fácil que filtrar por dispositivo).

Filtro de visualización útil (solo para mirar; la captura guárdala completa):

```
usb.bmRequestType == 0x21 || usb.bmRequestType == 0xa1
```

(0x21 = SET_REPORT/SET_FEATURE, 0xA1 = GET_REPORT/GET_FEATURE, que es lo que usa el software).

## 3. Reglas para cada captura

- **Una acción por archivo.** Empieza a capturar, haz la acción, espera 3 s y detén.
- Cierra Razer Synapse, Armoury Crate (Aura) y OpenRGB mientras capturas, para no mezclar tráfico.
- Guarda como `.pcapng` en `e:\ENV\dev\projects\python\k636clo_custom\capturas\` con el nombre de la tabla.
- Si algo sale distinto a lo descrito (otro color, otra tecla, el software se cuelga), anótalo.

## 4. Lista de capturas

| # | Archivo | Qué hacer |
|---|---|---|
| 0 | `00_arranque.pcapng` | Software oficial **cerrado** → empieza a capturar → abre `KeyboardDrv.exe` → espera 5 s → detén. (Muestra cómo lee el estado). |
| 1 | `01_base_negro.pcapng` | Modo **self-define / personalizado**: todas las teclas en **negro (000000)** → Aplicar. |
| 2 | `02_esc_rojo.pcapng` | Desde negro: solo **Esc** en **FF0000** → Aplicar. |
| 3 | `03_esc_verde.pcapng` | Esc en **00FF00** → Aplicar. |
| 4 | `04_esc_azul.pcapng` | Esc en **0000FF** → Aplicar. |
| 5 | `05_z_rojo.pcapng` | Esc a negro, **Z** en FF0000 → Aplicar (confirma la fila inferior). |
| 6 | `06_numpad_punto_rojo.pcapng` | Z a negro, **Num .** en FF0000 → Aplicar (confirma el último slot). |
| 7 | `07_efecto.pcapng` | Cambia a un efecto de hardware (p. ej. *Respire*/respiración) con un color fijo → Aplicar. |
| 8 | `08_efecto2.pcapng` | Cambia a **otro** efecto (p. ej. *Rainbow wheel*) → Aplicar. |
| 9 | `09_brillo.pcapng` | Mismo efecto, mueve **solo el brillo** del máximo a 1 → Aplicar. Anota los valores. |
| 10 | `10_velocidad.pcapng` | Mismo efecto, mueve **solo la velocidad** del máximo a 1 → Aplicar. Anota los valores. |
| 11 | `11_musica.pcapng` | Activa el modo **música / audio** del software con música sonando ~5 s, luego desactívalo. **La más importante para Chroma**: debería mostrar el frame en vivo (report 0x08). |
| 12 | `12_reaccion.pcapng` | Si existe la opción de **efecto de reacción** (`ReactionEffect=1` en el Cfg.ini), actívala y pulsa algunas teclas. |

No hagas en ninguna captura: actualizar firmware, "reset de fábrica" desde el software,
grabar macros ni cambiar perfiles o asignaciones de teclas. No hace falta y no los voy a replicar.
