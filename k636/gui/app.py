"""Aplicación de escritorio del K636: efectos, pintado por tecla, Chroma y OpenRGB.

Todo lo que muestra va al teclado por el **modo en vivo** (RAM). La interfaz nunca escribe en la
flash del teclado; para eso existe el CLI con ``--persistente``.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys

from PySide6.QtCore import QLockFile, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox,
    QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget,
)

from .. import __version__
from .. import effects as fx
from ..chroma_broadcast import ChromaBroadcast, dll_available
from ..engine import LiveEngine, State, Status
from ..keymap import KEYS
from ..openrgb_server import OpenRGBServer
from ..prismatik import PrismatikSource, read_conf
from ..settings import CONFIG_DIR, Settings
from . import autostart
from .keyboard_view import KeyboardView

log = logging.getLogger("k636.gui")

PRIO_BROADCAST, PRIO_PRISMATIK, PRIO_OPENRGB = 1, 2, 3
IDLE_FPS = 5.0
EFFECT_ORDER = [fx.Wave.name, fx.Spectrum.name, fx.Breathing.name, fx.Starlight.name, fx.Static.name,
                fx.Gradient.name, fx.PerKey.name, fx.Off.name]
USES_COLOR = {fx.Static.name, fx.Breathing.name, fx.Gradient.name}
USES_SPEED = {fx.Wave.name, fx.Spectrum.name, fx.Breathing.name, fx.Starlight.name}
STATE_COLORS = {State.CONECTADO: "#2ecc71", State.BUSCANDO: "#f39c12", State.FALLO: "#e74c3c",
                State.DETENIDO: "#95a5a6"}


def app_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(30, 32, 38))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2, 14, 60, 36, 7, 7)
    for row in range(3):
        for col in range(6):
            p.setBrush(QColor.fromHsvF(((col + row) / 8) % 1.0, 0.85, 1.0))
            p.drawRoundedRect(7 + col * 9, 19 + row * 9, 7, 7, 2, 2)
    p.end()
    return QIcon(pm)


def scrollable(widget: QWidget) -> QScrollArea:
    """Envuelve una pestaña para que tenga barra de desplazamiento si no cabe."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area


def color_button_style(c) -> str:
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    fg = "#111" if lum > 150 else "#eee"
    return f"background-color: rgb{tuple(c)}; color: {fg}; border: 1px solid #555; border-radius: 4px; padding: 6px;"


