"""Comprueba que el driver genera exactamente los paquetes del software oficial.

Usa un dispositivo HID falso que responde con las lecturas capturadas
(tests/fixtures/*.json, extraídos con tools/extraer_fixtures.py).
    python -m pytest tests -q      (o)      python tests/test_vs_capturas.py
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from k636 import driver  # noqa: E402
from k636.driver import K636, ProtocolError  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load(name):
    items = json.loads((FIXTURES / f"{name}.json").read_text())
    return [SimpleNamespace(t=i["t"], direction=i["dir"], report_id=i["report_id"],
                            data=bytes.fromhex(i["data"])) for i in items]


class FakeDev:
    def __init__(self, log, replies):
        self.log, self.replies = log, replies

    def send_feature_report(self, data):
        self.log.append(bytes(data))
        return len(data)

    def get_feature_report(self, rid, length):
        return list(self.replies[rid])


def make_kb(config_reply):
    log = []
    replies = {0x05: driver.IDENTIFY_REPLY, 0x06: config_reply}
    kb = K636()
    kb._dev = {r: FakeDev(log, replies) for r in (0x05, 0x06, 0x08)}
    kb._perkey = {}
    kb._save_state = lambda: None
    return kb, log


def captured(name, update=0):
    """(config leída, [SETs del software]) del update n de una captura (sin paleta 08 b8)."""
    trs = load(name)
    starts = [i for i, t in enumerate(trs) if t.direction == "SET" and t.data == driver.CMD_READ_CONFIG]
    seg = trs[starts[update]:(starts[update + 1] if update + 1 < len(starts) else None)]
    cfg = next(t.data for t in seg if t.direction == "GET")
    sets = [t.data for t in seg if t.direction == "SET" and t.data[:3] != bytes([6, 8, 0xB8])
            and t.report_id != 8]
    return cfg, sets


def run(name, action, update=0):
    cfg, expected = captured(name, update)
    kb, log = make_kb(cfg)
    action(kb)
    got = [p for p in log if p != driver.CMD_IDENTIFY]
    assert len(got) == len(expected), f"{name}: {len(got)} paquetes vs {len(expected)}"
    for i, (g, e) in enumerate(zip(got, expected)):
        assert g == e, f"{name} paquete {i}: difiere en {[hex(j) for j in range(len(e)) if g[j] != e[j]][:10]}"


def test_esc_rojo():   run("02_esc_rojo", lambda kb: kb.set_all_colors({"Esc": (255, 0, 0)}))
def test_esc_verde():  run("03_esc_verde", lambda kb: kb.set_all_colors({"Esc": (0, 255, 0)}))
def test_esc_azul():   run("04_esc_azul", lambda kb: kb.set_all_colors({"Esc": (0, 0, 255)}))
def test_negro():      run("05_z_rojo", lambda kb: kb.set_all_colors({}), update=0)
def test_z_rojo():     run("05_z_rojo", lambda kb: kb.set_all_colors({"Z": (255, 0, 0)}), update=1)
def test_slot35():     run("06_numpad_punto_rojo", lambda kb: kb.set_all_colors({"NumLock": (255, 0, 0)}), update=1)
def test_respire():    run("07_efecto", lambda kb: kb.set_effect(2))
def test_rainbow():    run("08_efecto2", lambda kb: kb.set_effect(3))
def test_brillo():     run("09_brillo", lambda kb: kb.set_brightness(1))
def test_velocidad():  run("10_velocidad", lambda kb: kb.set_speed(1))
def test_reaction():   run("12_reaccion", lambda kb: kb.set_effect(12))


def test_live_formato():
    m = [t.data for t in load("11_musica") if t.report_id == 8]
    kb, log = make_kb(None)
    kb.live_slots([(0, 0, 0)] * 126)
    assert len(log[0]) == len(m[0]) and log[0][:4] == m[0][:4]


def test_lista_blanca():
    kb, log = make_kb(None)
    for bad in (bytes([6, 4, 0xD8]) + bytes(1029), bytes([5, 0x84, 0xD4, 0, 0, 0]), bytes([8, 0, 0, 0])):
        try:
            kb._send(bad)
        except ProtocolError:
            continue
        raise AssertionError(f"se permitió {bad[:4].hex()}")
    assert not log


if __name__ == "__main__":
    fails = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f(); print("OK  ", n)
            except Exception as e:
                fails += 1; print("FAIL", n, e)
    sys.exit(fails)
