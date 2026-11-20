"""Efectos de iluminación calculados en el PC (se envían como frames en vivo, nunca a la flash).

Cada efecto es un objeto con ``render(t) -> dict[tecla, (r, g, b)]``, donde ``t`` son los
segundos desde que empezó. La geometría sale de las posiciones de las teclas en la imagen del
software oficial (``KEYS[...][2]``), normalizadas a 0..1.
"""
from __future__ import annotations

import colorsys
import math
import random
from dataclasses import dataclass, field

from .keymap import KEYS

RGB = tuple[int, int, int]
Frame = dict[str, RGB]


def _centers() -> dict[str, tuple[float, float]]:
    xs = [v for _, _, (x1, _, x2, _) in KEYS.values() for v in (x1, x2)]
    ys = [v for _, _, (_, y1, _, y2) in KEYS.values() for v in (y1, y2)]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return {k: (((r[0] + r[2]) / 2 - x0) / (x1 - x0), ((r[1] + r[3]) / 2 - y0) / (y1 - y0))
            for k, (_, _, r) in KEYS.items()}


CENTERS = _centers()      # tecla -> (x, y) en 0..1
KEY_NAMES = list(KEYS)


def clamp8(v: float) -> int:
    return 0 if v <= 0 else 255 if v >= 255 else int(v + 0.5)


def hsv(h: float, s: float = 1.0, v: float = 1.0) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return clamp8(r * 255), clamp8(g * 255), clamp8(b * 255)


def lerp(a: RGB, b: RGB, f: float) -> RGB:
    f = 0.0 if f < 0 else 1.0 if f > 1 else f
    return tuple(clamp8(a[i] + (b[i] - a[i]) * f) for i in range(3))  # type: ignore[return-value]


def scale(frame: Frame, factor: float) -> Frame:
    """Brillo por software (0..1)."""
    if factor >= 0.999:
        return frame
    return {k: (clamp8(r * factor), clamp8(g * factor), clamp8(b * factor)) for k, (r, g, b) in frame.items()}


# --------------------------------------------------------------------------- efectos
class Effect:
    name = "?"
    animated = True

    def render(self, t: float) -> Frame:  # pragma: no cover - interfaz
        raise NotImplementedError


@dataclass
class Off(Effect):
    name = "Apagado"
    animated = False

    def render(self, t: float) -> Frame:
        return {}


@dataclass
class Static(Effect):
    color: RGB = (255, 255, 255)
    name = "Color fijo"
    animated = False

    def render(self, t: float) -> Frame:
        return {k: self.color for k in KEY_NAMES}


@dataclass
class PerKey(Effect):
    """Colores pintados tecla por tecla en la interfaz."""
    colors: Frame = field(default_factory=dict)
    name = "Por tecla"
    animated = False

    def render(self, t: float) -> Frame:
        return dict(self.colors)


@dataclass
class Wave(Effect):
    """Arcoíris que se desplaza. direction: 'derecha', 'izquierda', 'abajo', 'arriba'."""
    speed: float = 0.25            # vueltas de color por segundo
    width: float = 1.0             # teclados que ocupa un ciclo de color
    direction: str = "derecha"
    saturation: float = 1.0
    name = "Ola arcoíris"

    def render(self, t: float) -> Frame:
        out = {}
        for k, (x, y) in CENTERS.items():
            pos = {"derecha": -x, "izquierda": x, "abajo": -y, "arriba": y}.get(self.direction, -x)
            out[k] = hsv(pos / max(self.width, 0.05) + t * self.speed, self.saturation)
        return out


@dataclass
class Spectrum(Effect):
    """Todo el teclado recorre el espectro."""
    speed: float = 0.1
    name = "Espectro"

    def render(self, t: float) -> Frame:
        c = hsv(t * self.speed)
        return {k: c for k in KEY_NAMES}


@dataclass
class Breathing(Effect):
    color: RGB = (0, 160, 255)
    period: float = 4.0            # segundos por respiración
    name = "Respiración"

    def render(self, t: float) -> Frame:
        f = (1 - math.cos(2 * math.pi * t / max(self.period, 0.2))) / 2
        c = lerp((0, 0, 0), self.color, f * f)
        return {k: c for k in KEY_NAMES}


@dataclass
class Gradient(Effect):
    left: RGB = (255, 0, 80)
    right: RGB = (0, 120, 255)
    name = "Degradado"
    animated = False

    def render(self, t: float) -> Frame:
        return {k: lerp(self.left, self.right, x) for k, (x, _) in CENTERS.items()}


@dataclass
class Starlight(Effect):
    """Destellos aleatorios que se apagan."""
    color: RGB | None = None       # None = colores aleatorios
    density: float = 6.0           # destellos nuevos por segundo
    fade: float = 1.2              # segundos que dura cada destello
    seed: int | None = None
    name = "Estrellas"

    def __post_init__(self):
        self._rng = random.Random(self.seed)
        self._stars: dict[str, tuple[float, RGB]] = {}
        self._last = None

    def render(self, t: float) -> Frame:
        dt = 0.0 if self._last is None else max(0.0, t - self._last)
        self._last = t
        expected = self.density * dt
        count = int(expected) + (1 if self._rng.random() < expected - int(expected) else 0)
        for _ in range(count):
            k = self._rng.choice(KEY_NAMES)
            self._stars[k] = (t, self.color or hsv(self._rng.random()))
        out = {}
        for k, (t0, c) in list(self._stars.items()):
            f = 1 - (t - t0) / self.fade
            if f <= 0:
                del self._stars[k]
            else:
                out[k] = lerp((0, 0, 0), c, f)
        return out


EFFECTS = {cls.name: cls for cls in (Off, Static, PerKey, Wave, Spectrum, Breathing, Gradient, Starlight)}


# --------------------------------------------------------------------------- pocos colores -> zonas
ZONE_LAYOUTS = ("columnas", "filas", "principal")


def distribute(colors: list[RGB], layout: str = "columnas", smooth: bool = True) -> Frame:
    """Reparte N colores (p. ej. los 5 de Chroma Broadcast) por zonas del teclado.

    - ``columnas``: bandas verticales de izquierda a derecha (con ``smooth``, degradado entre ellas).
    - ``filas``: bandas horizontales de arriba a abajo.
    - ``principal``: todo el teclado con el primer color.
    """
    if not colors:
        return {}
    if layout == "principal" or len(colors) == 1:
        return {k: colors[0] for k in KEY_NAMES}
    n = len(colors)
    out = {}
    for k, (x, y) in CENTERS.items():
        p = y if layout == "filas" else x
        if smooth:
            f = p * (n - 1)
            i = min(int(f), n - 2)
            out[k] = lerp(colors[i], colors[i + 1], f - i)
        else:
            out[k] = colors[min(int(p * n), n - 1)]
    return out
