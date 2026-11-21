"""Motor en vivo con un teclado simulado: stream, prioridad de fuentes, reconexión y paradas de seguridad."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from k636 import effects as fx  # noqa: E402
from k636.driver import DeviceNotFound, ProtocolError, SignatureError  # noqa: E402
from k636.engine import LiveEngine, State  # noqa: E402


class FakeKB:
    def __init__(self, world):
        self.w = world

    def open(self):
        if not self.w["present"]:
            raise DeviceNotFound("no está")

    def identify(self):
        if self.w.get("bad_signature"):
            raise SignatureError("firma rara")

    def live_frame(self, frame):
        if self.w.get("fail_sends"):
            self.w["fail_sends"] -= 1
            raise ProtocolError("EPIPE simulado")
        if not self.w["present"]:
            raise ProtocolError("desconectado")
        self.w["frames"].append(dict(frame))

    def close(self):
        self.w["closed"] += 1


def make(world, **kw):
    statuses = []
    eng = LiveEngine(fps=60, device_factory=lambda: FakeKB(world), is_present=lambda: world["present"],
                     on_status=statuses.append, **kw)
    return eng, statuses


def wait_until(cond, timeout=4.0):
    t = time.time() + timeout
    while time.time() < t:
        if cond():
            return True
        time.sleep(0.02)
    return False


def world(**kw):
    return {"present": True, "frames": [], "closed": 0, **kw}


def test_stream_y_brillo():
    w = world()
    eng, _ = make(w)
    eng.effect = fx.Static((200, 100, 50))
    eng.brightness = 0.5
    eng.start()
    assert wait_until(lambda: len(w["frames"]) > 5)
    eng.stop()
    assert w["frames"][-1]["Esc"] == (100, 50, 25)
    assert eng.status.state == State.DETENIDO


def test_fuente_externa_tiene_prioridad_y_caduca():
    w = world()
    eng, _ = make(w, external_timeout=0.3)
    eng.effect = fx.Static((0, 0, 255))
    eng.start()
    eng.push_external("chroma", {"Esc": (255, 0, 0)})
    assert wait_until(lambda: w["frames"] and w["frames"][-1].get("Esc") == (255, 0, 0))
    assert w["frames"][-1].get("W") is None
    assert wait_until(lambda: w["frames"][-1].get("Esc") == (0, 0, 255), 2)   # caducó -> efecto
    eng.stop()


def test_reconexion_tras_desconectar():
    w = world()
    eng, statuses = make(w)
    eng.effect = fx.Static((1, 2, 3))
    eng.start()
    assert wait_until(lambda: len(w["frames"]) > 3)
    w["present"] = False
    assert wait_until(lambda: eng.status.state == State.BUSCANDO)
    n = len(w["frames"])
    w["present"] = True
    assert wait_until(lambda: len(w["frames"]) > n + 3, 5)
    eng.stop()
    assert State.FALLO not in [s.state for s in statuses]


def test_firma_incorrecta_detiene_sin_reintentar():
    w = world(bad_signature=True)
    eng, _ = make(w)
    eng.start()
    assert wait_until(lambda: eng.status.state == State.FALLO)
    time.sleep(0.3)
    assert not w["frames"]
    eng.stop()


def test_errores_repetidos_con_teclado_presente_detienen():
    w = world(fail_sends=99)
    eng, _ = make(w, max_failures=3)
    eng.start()
    assert wait_until(lambda: eng.status.state == State.FALLO, 20)
    assert w["fail_sends"] == 99 - 3
    eng.stop()


def test_un_error_aislado_se_recupera():
    w = world(fail_sends=1)
    eng, _ = make(w, max_failures=3)
    eng.effect = fx.Static((9, 9, 9))
    eng.start()
    assert wait_until(lambda: len(w["frames"]) > 3, 5)
    assert eng.status.state == State.CONECTADO
    eng.stop()


def test_apagar_al_salir():
    w = world()
    eng, _ = make(w)
    eng.effect = fx.Static((255, 255, 255))
    eng.start()
    assert wait_until(lambda: len(w["frames"]) > 2)
    eng.stop(blank=True)
    assert w["frames"][-1] == {}


def test_efectos_generan_colores_validos():
    for cls in fx.EFFECTS.values():
        e = cls()
        for t in (0, 0.5, 1.7, 10):
            for k, c in e.render(t).items():
                assert k in fx.KEY_NAMES and len(c) == 3 and all(0 <= v <= 255 for v in c), (cls, k, c)


def test_distribute_zonas():
    cols = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)]
    f = fx.distribute(cols, "columnas", smooth=False)
    assert f["Esc"] == cols[0] and f["Num+"] == cols[4]
    assert fx.distribute(cols, "principal")["Space"] == cols[0]
    g = fx.distribute(cols, "filas", smooth=False)
    assert g["Esc"] == cols[0] and g["LCtrl"] == cols[4]
    assert len(fx.distribute(cols)) == 94


def test_prioridad_y_fuente_sin_caducidad():
    w = world()
    eng, _ = make(w, external_timeout=0.2)
    eng.effect = fx.Static((0, 0, 255))
    eng.start()
    eng.push_external("broadcast", {"Esc": (0, 255, 0)}, priority=1, ttl=None)
    eng.push_external("openrgb", {"Esc": (255, 0, 0)}, priority=2, ttl=None)
    assert wait_until(lambda: w["frames"] and w["frames"][-1].get("Esc") == (255, 0, 0))
    eng.push_external("broadcast", {"Esc": (0, 255, 0)}, priority=1, ttl=None)   # más reciente, menor prioridad
    time.sleep(0.4)                                                              # sin caducidad
    assert w["frames"][-1].get("Esc") == (255, 0, 0)
    eng.clear_external("openrgb")
    assert wait_until(lambda: w["frames"][-1].get("Esc") == (0, 255, 0))
    eng.clear_external("broadcast")
    assert wait_until(lambda: w["frames"][-1].get("Esc") == (0, 0, 255))
    eng.stop()


def test_ahorro_reduce_envios_si_no_hay_cambios():
    w = world()
    eng, _ = make(w, idle_fps=5, hot_hold=0.3)
    eng.effect = fx.Static((10, 20, 30))
    eng.start()
    time.sleep(1.5)
    n = len(w["frames"])
    eng.stop()
    # sin ahorro serían ~90 (60 fps); con ahorro: ~18 en caliente + ~6 en reposo
    assert 10 < n < 40, n
    assert eng.status.state == State.DETENIDO


def test_ahorro_reacciona_al_instante_a_un_cambio():
    w = world()
    eng, statuses = make(w, idle_fps=2, hot_hold=0.3)
    eng.effect = fx.Static((0, 0, 255))
    eng.start()
    time.sleep(1.2)                                   # ya en reposo
    t0 = time.time()
    eng.push_external("openrgb", {"Esc": (255, 0, 0)}, priority=2, ttl=None)
    assert wait_until(lambda: w["frames"][-1].get("Esc") == (255, 0, 0), 0.2), "tardó más de 200 ms"
    n = len(w["frames"])
    time.sleep(0.25)                                  # sigue en caliente tras el cambio
    assert len(w["frames"]) - n >= 8
    assert time.time() - t0 < 1.0
    assert any(s.message == "En reposo" for s in statuses)
    eng.stop()


def test_sin_ahorro_envia_siempre():
    w = world()
    eng, _ = make(w)                                  # idle_fps=0 por defecto
    eng.effect = fx.Static((1, 1, 1))
    eng.start()
    time.sleep(1.0)
    eng.stop()
    assert len(w["frames"]) > 45


def test_negro_transparente_deja_ver_la_capa_de_abajo():
    w = world()
    eng, _ = make(w)
    eng.effect = fx.Static((9, 9, 9))
    eng.start()
    ambi = {k: (0, 0, 200) for k in fx.KEY_NAMES}
    eng.push_external("prismatik", ambi, priority=1, ttl=None)
    chroma = {k: (0, 0, 0) for k in fx.KEY_NAMES}
    chroma["W"] = (255, 0, 0)
    eng.push_external("openrgb", chroma, priority=2, ttl=None, transparent_black=True)
    assert wait_until(lambda: w["frames"] and w["frames"][-1].get("W") == (255, 0, 0))
    f = w["frames"][-1]
    assert f["Esc"] == (0, 0, 200) and f["Space"] == (0, 0, 200)   # el resto deja ver a Prismatik
    eng.clear_external("prismatik")                                  # sin capa opaca: base = efecto
    assert wait_until(lambda: w["frames"][-1].get("Esc") == (9, 9, 9))
    assert w["frames"][-1]["W"] == (255, 0, 0)
    eng.stop()


def test_fuente_opaca_tapa_lo_de_abajo():
    w = world()
    eng, _ = make(w)
    eng.effect = fx.Static((9, 9, 9))
    eng.start()
    eng.push_external("prismatik", {k: (0, 0, 200) for k in fx.KEY_NAMES}, priority=1, ttl=None)
    eng.push_external("openrgb", {"W": (255, 0, 0)}, priority=2, ttl=None)             # opaca
    assert wait_until(lambda: w["frames"] and w["frames"][-1].get("W") == (255, 0, 0))
    assert w["frames"][-1].get("Esc") is None
    eng.stop()
