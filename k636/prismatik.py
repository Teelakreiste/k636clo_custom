"""Fuente Prismatik: el teclado sigue los colores que tu ambilight (Prismatik) ya calcula.

Usa la API de texto de Prismatik (``Lightpack API v1.4 - Prismatik API v2.2``), solo con comandos
de lectura: ``apikey``, ``getleds`` y ``getcolors``. Nunca hace ``lock`` ni ``setcolor``, así que
no interfiere con tu tira de LEDs. No hay una segunda captura de pantalla.

Requisito: en Prismatik → Experimental → activar el servidor API (por defecto 127.0.0.1:3636).
"""
from __future__ import annotations

import logging
import os
import re
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .effects import CENTERS, Frame

log = logging.getLogger(__name__)

DEFAULT_PORT = 3636
RGB = tuple[int, int, int]
Rect = tuple[int, int, int, int]                 # x, y, ancho, alto en píxeles de pantalla
Weights = dict[str, list[tuple[int, float]]]     # tecla -> [(índice de LED, peso)]

EDGE_BAND = 0.2        # LEDs a menos de esto del borde (en fracción de pantalla) cuentan como de ese borde
SIDE_REACH = 0.18      # hasta dónde llegan los LEDs laterales hacia el centro del teclado
SIDE_MAX = 0.75        # peso máximo de un lateral sobre la mezcla arriba/abajo


# --------------------------------------------------------------------------- configuración
@dataclass
class PrismatikConf:
    port: int = DEFAULT_PORT
    key: str = ""
    enabled: bool | None = None
    found: bool = False


def read_conf(path: Path | None = None) -> PrismatikConf:
    """Lee puerto, clave y si la API está activada desde ``~/Prismatik/main.conf``."""
    path = path or Path(os.environ.get("USERPROFILE", Path.home())) / "Prismatik" / "main.conf"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return PrismatikConf()
    if "[API]" not in text:
        return PrismatikConf(found=True)
    api = text.split("[API]", 1)[1].split("\n[", 1)[0]

    def val(name):
        m = re.search(rf"^{name}=(.*)$", api, re.M)
        return m.group(1).strip() if m else None

    port = val("Port")
    enabled = val("IsEnabled")
    return PrismatikConf(port=int(port) if port and port.isdigit() else DEFAULT_PORT, key=val("AuthKey") or "",
                         enabled=None if enabled is None else enabled.lower() == "true", found=True)


# --------------------------------------------------------------------------- protocolo
def parse_leds(line: str) -> list[Rect]:
    """``leds:0-x,y,w,h;1-...;`` → lista ordenada por índice."""
    if not line.startswith("leds:"):
        raise ValueError(f"respuesta inesperada a getleds: {line[:60]!r}")
    out = {}
    for part in line[5:].strip().strip(";").split(";"):
        if part:
            idx, vals = part.split("-", 1)
            out[int(idx)] = tuple(int(v) for v in vals.split(","))
    return [out[i] for i in sorted(out)]


def parse_colors(line: str) -> list[RGB]:
    """``colors:0-r,g,b;1-...;`` → lista ordenada por índice."""
    if not line.startswith("colors:"):
        raise ValueError(f"respuesta inesperada a getcolors: {line[:60]!r}")
    out = {}
    for part in line[7:].strip().strip(";").split(";"):
        if part:
            idx, vals = part.split("-", 1)
            r, g, b = (int(v) for v in vals.split(","))
            out[int(idx)] = (r, g, b)
    return [out[i] for i in sorted(out)]


# --------------------------------------------------------------------------- reparto en el teclado
def _edge_interp(points: list[tuple[float, int]], pos: float) -> list[tuple[int, float]]:
    """Interpolación lineal a lo largo de un borde. ``points``: [(posición 0..1, índice de LED)]."""
    if not points:
        return []
    points = sorted(points)
    if pos <= points[0][0]:
        return [(points[0][1], 1.0)]
    if pos >= points[-1][0]:
        return [(points[-1][1], 1.0)]
    for (p0, i0), (p1, i1) in zip(points, points[1:]):
        if p0 <= pos <= p1:
            f = 0.0 if p1 == p0 else (pos - p0) / (p1 - p0)
            return [(i0, 1 - f), (i1, f)]
    return [(points[-1][1], 1.0)]


