"""Prueba de humo de la interfaz (offscreen, motor simulado: nunca toca el teclado real)."""
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from k636 import effects as fx  # noqa: E402
from k636.engine import LiveEngine  # noqa: E402
from k636.settings import Settings  # noqa: E402
from test_engine import FakeKB, world  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(app, seconds):
    t = time.time() + seconds
    while time.time() < t:
        app.processEvents()
        time.sleep(0.01)


def make_window(app, w, **settings):
    from k636.gui.app import MainWindow

    class TestWindow(MainWindow):
        def _save(self):
            pass

    eng = LiveEngine(fps=30, device_factory=lambda: FakeKB(w), is_present=lambda: True)
    win = TestWindow(Settings(openrgb_enabled=False, **settings), engine=eng)
    win.show()
    return win


def test_ventana_transmite_y_pinta(app, tmp_path):
    w = world()
    win = make_window(app, w)
    try:
        pump(app, 0.5)
        assert w["frames"], "el motor simulado no recibió frames"
        assert "Conectado" in win.status_text.text()
        win.kb.set_selected(["Esc", "W"])
        win._paint_selection((255, 0, 0))
        pump(app, 0.3)
        assert win.s.effect == fx.PerKey.name
        assert w["frames"][-1]["Esc"] == (255, 0, 0)
        win.brightness.setValue(50)
        pump(app, 0.3)
        assert w["frames"][-1]["Esc"] == (128, 0, 0)
        win.grab().save(str(tmp_path / "ventana.png"))
    finally:
        win.quit()


def test_openrgb_desde_la_interfaz(app):
    openrgb = pytest.importorskip("openrgb")
    w = world()
    win = make_window(app, w, openrgb_port=0)
    try:
        win.openrgb_check.setChecked(True)
        assert win.openrgb is not None
        client = openrgb.OpenRGBClient("127.0.0.1", win.openrgb.port, name="artemis-simulado")
        client.devices[0].set_color(openrgb.utils.RGBColor(0, 0, 255))
        pump(app, 0.5)
        assert w["frames"][-1]["Space"] == (0, 0, 255)
        assert win.openrgb_clients.count() == 1
        client.disconnect()
        pump(app, 0.5)
        assert win.openrgb_clients.count() == 0
        assert w["frames"][-1].get("Space") != (0, 0, 255)       # vuelve al efecto local
    finally:
        win.quit()


def test_boton_pintar_seleccion(app, monkeypatch):
    """Pulsa el botón real (antes recibía el bool de 'clicked' como si fuera el color)."""
    from PySide6.QtGui import QColor
    from k636.gui import app as appmod
    monkeypatch.setattr(appmod.QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor(0, 255, 0)))
    w = world()
    win = make_window(app, w, effect=fx.Static.name, color=(0, 0, 255))
    try:
        pump(app, 0.3)
        win.kb.set_selected(["Esc", "Q"])
        win.btn_paint.click()
        pump(app, 0.3)
        assert win.s.effect == fx.PerKey.name
        assert w["frames"][-1]["Esc"] == (0, 255, 0) and w["frames"][-1]["Q"] == (0, 255, 0)
        assert w["frames"][-1]["W"] == (0, 0, 255)          # el resto conserva el color anterior
        win.kb.set_selected(["Q"])
        win.btn_clear.click()
        pump(app, 0.3)
        assert w["frames"][-1].get("Q", (0, 0, 0)) == (0, 0, 0)
    finally:
        win.quit()


def test_prismatik_debajo_y_chroma_encima(app, monkeypatch):
    openrgb = pytest.importorskip("openrgb")
    from k636.gui import app as appmod
    from k636.prismatik import PrismatikConf
    from test_prismatik import LEDS, FakePrismatik
    prism = FakePrismatik()
    prism.colors = [(0, 0, 180)] * len(LEDS)
    monkeypatch.setattr(appmod, "read_conf", lambda: PrismatikConf(port=prism.port, enabled=True, found=True))
    w = world()
    win = make_window(app, w, openrgb_port=0, prismatik_enabled=True, prismatik_saturation=1.0, prismatik_gain=1.0)
    try:
        pump(app, 1.4)                                      # la barra de estado se refresca cada 1 s
        assert w["frames"][-1]["Space"] == (0, 0, 180), "no sigue a Prismatik"
        assert "Prismatik" in win.status_text.text()
        win.openrgb_check.setChecked(True)
        client = openrgb.OpenRGBClient("127.0.0.1", win.openrgb.port, name="artemis-simulado")
        dev = client.devices[0]
        colors = [openrgb.utils.RGBColor(0, 0, 0)] * len(dev.leds)
        from k636.openrgb_server import LED_KEYS
        colors[LED_KEYS.index("W")] = openrgb.utils.RGBColor(255, 0, 0)
        dev.set_colors(colors)
        pump(app, 0.5)
        f = w["frames"][-1]
        assert f["W"] == (255, 0, 0) and f["Space"] == (0, 0, 180)    # Chroma encima, Prismatik debajo
        client.disconnect()
    finally:
        win.quit()
        prism.close()
