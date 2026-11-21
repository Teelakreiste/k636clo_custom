"""Fuente Prismatik con un servidor simulado que responde como la API real (Prismatik API v2.2)."""
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from k636.prismatik import (  # noqa: E402
    PrismatikSource, apply_weights, build_weights, parse_colors, parse_leds, read_conf,
)

# Disposición real del usuario (Lightpack Without Corner, 1920x1080): 14 abajo, 7 izq, 21 arriba, 7 der.
def real_layout():
    leds = []
    for i in range(6):                                    # abajo, de centro hacia la izquierda
        leds.append((800 - 160 * i, 918, 160, 162))
    leds.append((0, 960, 288, 120))
    for i in range(7):                                    # izquierda, de abajo hacia arriba
        leds.append((0, 840 - 120 * i, 288, 120))
    for i in range(21):                                   # arriba, de izquierda a derecha
        leds.append((int(i * 1920 / 21), 0, 92, 150))
    for i in range(7):                                    # derecha, de arriba hacia abajo
        leds.append((1632, 120 + 120 * i, 288, 120))
    for i in range(7):                                    # abajo, de derecha hacia el centro
        leds.append((1760 - 160 * i, 918, 160, 162))
    return leds


LEDS = real_layout()
GREETING = b'Lightpack API v1.4 - Prismatik API v2.2 (type "help" for more info)\r\n'


class FakePrismatik:
    def __init__(self, leds=LEDS, key=""):
        self.leds, self.key = leds, key
        self.colors = [(0, 0, 0)] * len(leds)
        self.commands = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.running = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.running:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    def _client(self, c):
        f = c.makefile("rwb")
        f.write(GREETING)
        f.flush()
        authed = not self.key
        try:
            for raw in f:
                line = raw.decode().strip()
                self.commands.append(line.split(":")[0])
                if line.startswith("apikey:"):
                    authed = line[7:] == self.key
                    reply = "ok" if authed else "fail"
                elif not authed:
                    reply = "authorization required"
                elif line == "getleds":
                    reply = "leds:" + "".join(f"{i}-{x},{y},{w},{h};" for i, (x, y, w, h) in enumerate(self.leds))
                elif line == "getcolors":
                    reply = "colors:" + "".join(f"{i}-{r},{g},{b};" for i, (r, g, b) in enumerate(self.colors))
                else:
                    reply = "unknown"
                f.write((reply + "\r\n").encode())
                f.flush()
        except OSError:
            pass
        finally:
            c.close()

    def close(self):
        self.running = False
        self.sock.close()


def wait_until(cond, timeout=3.0):
    t = time.time() + timeout
    while time.time() < t:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_parsers():
    assert parse_leds("leds:0-1,2,3,4;1-5,6,7,8;") == [(1, 2, 3, 4), (5, 6, 7, 8)]
    assert parse_colors("colors:1-4,5,6;0-1,2,3;") == [(1, 2, 3), (4, 5, 6)]


def test_reparto_por_zonas():
    w = build_weights(LEDS)
    assert len(w) == 94
    for ws in w.values():
        assert abs(sum(x for _, x in ws) - 1) < 1e-6
    colors = [(0, 0, 0)] * len(LEDS)
    for i in range(14, 35):
        colors[i] = (255, 0, 0)            # arriba rojo
    for i in list(range(0, 7)) + list(range(42, 49)):
        colors[i] = (0, 0, 255)            # abajo azul
    f = apply_weights(w, colors)
    assert f["F6"][0] > 200 and f["F6"][2] < 40            # fila de arriba ← arriba
    assert f["Space"][2] > 200 and f["Space"][0] < 40      # fila de abajo ← abajo
    r, _, b = f["G"]
    assert 60 < r < 200 and 60 < b < 200                   # en medio, mezcla


def test_laterales_en_los_costados():
    w = build_weights(LEDS)
    colors = [(0, 0, 0)] * len(LEDS)
    for i in range(7, 14):
        colors[i] = (0, 255, 0)            # izquierda verde
    f = apply_weights(w, colors)
    assert f["CapsLock"][1] > 80                            # tecla de la izquierda: algo de verde
    assert f["Num6"][1] == 0                                # tecla de la derecha: nada


def test_cliente_sigue_a_prismatik():
    srv = FakePrismatik()
    frames = []
    src = PrismatikSource(frames.append, port=srv.port, fps=60)
    src.start()
    try:
        srv.colors = [(10, 200, 30)] * len(LEDS)
        assert wait_until(lambda: frames and frames[-1]["Space"] == (10, 200, 30))
        assert len(src.leds) == 49
        assert set(srv.commands) <= {"getleds", "getcolors"}        # solo lectura: nunca lock/setcolor
    finally:
        src.stop()
        srv.close()


def test_clave_y_error_de_clave():
    srv = FakePrismatik(key="secreta")
    frames, st = [], []
    bad = PrismatikSource(frames.append, port=srv.port, key="mala", on_status=lambda t, ok: st.append((t, ok)))
    bad.start()
    assert wait_until(lambda: st and not st[-1][1] and "Clave" in st[-1][0])
    bad.stop()
    good = PrismatikSource(frames.append, port=srv.port, key="secreta", fps=60)
    good.start()
    try:
        assert wait_until(lambda: len(frames) > 2)
    finally:
        good.stop()
        srv.close()


def test_reconecta_cuando_prismatik_vuelve():
    srv = FakePrismatik()
    port = srv.port
    srv.close()
    frames, st = [], []
    src = PrismatikSource(frames.append, port=port, fps=60, on_status=lambda t, ok: st.append(ok))
    src.start()
    try:
        assert wait_until(lambda: st and st[-1] is False)          # esperando a Prismatik
        srv2 = FakePrismatik.__new__(FakePrismatik)
        srv2.leds, srv2.key, srv2.colors, srv2.commands = LEDS, "", [(1, 2, 3)] * len(LEDS), []
        srv2.sock = socket.socket()
        srv2.sock.bind(("127.0.0.1", port))
        srv2.sock.listen(4)
        srv2.port, srv2.running = port, True
        threading.Thread(target=srv2._accept, daemon=True).start()
        assert wait_until(lambda: frames and frames[-1]["Esc"] == (1, 2, 3), 15)
        srv2.close()
    finally:
        src.stop()


def test_read_conf(tmp_path):
    p = tmp_path / "main.conf"
    p.write_text("[General]\nX=1\n\n[API]\nPort=4000\nAuthKey=abc\nIsEnabled=true\n\n[Adalight]\nPort=1\n")
    c = read_conf(p)
    assert (c.port, c.key, c.enabled, c.found) == (4000, "abc", True, True)
    assert read_conf(tmp_path / "no.conf").found is False


def test_realce_de_color():
    from k636.prismatik import enhance
    f = {"A": (100, 80, 60), "B": (0, 0, 0), "C": (250, 10, 10)}
    assert enhance(f, 1.0, 1.0) is f
    e = enhance(f, 1.6, 1.4)
    r, g, b = e["A"]
    assert r > 100 and (r - b) > (100 - 60)                 # más brillo y más saturación
    assert e["B"] == (0, 0, 0)                              # el negro sigue negro
    assert max(e["C"]) == 255 and e["C"][0] > e["C"][1]     # sin desbordar y conservando el tono