def _mix(parts: list[tuple[list[tuple[int, float]], float]]) -> list[tuple[int, float]]:
    acc: dict[int, float] = {}
    for weights, factor in parts:
        for i, w in weights:
            acc[i] = acc.get(i, 0.0) + w * factor
    total = sum(acc.values())
    return [(i, w / total) for i, w in acc.items() if w > 1e-6] if total > 0 else []


def build_weights(leds: list[Rect], centers: dict[str, tuple[float, float]] = CENTERS) -> Weights:
    """Pesos de cada LED para cada tecla, a partir de la posición de los LEDs en pantalla.

    Fila de arriba del teclado ← LEDs de arriba; fila de abajo ← LEDs de abajo; en medio, mezcla
    gradual. Las teclas de los costados se mezclan además con los LEDs laterales.
    """
    if not leds:
        return {}
    x0 = min(x for x, _, _, _ in leds)
    y0 = min(y for _, y, _, _ in leds)
    x1 = max(x + w for x, _, w, _ in leds)
    y1 = max(y + h for _, y, _, h in leds)
    sw, sh = max(1, x1 - x0), max(1, y1 - y0)
    top, bottom, left, right = [], [], [], []
    for i, (x, y, w, h) in enumerate(leds):
        cx, cy = (x + w / 2 - x0) / sw, (y + h / 2 - y0) / sh
        d = {"top": cy, "bottom": 1 - cy, "left": cx, "right": 1 - cx}
        edge = min(d, key=d.get)
        if d[edge] > EDGE_BAND:
            continue                                   # LED en el interior: no se usa
        {"top": top, "bottom": bottom, "left": left, "right": right}[edge].append(
            (cx if edge in ("top", "bottom") else cy, i))
    weights: Weights = {}
    for key, (kx, ky) in centers.items():
        t, b = _edge_interp(top, kx), _edge_interp(bottom, kx)
        if t and b:
            vertical = _mix([(t, 1 - ky), (b, ky)])
        else:
            vertical = t or b
        side_pts, side_dist = (left, kx) if kx < 0.5 else (right, 1 - kx)
        side = _edge_interp(side_pts, ky)
        ws = SIDE_MAX * max(0.0, 1 - side_dist / SIDE_REACH) if side else 0.0
        if not vertical:
            vertical, ws = (side, 1.0) if side else (_edge_interp(left or right, ky), 1.0)
        weights[key] = _mix([(vertical, 1 - ws), (side, ws)]) if ws > 0 else vertical
    return weights


def apply_weights(weights: Weights, colors: list[RGB]) -> Frame:
    n = len(colors)
    out: Frame = {}
    for key, ws in weights.items():
        r = g = b = 0.0
        for i, w in ws:
            if i < n:
                c = colors[i]
                r += c[0] * w
                g += c[1] * w
                b += c[2] * w
        out[key] = (int(r + 0.5), int(g + 0.5), int(b + 0.5))
    return out


def enhance(frame: Frame, saturation: float = 1.0, gain: float = 1.0) -> Frame:
    """Realce para teclas: Prismatik da promedios de zona (oscuros y grisáceos).

    ``saturation`` aleja cada color del gris; ``gain`` multiplica el brillo. Ambos sin pasar de 255.
    """
    if saturation == 1.0 and gain == 1.0:
        return frame
    out: Frame = {}
    for key, (r, g, b) in frame.items():
        gray = (r + g + b) / 3
        r2, g2, b2 = ((gray + (c - gray) * saturation) * gain for c in (r, g, b))
        m = max(r2, g2, b2, 255.0)
        out[key] = tuple(max(0, min(255, int(c * 255 / m + 0.5))) for c in (r2, g2, b2))  # type: ignore[misc]
    return out


