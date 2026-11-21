# Razer Chroma en el K636

Cómo llegan los efectos de juegos y aplicaciones compatibles con Razer Chroma al K636, qué
opciones se evaluaron y por qué se eligió cada una.

## Resumen

| Vía | Resolución | Requisitos | Estado en k636 |
|---|---|---|---|
| **Artemis RGB → servidor OpenRGB de k636** | **Por tecla** (matriz Chroma de 6×22) | Razer Chroma SDK (viene con Synapse) + Artemis RGB | ✅ Implementado (recomendado) |
| **Chroma Broadcast API** | 5 colores (CL1–CL5), repartidos por zonas | Synapse + Chroma Connect + **App ID propio de Razer** | ✅ Implementado, se activa con tu App ID |
| Leer la memoria compartida del Chroma SDK directamente | Por tecla | — | ⛔ Descartado (ver abajo) |

Las dos vías van por el **modo en vivo** del teclado (RAM). Nunca escriben en la flash, aunque
Chroma mande colores sin parar.

## Opción recomendada: Artemis + servidor OpenRGB

```text
Juego con Chroma ──► Razer Chroma SDK ──► Artemis (plugin Chroma)
                                              │  colores por tecla
                                              ▼
                               proveedor OpenRGB de Artemis
                                              │  protocolo SDK de OpenRGB (TCP 127.0.0.1:6742)
                                              ▼
                            k636 (OpenRGBServer) ──► LiveEngine ──► K636 (report 0x08, RAM)
```

k636 se hace pasar por un **servidor del SDK de OpenRGB** con un único dispositivo, el
"Redragon K636": un teclado con una zona matriz de 6×21 y 94 LEDs con los nombres estándar de
OpenRGB (`Key: Escape`, `Key: Left Control`…). Cualquier cliente del SDK de OpenRGB lo ve como un
teclado más. El protocolo se negocia hasta la versión 4 y está probado con el cliente oficial
`openrgb-python` (`tests/test_openrgb_server.py`).

### Configuración

1. **k636:** abre `k636-gui` → pestaña *Chroma / OpenRGB* → activa *Servidor SDK de OpenRGB*
   (puerto 6742). Activa también *Iniciar con Windows*. El orden de arranque no importa: si
   Artemis arranca antes, su proveedor OpenRGB **reintenta cada 30 s** y se conecta solo
   (comprobado tras reiniciar la PC).
2. **Si tienes OpenRGB instalado**, no puede tener su propio servidor en el mismo puerto. Ciérralo
   o cambia uno de los dos puertos.
