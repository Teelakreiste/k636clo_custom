"""Widget que dibuja el K636 con los colores actuales y permite seleccionar teclas."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..keymap import KEYS

LABELS = {
    "Backspace": "⌫", "CapsLock": "Caps", "LShift": "Shift", "RShift": "Shift", "LCtrl": "Ctrl",
    "RCtrl": "Ctrl", "LWin": "Win", "LAlt": "Alt", "RAlt": "Alt", "Space": "", "Enter": "Enter",
    "Up": "↑", "Down": "↓", "Left": "←", "Right": "→", "PrtSc": "PrtSc", "NumLock": "Num",
    "Num /": "/", "Num*": "*", "Num-": "−", "Num+": "+", "Num .": ".",
    **{f"Num{i}": str(i) for i in range(10)},
}

_X0 = min(r[0] for _, _, r in KEYS.values())
_Y0 = min(r[1] for _, _, r in KEYS.values())
_X1 = max(r[2] for _, _, r in KEYS.values())
_Y1 = max(r[3] for _, _, r in KEYS.values())
_PAD = 8


class KeyboardView(QWidget):
    selectionChanged = Signal(list)
    keyClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(560, 200)
        self.setMouseTracking(True)
        self._colors: dict[str, tuple[int, int, int]] = {}
        self._selected: set[str] = set()
        self._hover: str | None = None
        self._drag_mode: bool | None = None
        self.selectable = True

    # ------------------------------------------------------------------ datos
    def set_colors(self, colors: dict[str, tuple[int, int, int]]):
        self._colors = colors
        self.update()

    @property
    def selected(self) -> list[str]:
        return sorted(self._selected, key=lambda k: KEYS[k][0])

    def set_selected(self, keys):
        self._selected = set(keys) & set(KEYS)
        self.selectionChanged.emit(self.selected)
        self.update()

    # ------------------------------------------------------------------ geometría
    def _transform(self):
        w, h = self.width() - 2 * _PAD, self.height() - 2 * _PAD
        s = min(w / (_X1 - _X0), h / (_Y1 - _Y0))
        ox = _PAD + (w - s * (_X1 - _X0)) / 2
        oy = _PAD + (h - s * (_Y1 - _Y0)) / 2
        return s, ox, oy

    def key_rect(self, key: str) -> QRectF:
        s, ox, oy = self._transform()
        x1, y1, x2, y2 = KEYS[key][2]
        return QRectF(ox + (x1 - _X0) * s, oy + (y1 - _Y0) * s, (x2 - x1) * s, (y2 - y1) * s)

    def key_at(self, p: QPointF) -> str | None:
        for k in KEYS:
            if self.key_rect(k).adjusted(-2, -2, 2, 2).contains(p):
                return k
        return None

    # ------------------------------------------------------------------ dibujo
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        s, ox, oy = self._transform()
        body = QRectF(ox - 6 * s, oy - 6 * s, (_X1 - _X0 + 12) * s, (_Y1 - _Y0 + 12) * s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(28, 30, 34))
        p.drawRoundedRect(body, 10, 10)
        p.setBrush(Qt.BrushStyle.NoBrush)          # drawPath no debe rellenar las teclas
        font = QFont(self.font())
        font.setPixelSize(max(8, int(7.5 * s)))
        font.setBold(True)
        p.setFont(font)
        for k in KEYS:
            r = self.key_rect(k)
            c = self._colors.get(k, (0, 0, 0))
            lit = QColor(*c)
            path = QPainterPath()
            path.addRoundedRect(r, 3.5 * s, 3.5 * s)
            p.fillPath(path, QColor(48, 51, 58))
            if any(c):
                glow = QColor(lit)
                glow.setAlpha(210)
                p.fillPath(path, glow)
            sel = k in self._selected
            pen = QPen(QColor(255, 255, 255) if sel else QColor(255, 255, 255, 70 if k == self._hover else 25))
            pen.setWidthF(2.2 if sel else 1.0)
            p.setPen(pen)
            p.drawPath(path)
            lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
            p.setPen(QColor(20, 20, 20) if lum > 150 else QColor(235, 235, 235))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, LABELS.get(k, k))
        if not self.isEnabled():
            p.fillRect(self.rect(), pal.window().color().darker(110))
        p.end()

    # ------------------------------------------------------------------ ratón
    def mousePressEvent(self, e: QMouseEvent):
        k = self.key_at(e.position())
        if k is None:
            if self.selectable and e.button() == Qt.MouseButton.LeftButton:
                self.set_selected([])
            return
        self.keyClicked.emit(k)
        if not self.selectable:
            return
        if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            self._drag_mode = k not in self._selected
        else:
            self._selected = set()
            self._drag_mode = True
        self._apply_drag(k)

    def mouseMoveEvent(self, e: QMouseEvent):
        k = self.key_at(e.position())
        if k != self._hover:
            self._hover = k
            self.setToolTip(k or "")
            self.update()
        if self._drag_mode is not None and k:
            self._apply_drag(k)

    def mouseReleaseEvent(self, _):
        if self._drag_mode is not None:
            self._drag_mode = None
            self.selectionChanged.emit(self.selected)

    def leaveEvent(self, _):
        self._hover = None
        self.update()

    def _apply_drag(self, k: str):
        if self._drag_mode:
            self._selected.add(k)
        else:
            self._selected.discard(k)
        self.update()
