"""El servidor OpenRGB probado con el cliente oficial de Python (openrgb-python) y con el parser
de cada versión de protocolo."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from k636.openrgb_server import LED_KEYS, OpenRGBServer, controller_data, led_name  # noqa: E402

openrgb = pytest.importorskip("openrgb")
from openrgb import utils  # noqa: E402


@pytest.mark.parametrize("version", [0, 1, 2, 3, 4])
def test_controller_data_parsea_en_todas_las_versiones(version):
    raw = controller_data(version, {"Esc": (255, 0, 0)})
    d = utils.ControllerData.unpack(raw, version)
    assert d.name == "Redragon K636"
    assert d.device_type == utils.DeviceType.KEYBOARD
    assert len(d.leds) == 94 == d.zones[0].num_leds
    assert [m.name for m in d.modes] == ["Direct"]
    assert d.zones[0].zone_type == utils.ZoneType.MATRIX
    assert d.colors[LED_KEYS.index("Esc")] == utils.RGBColor(255, 0, 0)
    assert d.leds[LED_KEYS.index("LCtrl")].name == "Key: Left Control"
    flat = [i for row in d.zones[0].matrix_map for i in row if i is not None]
    assert sorted(flat) == list(range(94))
    assert len(raw) == int.from_bytes(raw[:4], "little")


@pytest.fixture
def server():
    frames = []
    srv = OpenRGBServer(frames.append, port=0)
    srv.start()
    yield srv, frames
    srv.stop()


def test_cliente_real_ve_el_teclado_y_manda_colores(server):
    srv, frames = server
    client = openrgb.OpenRGBClient("127.0.0.1", srv.port, name="pytest")
    try:
        assert len(client.devices) == 1
        dev = client.devices[0]
        assert dev.name == "Redragon K636" and len(dev.leds) == 94
        dev.set_color(utils.RGBColor(0, 255, 0))
        assert _wait(lambda: frames and frames[-1].get("Space") == (0, 255, 0))
        dev.leds[LED_KEYS.index("Esc")].set_color(utils.RGBColor(255, 0, 0))
        assert _wait(lambda: frames[-1].get("Esc") == (255, 0, 0) and frames[-1].get("W") == (0, 255, 0))
        dev.zones[0].set_color(utils.RGBColor(0, 0, 255))
        assert _wait(lambda: frames[-1].get("Enter") == (0, 0, 255))
        assert any("pytest" in c for c in srv.clients)
    finally:
        client.disconnect()


def test_paquete_basura_cierra_solo_ese_cliente(server):
    import socket
    srv, _ = server
    s = socket.create_connection(("127.0.0.1", srv.port))
    s.sendall(b"HOLA" + b"\x00" * 12)
    s.settimeout(2)
    assert s.recv(16) == b""          # el servidor cerró la conexión
    s.close()
    client = openrgb.OpenRGBClient("127.0.0.1", srv.port, name="otro")
    assert len(client.devices) == 1
    client.disconnect()


def test_nombres_estandar():
    assert led_name("Esc") == "Key: Escape"
    assert led_name("Num0") == "Key: Number Pad 0"
    assert led_name("A") == "Key: A"


def _wait(cond, timeout=3.0):
    t = time.time() + timeout
    while time.time() < t:
        if cond():
            return True
        time.sleep(0.02)
    return False