# --------------------------------------------------------------------------- cliente
class PrismatikAuthError(RuntimeError):
    pass


class PrismatikSource:
    """Hilo que consulta Prismatik y entrega frames del teclado con ``on_frame``.

    ``on_status(texto, ok)`` informa del estado (conectado, esperando a Prismatik, error de clave).
    Se reconecta solo si Prismatik se cierra o se reinicia.
    """

    def __init__(self, on_frame: Callable[[Frame], None], host: str = "127.0.0.1", port: int = DEFAULT_PORT,
                 key: str = "", fps: float = 30.0, on_status: Callable[[str, bool], None] | None = None,
                 timeout: float = 2.0, saturation: float = 1.0, gain: float = 1.0):
        self.host, self.port, self.key, self.fps = host, port, key, fps
        self.saturation, self.gain = saturation, gain           # se pueden cambiar en caliente
        self._on_frame = on_frame
        self._on_status = on_status
        self._timeout = timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None
        self.leds: list[Rect] = []

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="k636-prismatik", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread:
            self._thread.join(3)
        self._thread = None

    def _status(self, text: str, ok: bool):
        if self._on_status:
            try:
                self._on_status(text, ok)
            except Exception:
                log.exception("on_status")

    def _run(self):
        backoff = 1.0
        last_msg = None
        while not self._stop.is_set():
            try:
                self._session()
                backoff = 1.0
            except PrismatikAuthError as e:
                msg = str(e)
                if msg != last_msg:
                    log.warning("Prismatik: %s", msg)
                self._status(msg, False)
                last_msg = msg
                self._stop.wait(5.0)
            except (OSError, ValueError, ConnectionError) as e:
                msg = "Esperando a Prismatik (¿abierto y con la API activada?)"
                if msg != last_msg:
                    log.info("Prismatik no disponible: %s", e)
                self._status(msg, False)
                last_msg = msg
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 10.0)
            finally:
                if self._sock:
                    try:
                        self._sock.close()
                    except OSError:
                        pass
                    self._sock = None

    def _session(self):
        sock = socket.create_connection((self.host, self.port), timeout=self._timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock = sock
        f = sock.makefile("rwb")

        def cmd(text: str) -> str:
            f.write((text + "\n").encode())
            f.flush()
            line = f.readline()
            if not line:
                raise ConnectionError("Prismatik cerró la conexión")
            reply = line.decode("utf-8", "replace").strip()
            if reply.startswith("authorization required"):
                raise PrismatikAuthError("Prismatik pide clave de API: revisa la clave")
            return reply

        greeting = f.readline().decode("utf-8", "replace")
        if "Prismatik" not in greeting and "Lightpack" not in greeting:
            raise ValueError(f"no parece Prismatik: {greeting[:60]!r}")
        if self.key:
            if cmd("apikey:" + self.key) != "ok":
                raise PrismatikAuthError("Clave de API de Prismatik incorrecta")
        leds = parse_leds(cmd("getleds"))
        weights = build_weights(leds)
        self.leds = leds
        log.info("Prismatik conectado: %d LEDs", len(leds))
        self._status(f"Conectado: {len(leds)} LEDs", True)
        period = 1.0 / max(1.0, self.fps)
        t_next = time.monotonic()
        while not self._stop.is_set():
            colors = parse_colors(cmd("getcolors"))
            if len(colors) != len(leds):           # cambiaste de perfil en Prismatik
                leds = parse_leds(cmd("getleds"))
                weights = build_weights(leds)
                self.leds = leds
                self._status(f"Conectado: {len(leds)} LEDs", True)
                continue
            self._on_frame(enhance(apply_weights(weights, colors), self.saturation, self.gain))
            t_next += period
            delay = t_next - time.monotonic()
            if delay < -period:
                t_next = time.monotonic()
            elif self._stop.wait(max(0.0, delay)):
                break