3. **Artemis RGB** ([artemis-rgb.com](https://artemis-rgb.com)):
   - Activa el proveedor de dispositivos **OpenRGB**. Por defecto se conecta a
     `127.0.0.1:6742`. Si cambiaste el puerto en k636, cámbialo también ahí.
   - Instala y activa el plugin **Chroma** (*Artemis.Plugins.LayerBrushes.Chroma*). Pide el
     Razer Chroma SDK, que ya tienes instalado con Synapse (versión 3.40).
   - En el perfil, agrega una capa con el pincel **Chroma** sobre el K636.
4. **Prioridad en Synapse (imprescindible):** Artemis también se registra como app Chroma. Si
   queda por encima de los juegos, Razer le da el control a Artemis y el lector no recibe nada útil
   (Artemis avisa en su registro: *"Artemis is not the last item in the Razer Chroma SDK
   priority list"*). En **Synapse → Chroma → Aplicaciones Chroma → Lista de prioridad de
   aplicaciones**, arrastra `Artemis.UI.Windows.exe` **al final**, deja su interruptor activado y
   reinicia Artemis. La lista se guarda en
   `HKLM\SOFTWARE\WOW6432Node\Razer Chroma SDK\Apps\PriorityList`.
5. **Probar sin juegos:** Wallpaper Engine → *Ajustes → General* → activa **Razer Chroma** en los
   plugins de LED. El K636 debe seguir los colores del fondo, y Synapse (Chroma → Panel) muestra
   *Wallpaper Engine* como app en uso.
6. En k636, la barra de estado muestra `fuente: OpenRGB/Artemis` mientras Artemis manda colores,
   y la lista *Clientes* muestra a Artemis conectado.
7. Si Artemis se desconecta, k636 vuelve solo al efecto local.

**Probado en hardware el 2026-11-20:** Wallpaper Engine → Chroma → Artemis → k636 → K636 ✅
(ver `docs/PRUEBAS_HARDWARE.md`, pruebas 8–11).

Prioridad de fuentes en el motor: **OpenRGB > Chroma Broadcast > efecto local**.

## El teclado sigue a tu ambilight (Prismatik) — recomendado

Si usas **Prismatik** para la tira de LEDs de la pantalla, k636 puede leer los colores que
Prismatik ya calcula, **sin otra captura de pantalla** y sin Artemis:

1. Prismatik → *Experimental* → activa el **servidor API** (127.0.0.1:3636; la clave, si la pones,
   k636 la lee sola de `~/Prismatik/main.conf`).
2. k636 → pestaña *Chroma / Ambi* → **Seguir los colores de Prismatik**. Estado: *Conectado: N LEDs*.
3. Ajusta **Saturación** e **Intensidad** (por defecto ×1,6 y ×1,4): los colores de Prismatik son
   promedios de zona y en las teclas se ven apagados sin realce.

Reparto: fila de arriba del teclado ← LEDs de arriba de la pantalla; fila de abajo ← LEDs de abajo;
en medio, mezcla gradual; teclas de los costados ← también los LEDs laterales. Solo se usan comandos
de lectura (`getleds`, `getcolors`): nunca `lock` ni `setcolor`, así que la tira no se ve afectada.

Con Artemis abierto para Chroma, activa *Negro de Artemis/OpenRGB = transparente* (por defecto):
sin juego se ve Prismatik; con juego, las teclas que pinta Chroma quedan encima. En ese caso
**quita la capa Ambilight de Artemis**, que ya no hace falta y suma una segunda captura.

## Extra: el teclado sigue lo que se ve en pantalla (Ambilight de Artemis)

Artemis tiene un pincel oficial **Ambilight** (*Workshop → Plugins → Ambilight*) que captura la
pantalla. Combinado con Chroma en el **mismo perfil** (*Chroma Reader*):

1. Capa **Chroma Reader** arriba, con **Transparent Black** activado.
2. Capa **Ambilight** debajo, cubriendo todo el K636, con la pantalla correcta elegida.

Así, cuando un juego manda Chroma se ve Chroma, y el resto del tiempo se ve la pantalla.
**Sin Transparent Black, el negro de Chroma (sin juego activo) tapa la capa Ambilight y el
teclado queda apagado.** La captura la hace Artemis: si se cierra, k636 vuelve a su efecto local.
Puede no capturar juegos en pantalla completa exclusiva (usar "sin bordes").

## Opción alternativa: Chroma Broadcast API

`RzChromaBroadcastAPI64.dll` (en `C:\Windows\System32`, instalada por Synapse) entrega los colores
de Chroma Link: **5 colores**, no la matriz por tecla.

```c
RZRESULT Init(GUID appId);
RZRESULT RegisterEventNotification(RZRESULT (*cb)(BYTE type, void* data));
RZRESULT UnRegisterEventNotification();
RZRESULT UnInit();
// type 1 = BROADCAST_EFFECT: data -> struct { RZCOLOR CL1..CL5; BOOL IsAppSpecific; }  (pack 1)
// type 2 = BROADCAST_STATUS: data = 1 (LIVE) o 2 (NOT_LIVE), pasado como valor
// RZCOLOR: byte 0 = R, 1 = G, 2 = B
```

- **Necesita un App ID emitido por Razer** (programa de socios de Chroma Connect). La DLL lo
  verifica contra el registro de Synapse. Los GUID que aparecen en las cabeceras públicas
  pertenecen a otras empresas (ASUS, NZXT, MSI…): **no se usan** en este proyecto.
- Synapse tiene que tener Chroma Connect y la emisión (Broadcast) activados para la aplicación.
- k636 reparte los 5 colores con `effects.distribute`. Hay tres repartos: *columnas* (bandas de
  izquierda a derecha, con degradado opcional), *filas* o *principal* (todo con CL1).
- La DLL instalada también exporta `RegisterKeyboardEventNotification`, que no aparece en
  ninguna documentación pública. No se usa.

Configuración: pestaña *Chroma / OpenRGB* → *Razer Chroma Broadcast* → pega tu App ID → Activado.
Los errores de `Init` se muestran con su significado según `RzErrors.h`
(p. ej. `12 = App ID desconocido`).

## Opción descartada: leer la memoria compartida del Chroma SDK

El servicio del Razer Chroma SDK publica la matriz de cada tipo de dispositivo en memoria
compartida (`Global\{74164FAD-…}` para el teclado), que es lo que usa el emulador de Razer.
La librería [RazerSdkReader](https://github.com/diogotr7/RazerSdkReader), usada por Artemis, la lee.
Para ello crea los mutex con los que Synapse anuncia que está en línea, haciéndose pasar por él, y
**descifra** los colores con una clave extraída del binario de Razer.

k636 **no lo implementa**: supondría reproducir una protección de un software propietario dentro
de este proyecto. Usar Artemis, que ya lo hace y se mantiene, deja ese componente fuera de k636 y
da el mismo resultado por tecla.

## Notas

- **Latencia:** Chroma → Artemis → TCP local → k636 → USB. El motor envía al ritmo configurado
  (30 fps por defecto). El software oficial usa ~28 fps en su modo música.
- **Efecto guardado:** el frame en vivo se dibuja encima del efecto guardado en la flash, sin
  cambiarlo. Si el efecto guardado reacciona a las teclas (como *Reaction*), podría mezclarse con
  Chroma. En ese caso, `k636 --persistente effect 0` (OFF) deja un fondo neutro. **Esto escribe
  la flash una vez.**
- **Fuentes:**
  [Chroma Broadcast API no oficial (cabeceras)](https://github.com/OpenChromaConnect/ChromaBroadcastAPI),
  [Artemis.Plugins (plugin Chroma)](https://github.com/diogotr7/Artemis.Plugins),
  [RazerSdkReader](https://github.com/diogotr7/RazerSdkReader),
  [OpenRGB SDK](https://openrgb.org/sdk.html),
  [Artemis y el puerto 6742 (issue #809)](https://github.com/Artemis-RGB/Artemis/issues/809),
  [arranque de Artemis antes del servidor (issue #834)](https://github.com/Artemis-RGB/Artemis/issues/834).