class Bridge(QObject):
    """Lleva eventos de los hilos del motor/servidores al hilo de la interfaz."""
    status = Signal(object)
    frame = Signal(dict)
    clients = Signal(list)
    chroma_live = Signal(bool)
    prismatik = Signal(str, bool)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, engine: LiveEngine | None = None):
        super().__init__()
        self.s = settings
        self.bridge = Bridge()
        if engine is None:
            engine = LiveEngine(fps=self.s.fps, brightness=self.s.brightness / 100,
                                idle_fps=IDLE_FPS if self.s.idle_saving else 0.0)
        engine._on_status = self.bridge.status.emit       # (los tests inyectan un motor simulado)
        engine._on_frame = self.bridge.frame.emit
        self.engine = engine
        self.openrgb: OpenRGBServer | None = None
        self.chroma: ChromaBroadcast | None = None
        self._quitting = False

        self.setWindowTitle(f"K636 Lighting {__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1100, 560)
        self._build_ui()
        self._build_tray()

        self.bridge.status.connect(self._on_status)
        self.bridge.frame.connect(self.kb.set_colors)
        self.bridge.clients.connect(self._on_clients)
        self.bridge.chroma_live.connect(self._on_chroma_live)
        self.bridge.prismatik.connect(self._on_prismatik_status)

        self._save_timer = QTimer(self, singleShot=True, interval=600, timeout=self._save)
        self._load_into_ui()
        self._apply_effect()
        self.engine.start()
        if self.s.openrgb_enabled:
            self._start_openrgb()
        if self.s.chroma_enabled:
            self._start_chroma()
        self.prismatik: PrismatikSource | None = None
        if self.s.prismatik_enabled:
            self._start_prismatik()

    # ================================================================== UI
    def _build_ui(self):
        central = QWidget()
        root = QHBoxLayout(central)

        left = QVBoxLayout()
        self.kb = KeyboardView()
        self.kb.selectionChanged.connect(self._on_selection)
        left.addWidget(self.kb, 1)
        sel_row = QHBoxLayout()
        self.sel_label = QLabel("Selecciona teclas (clic o arrastrar; Ctrl para sumar)")
        btn_all = QPushButton("Todas", clicked=lambda: self.kb.set_selected(KEYS))
        btn_none = QPushButton("Ninguna", clicked=lambda: self.kb.set_selected([]))
        self.btn_paint = QPushButton("Pintar selección…", clicked=lambda: self._paint_selection())
        self.btn_clear = QPushButton("Apagar selección", clicked=lambda: self._paint_selection((0, 0, 0)))
        for w in (self.sel_label, btn_all, btn_none, self.btn_paint, self.btn_clear):
            sel_row.addWidget(w)
        sel_row.insertStretch(1)
        left.addLayout(sel_row)
        root.addLayout(left, 3)

        tabs = QTabWidget()
        tabs.addTab(scrollable(self._tab_lighting()), "Iluminación")
        tabs.addTab(scrollable(self._tab_integrations()), "Chroma / Ambi")
        tabs.addTab(scrollable(self._tab_advanced()), "Opciones")
        tabs.setMinimumWidth(330)
        root.addWidget(tabs, 1)
        self.setCentralWidget(central)

        self.status_dot = QLabel("●")
        self.status_text = QLabel("Iniciando…")
        self.statusBar().addWidget(self.status_dot)
        self.statusBar().addWidget(self.status_text, 1)
        self.btn_retry = QPushButton("Reintentar", clicked=self.engine.retry)
        self.btn_retry.hide()
        self.statusBar().addPermanentWidget(self.btn_retry)

    def _tab_lighting(self) -> QWidget:
        w = QWidget()
        f = self.lighting_form = QFormLayout(w)
        self.effect_combo = QComboBox()
        self.effect_combo.addItems(EFFECT_ORDER)
        self.effect_combo.currentTextChanged.connect(self._on_effect_changed)
        f.addRow("Efecto", self.effect_combo)
        self.btn_color = QPushButton("Color", clicked=lambda: self._pick("color"))
        self.btn_color2 = QPushButton("Color 2", clicked=lambda: self._pick("color2"))
        f.addRow("Color", self.btn_color)
        f.addRow("Color inicial", self.btn_color2)
        self.speed = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100)
        self.speed.valueChanged.connect(self._on_param)
        f.addRow("Velocidad", self.speed)
        self.direction = QComboBox()
        self.direction.addItems(["derecha", "izquierda", "abajo", "arriba"])
        self.direction.currentTextChanged.connect(self._on_param)
        f.addRow("Dirección", self.direction)
        self.brightness = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100)
        self.brightness.valueChanged.connect(self._on_brightness)
        self.brightness_label = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.brightness, 1)
        row.addWidget(self.brightness_label)
        f.addRow("Brillo", row)
        note = QLabel("Los colores se envían en vivo y no se guardan en el teclado. "
                      "Al desconectarlo vuelve a su efecto de fábrica/guardado.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        f.addRow(note)
        return w

    def _tab_integrations(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        g1 = QGroupBox("Servidor SDK de OpenRGB (Artemis, por tecla)")
        f1 = QFormLayout(g1)
        self.openrgb_check = QCheckBox("Activado (solo en este PC, 127.0.0.1)")
        self.openrgb_check.toggled.connect(self._on_openrgb_toggled)
        self.openrgb_port = QSpinBox(minimum=1024, maximum=65535)
        self.openrgb_port.editingFinished.connect(self._on_openrgb_port)
        self.openrgb_state = QLabel("Desactivado")
        self.openrgb_clients = QListWidget()
        self.openrgb_clients.setMaximumHeight(70)
        f1.addRow(self.openrgb_check)
        f1.addRow("Puerto", self.openrgb_port)
        f1.addRow("Estado", self.openrgb_state)
        f1.addRow("Clientes", self.openrgb_clients)
        help1 = QLabel("Para Razer Chroma por tecla: instala Artemis RGB, activa su plugin "
                       "<i>Chroma</i> y su proveedor <i>OpenRGB</i> apuntando a este puerto. "
                       "El K636 aparecerá como un teclado más. Ver docs/CHROMA.md.")
        help1.setWordWrap(True)
        f1.addRow(help1)
        v.addWidget(g1)

        g2 = QGroupBox("Razer Chroma Broadcast (5 colores por zonas)")
        f2 = QFormLayout(g2)
        self.chroma_check = QCheckBox("Activado")
        self.chroma_check.toggled.connect(self._on_chroma_toggled)
        self.chroma_appid = QLineEdit(placeholderText="App ID de Razer: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
        self.chroma_appid.editingFinished.connect(self._on_chroma_appid)
        self.chroma_layout = QComboBox()
        self.chroma_layout.addItems(list(fx.ZONE_LAYOUTS))
        self.chroma_layout.currentTextChanged.connect(self._on_chroma_opts)
        self.chroma_smooth = QCheckBox("Degradado entre zonas")
        self.chroma_smooth.toggled.connect(self._on_chroma_opts)
        self.chroma_state = QLabel("Desactivado")
        f2.addRow(self.chroma_check)
        f2.addRow("App ID", self.chroma_appid)
        f2.addRow("Zonas", self.chroma_layout)
        f2.addRow(self.chroma_smooth)
        f2.addRow("Estado", self.chroma_state)
        if not dll_available():
            self.chroma_state.setText("RzChromaBroadcastAPI no encontrado (instala Razer Synapse)")
        v.addWidget(g2)

        g3 = QGroupBox("Prismatik (tu ambilight)")
        f3 = QFormLayout(g3)
        self.prismatik_check = QCheckBox("Seguir los colores de Prismatik")
        self.prismatik_check.toggled.connect(self._on_prismatik_toggled)
        self.prismatik_state = QLabel("Desactivado")
        self.prismatik_state.setWordWrap(True)
        self.openrgb_transparent = QCheckBox("Negro de Artemis/OpenRGB = transparente")
        self.openrgb_transparent.setToolTip("Las teclas que Artemis manda en negro dejan ver a Prismatik "
                                            "o al efecto local (como Transparent Black en Artemis).")
        self.openrgb_transparent.toggled.connect(lambda v: self._set("openrgb_transparent_black", v))
        f3.addRow(self.prismatik_check)
        f3.addRow("Estado", self.prismatik_state)
        self.prismatik_sat = QSlider(Qt.Orientation.Horizontal, minimum=100, maximum=300)
        self.prismatik_gain = QSlider(Qt.Orientation.Horizontal, minimum=100, maximum=300)
        self.prismatik_sat.valueChanged.connect(self._on_prismatik_enhance)
        self.prismatik_gain.valueChanged.connect(self._on_prismatik_enhance)
        f3.addRow("Saturación", self.prismatik_sat)
        f3.addRow("Intensidad", self.prismatik_gain)
        f3.addRow(self.openrgb_transparent)
        help3 = QLabel("Lee los colores que Prismatik ya calcula (sin otra captura de pantalla). "
                       "Requiere la API activada en Prismatik → Experimental. Prioridad: Chroma de un "
                       "juego encima, Prismatik debajo, efecto local al fondo.")
        help3.setWordWrap(True)
        f3.addRow(help3)
        v.insertWidget(0, g3)                      # lo más usado, arriba
        v.addStretch(1)
        return w

    def _tab_advanced(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        self.fps = QSpinBox(minimum=10, maximum=60, suffix=" fps")
        self.fps.valueChanged.connect(self._on_fps)
        f.addRow("Frecuencia", self.fps)
        self.idle_saving = QCheckBox(f"Ahorro: si los colores no cambian, enviar a {IDLE_FPS:g} fps")
        self.idle_saving.setToolTip("Cualquier cambio vuelve a la frecuencia completa al instante.")
        self.idle_saving.toggled.connect(self._on_idle_saving)
        f.addRow(self.idle_saving)
        self.blank_exit = QCheckBox("Apagar las teclas al salir")
        self.blank_exit.toggled.connect(lambda v: self._set("blank_on_exit", v))
        f.addRow(self.blank_exit)
        self.start_min = QCheckBox("Iniciar minimizado en la bandeja")
        self.start_min.toggled.connect(lambda v: self._set("start_minimized", v))
        f.addRow(self.start_min)
        self.autostart = QCheckBox("Iniciar con Windows")
        self.autostart.setChecked(autostart.is_enabled())
        self.autostart.toggled.connect(self._on_autostart)
        f.addRow(self.autostart)
        info = QLabel(f"Preferencias y registro en:<br><code>{CONFIG_DIR}</code><br><br>"
                      "Cierra el software oficial de Redragon mientras uses esta aplicación.")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f.addRow(info)
        return w

    def _build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        menu = QMenu()
        menu.addAction(QAction("Mostrar", self, triggered=self._show))
        self.pause_action = QAction("Pausar", self, checkable=True, toggled=self._on_pause)
        menu.addAction(self.pause_action)
        menu.addSeparator()
        menu.addAction(QAction("Salir", self, triggered=self.quit))
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self._show() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.setToolTip("K636 Lighting")
        self.tray.show()

    # ================================================================== estado <-> UI
    def _load_into_ui(self):
        s = self.s
        widgets = (self.effect_combo, self.speed, self.direction, self.brightness, self.fps, self.idle_saving,
                   self.blank_exit,
                   self.start_min, self.openrgb_check, self.openrgb_port, self.chroma_check, self.chroma_appid,
                   self.chroma_layout, self.chroma_smooth, self.prismatik_check, self.openrgb_transparent,
                   self.prismatik_sat, self.prismatik_gain)
        for wd in widgets:
            wd.blockSignals(True)
        self.effect_combo.setCurrentText(s.effect if s.effect in EFFECT_ORDER else fx.Wave.name)
        self.speed.setValue(int(s.speed * 100))
        self.direction.setCurrentText(s.direction)
        self.brightness.setValue(s.brightness)
        self.fps.setValue(s.fps)
        self.idle_saving.setChecked(s.idle_saving)
        self.blank_exit.setChecked(s.blank_on_exit)
        self.start_min.setChecked(s.start_minimized)
        self.openrgb_check.setChecked(s.openrgb_enabled)
        self.openrgb_port.setValue(s.openrgb_port)
        self.chroma_check.setChecked(s.chroma_enabled)
        self.chroma_appid.setText(s.chroma_app_id)
        self.chroma_layout.setCurrentText(s.chroma_layout)
        self.chroma_smooth.setChecked(s.chroma_smooth)
        self.prismatik_check.setChecked(s.prismatik_enabled)
        self.prismatik_sat.setValue(int(s.prismatik_saturation * 100))
        self.prismatik_gain.setValue(int(s.prismatik_gain * 100))
        self.openrgb_transparent.setChecked(s.openrgb_transparent_black)
        for wd in widgets:
            wd.blockSignals(False)
        self._refresh_controls()

    def _refresh_controls(self):
        e = self.s.effect
        f = self.lighting_form
        f.setRowVisible(self.btn_color, e in USES_COLOR)
        f.setRowVisible(self.btn_color2, e == fx.Gradient.name)
        f.setRowVisible(self.speed, e in USES_SPEED)
        f.setRowVisible(self.direction, e == fx.Wave.name)
        f.labelForField(self.btn_color).setText("Color final" if e == fx.Gradient.name else "Color")
        self.btn_color.setStyleSheet(color_button_style(self.s.color))
        self.btn_color2.setStyleSheet(color_button_style(self.s.color2))
        self.btn_color.setText("#%02X%02X%02X" % self.s.color)
        self.btn_color2.setText("#%02X%02X%02X" % self.s.color2)
        self.brightness_label.setText(f"{self.s.brightness}%")

    def _set(self, name, value):
        setattr(self.s, name, value)
        self._save_timer.start()

    def _save(self):
        try:
            self.s.save()
        except OSError as e:
            log.error("no se pudieron guardar las preferencias: %s", e)

    def _apply_effect(self):
        self.engine.effect = self.s.build_effect()
        self._refresh_controls()

    # ================================================================== eventos
    def _on_effect_changed(self, name):
        self._set("effect", name)
        self._apply_effect()

    def _on_param(self, *_):
        self._set("speed", self.speed.value() / 100)
        self._set("direction", self.direction.currentText())
        self._apply_effect()

    def _on_brightness(self, v):
        self._set("brightness", v)
        self.engine.brightness = v / 100
        self._refresh_controls()

    def _on_fps(self, v):
        self._set("fps", v)
        self.engine.fps = v

    def _on_idle_saving(self, on):
        self._set("idle_saving", on)
        self.engine.idle_fps = IDLE_FPS if on else 0.0

    def _pick(self, attr):
        cur = QColor(*getattr(self.s, attr))
        c = QColorDialog.getColor(cur, self, "Elegir color")
        if c.isValid():
            self._set(attr, (c.red(), c.green(), c.blue()))
            self._apply_effect()

    def _on_selection(self, keys):
        n = len(keys)
        self.sel_label.setText(f"{n} tecla{'s' if n != 1 else ''} seleccionada{'s' if n != 1 else ''}"
                               if n else "Selecciona teclas (clic o arrastrar; Ctrl para sumar)")

    def _paint_selection(self, color=None):
        keys = self.kb.selected
        if not keys:
            QMessageBox.information(self, "Pintar", "Primero selecciona una o más teclas en el teclado.")
            return
        if color is None:
            c = QColorDialog.getColor(QColor(*self.s.color), self, "Color para la selección")
            if not c.isValid():
                return
            color = (c.red(), c.green(), c.blue())
        if self.s.effect != fx.PerKey.name and not self.s.perkey:
            # Partir de lo que se ve ahora para no perder el resto del teclado.
            self.s.perkey = {k: v for k, v in self.engine.effect.render(0.0).items() if any(v)}
        for k in keys:
            if any(color):
                self.s.perkey[k] = color
            else:
                self.s.perkey.pop(k, None)
        self._set("perkey", self.s.perkey)
        self.effect_combo.setCurrentText(fx.PerKey.name)      # dispara _on_effect_changed
        self._apply_effect()

    def _on_status(self, st: Status):
        color = STATE_COLORS.get(st.state, "#95a5a6")
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 16px;")
        txt = st.state.value.capitalize()
        if st.state == State.CONECTADO and st.fps:
            src = {"efecto": "efecto local", "openrgb": "OpenRGB/Artemis", "broadcast": "Chroma Broadcast",
                   "prismatik": "Prismatik"}
            names = " + ".join(src.get(x, x) for x in st.source.split("+"))
            txt += f" · {st.fps:.0f} fps · fuente: {names}"
        elif st.message:
            txt += f" · {st.message}"
        self.status_text.setText(txt)
        self.btn_retry.setVisible(st.state == State.FALLO)
        self.tray.setToolTip(f"K636 Lighting — {st.state.value}")
        if st.state == State.FALLO and self.isHidden():
            self.tray.showMessage("K636", st.message, QSystemTrayIcon.MessageIcon.Warning)

    def _on_autostart(self, on):
        try:
            autostart.set_enabled(on)
            if on and not self.s.start_minimized:
                self.start_min.setChecked(True)
        except OSError as e:
            QMessageBox.warning(self, "Inicio automático", f"No se pudo cambiar: {e}")
            self.autostart.blockSignals(True)
            self.autostart.setChecked(autostart.is_enabled())
            self.autostart.blockSignals(False)

    def _on_pause(self, paused):
        if paused:
            self.engine.stop()
        else:
            self.engine.start()

    # ---------------------------------------------------------------- OpenRGB
    def _start_openrgb(self):
        self._stop_openrgb()
        self.openrgb = OpenRGBServer(self._openrgb_colors, port=self.s.openrgb_port,
                                     on_clients=self.bridge.clients.emit)
        try:
            self.openrgb.start()
            self.openrgb_state.setText(f"Escuchando en 127.0.0.1:{self.openrgb.port}")
        except OSError as e:
            self.openrgb = None
            self.openrgb_state.setText(f"No se pudo abrir el puerto {self.s.openrgb_port}: {e.strerror or e}. "
                                       "¿Está OpenRGB abierto con su servidor?")

    def _stop_openrgb(self):
        if self.openrgb:
            self.openrgb.stop()
            self.openrgb = None
        self.engine.clear_external("openrgb")
        self.openrgb_state.setText("Desactivado")

    def _openrgb_colors(self, frame):
        self.engine.push_external("openrgb", frame, priority=PRIO_OPENRGB, ttl=None,
                                  transparent_black=self.s.openrgb_transparent_black)

    # ---------------------------------------------------------------- Prismatik
    def _start_prismatik(self):
        self._stop_prismatik()
        conf = read_conf()
        self.prismatik = PrismatikSource(self._prismatik_frame, port=conf.port, key=conf.key, fps=self.s.fps,
                                         on_status=self.bridge.prismatik.emit,
                                         saturation=self.s.prismatik_saturation, gain=self.s.prismatik_gain)
        self.prismatik.start()
        self.prismatik_state.setText("Conectando…" if conf.enabled is not False else
                                     "La API de Prismatik está desactivada (Prismatik → Experimental)")

    def _stop_prismatik(self):
        if getattr(self, "prismatik", None):
            self.prismatik.stop()
            self.prismatik = None
        self.engine.clear_external("prismatik")
        if hasattr(self, "prismatik_state"):
            self.prismatik_state.setText("Desactivado")

    def _prismatik_frame(self, frame):
        self.engine.push_external("prismatik", frame, priority=PRIO_PRISMATIK, ttl=2.0)

    def _on_prismatik_status(self, text, ok):
        if self.prismatik is None:
            return
        self.prismatik_state.setText(text)
        if not ok:
            self.engine.clear_external("prismatik")

    def _on_prismatik_enhance(self, *_):
        self._set("prismatik_saturation", self.prismatik_sat.value() / 100)
        self._set("prismatik_gain", self.prismatik_gain.value() / 100)
        if self.prismatik:
            self.prismatik.saturation = self.s.prismatik_saturation
            self.prismatik.gain = self.s.prismatik_gain

    def _on_prismatik_toggled(self, on):
        self._set("prismatik_enabled", on)
        self._start_prismatik() if on else self._stop_prismatik()

    def _on_clients(self, clients):
        self.openrgb_clients.clear()
        self.openrgb_clients.addItems(clients)
        if not clients:
            self.engine.clear_external("openrgb")

    def _on_openrgb_toggled(self, on):
        self._set("openrgb_enabled", on)
        self._start_openrgb() if on else self._stop_openrgb()

    def _on_openrgb_port(self):
        if self.openrgb_port.value() != self.s.openrgb_port:
            self._set("openrgb_port", self.openrgb_port.value())
            if self.s.openrgb_enabled:
                self._start_openrgb()

    # ---------------------------------------------------------------- Chroma Broadcast
    def _start_chroma(self):
        self._stop_chroma()
        if not self.s.chroma_app_id.strip():
            self.chroma_state.setText("Falta el App ID de Razer")
            return
        try:
            self.chroma = ChromaBroadcast(self.s.chroma_app_id, self._chroma_colors, self.bridge.chroma_live.emit)
            self.chroma.start()
            self.chroma_state.setText("Esperando colores de Chroma…")
        except ValueError:
            self.chroma = None
            self.chroma_state.setText("El App ID no es un GUID válido")
        except (OSError, RuntimeError) as e:
            self.chroma = None
            self.chroma_state.setText(str(e))

    def _stop_chroma(self):
        if self.chroma:
            try:
                self.chroma.stop()
            except Exception as e:
                log.warning("al detener Chroma: %s", e)
            self.chroma = None
        self.engine.clear_external("broadcast")
        if hasattr(self, "chroma_state"):
            self.chroma_state.setText("Desactivado")

    def _chroma_colors(self, colors):
        frame = fx.distribute(colors, self.s.chroma_layout, self.s.chroma_smooth)
        self.engine.push_external("broadcast", frame, priority=PRIO_BROADCAST, ttl=None)

    def _on_chroma_live(self, live):
        self.chroma_state.setText("Recibiendo colores (LIVE)" if live else "Chroma inactivo")
        if not live:
            self.engine.clear_external("broadcast")

    def _on_chroma_toggled(self, on):
        self._set("chroma_enabled", on)
        self._start_chroma() if on else self._stop_chroma()

    def _on_chroma_appid(self):
        self._set("chroma_app_id", self.chroma_appid.text().strip())
        if self.s.chroma_enabled:
            self._start_chroma()

    def _on_chroma_opts(self, *_):
        self._set("chroma_layout", self.chroma_layout.currentText())
        self._set("chroma_smooth", self.chroma_smooth.isChecked())

    # ================================================================== ventana
    def _show(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if self._quitting or not QSystemTrayIcon.isSystemTrayAvailable():
            self._shutdown()
            e.accept()
            return
        e.ignore()
        self.hide()
        self.tray.showMessage("K636 Lighting", "Sigue funcionando en la bandeja del sistema.",
                              QSystemTrayIcon.MessageIcon.Information, 2500)

    def quit(self):
        self._quitting = True
        self.close()
        QApplication.quit()

    def _shutdown(self):
        self._save_timer.stop()
        self._save()
        self._stop_chroma()
        self._stop_prismatik()
        self._stop_openrgb()
        self.engine.stop(blank=self.s.blank_on_exit)
        self.tray.hide()


def setup_logging():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(CONFIG_DIR / "k636.log", maxBytes=1_000_000,
                                                   backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler, logging.StreamHandler()])


def self_check() -> int:
    """Verifica que la instalación está completa SIN abrir el teclado (para probar el .exe)."""
    import hid
    from PySide6 import __version__ as qt_version
    from .. import driver
    from ..keymap import KEYS as keys
    problems = []
    if len(keys) != 94:
        problems.append(f"mapa con {len(keys)} teclas")
    if len(driver.FRAME_BC_TEMPLATE) != 1032 or len(driver.FRAME_C0) != 1032:
        problems.append("plantillas de paquetes incompletas")
    try:
        n = len(hid.enumerate(driver.VID, driver.PID))          # solo enumera, no abre
    except Exception as e:                                       # pragma: no cover
        problems.append(f"hidapi: {e}")
        n = -1
    msg = (f"k636 {__version__} · PySide6 {qt_version} · interfaces del K636 visibles: {n} · "
           f"{'OK' if not problems else 'PROBLEMAS: ' + '; '.join(problems)}")
    log.info("autocomprobación: %s", msg)
    print(msg)
    return 0 if not problems else 1


def main(argv=None) -> int:
    setup_logging()
    argv = list(argv if argv is not None else sys.argv)
    if "--check" in argv:
        return self_check()
    try:
        if autostart.refresh():
            log.info("inicio automático actualizado a: %s", autostart.command())
    except OSError as e:
        log.warning("no se pudo actualizar el inicio automático: %s", e)
    app = QApplication(argv)
    app.setApplicationName("K636 Lighting")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")

    lock = QLockFile(str(CONFIG_DIR / "k636.lock"))
    if not lock.tryLock(100):
        QMessageBox.warning(None, "K636 Lighting", "La aplicación ya está abierta (mira la bandeja del sistema).")
        return 1

    settings = Settings.load()
    win = MainWindow(settings)
    if not (settings.start_minimized and QSystemTrayIcon.isSystemTrayAvailable()):
        win.show()
    sys.excepthook = lambda *exc: log.critical("error no controlado", exc_info=exc)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
