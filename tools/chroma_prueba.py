"""Prueba de mapeo de Chroma: pinta un patrón conocido en la matriz de teclado de Razer Chroma.

Usa la API REST pública del Razer Chroma SDK (http://localhost:54235/razer/chromasdk).
Se registra como la app Chroma "k636 prueba de mapeo" durante unos segundos y luego se da de baja.
Si Artemis + k636 están activos, el K636 debería mostrar:

    Esc rojo · W A S D verde · flechas amarillo · Espacio blanco · resto azul oscuro

Uso:
    python tools/chroma_prueba.py [segundos]      (por defecto 20)
"""
import json
import sys
import threading
import time
import urllib.request

BASE = "http://localhost:54235/razer/chromasdk"
ROWS, COLS = 6, 22

# Posiciones de la matriz de teclado de Chroma (RZKEY = 0xFILACOLUMNA)
KEYS = {
    "Esc": 0x0001,
    "W": 0x0203, "A": 0x0302, "S": 0x0303, "D": 0x0304,
    # RZKEY_UP/LEFT/DOWN/RIGHT del SDK de Razer (0x050E es RCTRL)
    "Up": 0x0410, "Left": 0x050F, "Down": 0x0510, "Right": 0x0511,
    "Space": 0x0507,
}
PATTERN = {
    "Esc": (255, 0, 0),
    "W": (0, 255, 0), "A": (0, 255, 0), "S": (0, 255, 0), "D": (0, 255, 0),
    "Up": (255, 200, 0), "Left": (255, 200, 0), "Down": (255, 200, 0), "Right": (255, 200, 0),
    "Space": (255, 255, 255),
}
BACKGROUND = (0, 0, 60)


def bgr(rgb):
    r, g, b = rgb
    return (b << 16) | (g << 8) | r          # Chroma usa 0x00BBGGRR


def request(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"{}")


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 20
    info = request("POST", BASE, {
        "title": "k636 prueba de mapeo",
        "description": "Patron de prueba para verificar el mapeo de teclas del K636",
        "author": {"name": "k636", "contact": "local"},
        "device_supported": ["keyboard"],
        "category": "application",
    })
    uri = info.get("uri")
    if not uri:
        raise SystemExit(f"Chroma SDK no devolvió sesión: {info}")
    print("sesión:", uri)
    time.sleep(1.5)                           # el SDK necesita un momento tras registrarse

    grid = [[bgr(BACKGROUND)] * COLS for _ in range(ROWS)]
    for name, rgb in PATTERN.items():
        code = KEYS[name]
        grid[code >> 8][code & 0xFF] = bgr(rgb)

    stop = threading.Event()

    def heartbeat():
        while not stop.wait(1.0):
            try:
                request("PUT", uri + "/heartbeat")
            except OSError:
                pass

    threading.Thread(target=heartbeat, daemon=True).start()
    try:
        t_end = time.time() + seconds
        while time.time() < t_end:            # reenviar por si otra app toma el control un momento
            res = request("PUT", uri + "/keyboard", {"effect": "CHROMA_CUSTOM", "param": grid})
            if res.get("result", 0) != 0:
                print("respuesta:", res)
            time.sleep(1.0)
        print("listo")
    finally:
        stop.set()
        try:
            request("DELETE", uri)
            print("sesión cerrada")
        except OSError as e:
            print("no se pudo cerrar la sesión:", e)


if __name__ == "__main__":
    main()
