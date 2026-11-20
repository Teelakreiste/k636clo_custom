"""Servidor del protocolo SDK de OpenRGB que expone el K636 como un dispositivo.

Cualquier cliente del SDK de OpenRGB (Artemis RGB, openrgb-python, OpenRGB.NET, etc.) puede
verlo y mandarle colores. Los colores van al motor en vivo (``LiveEngine.push_external``), es
decir, a la RAM del teclado: **ningún cliente puede escribir en la flash**. Solo se expone el
modo "Direct".

Escucha por defecto únicamente en 127.0.0.1:6742. Protocolo: hasta la versión 4, negociada con
cada cliente (``min(cliente, servidor)``).
"""
from __future__ import annotations

import logging
import socket
import struct
import threading
from typing import Callable

from . import __version__
from .effects import Frame
from .keymap import KEYS

log = logging.getLogger(__name__)

SERVER_PROTOCOL = 4
DEFAULT_PORT = 6742
MAGIC = b"ORGB"
HEADER = struct.Struct("<4sIII")
MAX_PACKET = 1 << 20

# Tipos de paquete
REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
REQUEST_PROTOCOL_VERSION = 40
SET_CLIENT_NAME = 50
REQUEST_PROFILE_LIST = 150
REQUEST_PLUGIN_LIST = 200
RESIZEZONE = 1000
UPDATELEDS = 1050
UPDATEZONELEDS = 1051
UPDATESINGLELED = 1052
SETCUSTOMMODE = 1100
UPDATEMODE = 1101
SAVEMODE = 1102

DEVICE_TYPE_KEYBOARD = 5
ZONE_MATRIX = 2
MODE_FLAG_HAS_PER_LED_COLOR = 1 << 5
COLOR_MODE_PER_LED = 1

# Nombres estándar de OpenRGB, para que clientes como Artemis reconozcan cada tecla.
OPENRGB_NAMES = {
    "Esc": "Escape", "PrtSc": "Print Screen", "Num-": "Number Pad -", "Num+": "Number Pad +",
    "Backspace": "Backspace", "NumLock": "Num Lock", "Num /": "Number Pad /", "Num*": "Number Pad *",
    "Tab": "Tab", "\\": "\\ (ANSI)", "CapsLock": "Caps Lock", "Enter": "Enter",
    "LShift": "Left Shift", "RShift": "Right Shift", "Up": "Up Arrow", "Down": "Down Arrow",
    "Left": "Left Arrow", "Right": "Right Arrow", "LCtrl": "Left Control", "RCtrl": "Right Control",
    "LWin": "Left Windows", "LAlt": "Left Alt", "RAlt": "Right Alt", "Space": "Space",
    "Fn": "Right Fn", "Num .": "Number Pad .",
    **{f"Num{i}": f"Number Pad {i}" for i in range(10)},
}

# Orden fijo de LEDs: por fila y columna físicas (packet_slot).
LED_KEYS = sorted(KEYS, key=lambda k: KEYS[k][0])
MATRIX_H, MATRIX_W = 6, 21


def led_name(key: str) -> str:
    return "Key: " + OPENRGB_NAMES.get(key, key)


# --------------------------------------------------------------------------- serialización
def _string(s: str) -> bytes:
    b = s.encode("ascii", "replace") + b"\x00"
    return struct.pack("<H", len(b)) + b


def controller_data(version: int, colors: dict[str, tuple[int, int, int]] | None = None) -> bytes:
    """Bloque REQUEST_CONTROLLER_DATA del K636 para la versión de protocolo dada."""
    colors = colors or {}
    body = struct.pack("<i", DEVICE_TYPE_KEYBOARD)
    body += _string("Redragon K636")
    if version >= 1:
        body += _string("Redragon")
    body += _string("Redragon K636 (driver k636, modo en vivo)")
    body += _string(__version__)
    body += _string("")
    body += _string("HID: 258A:0049")
    # Modos: solo "Direct"
    body += struct.pack("<Hi", 1, 0)
    body += _string("Direct")
    body += struct.pack("<iIII", 0, MODE_FLAG_HAS_PER_LED_COLOR, 0, 0)   # value, flags, speed min/max
    if version >= 3:
        body += struct.pack("<II", 0, 0)                                    # brightness min/max
    body += struct.pack("<III", 0, 0, 0)                                    # colors min/max, speed
    if version >= 3:
        body += struct.pack("<I", 0)                                        # brightness
    body += struct.pack("<IIH", 0, COLOR_MODE_PER_LED, 0)                   # direction, color_mode, colors
    # Zona matriz
    n = len(LED_KEYS)
    body += struct.pack("<H", 1)
    body += _string("Teclado")
    body += struct.pack("<iIII", ZONE_MATRIX, n, n, n)
    matrix = [0xFFFFFFFF] * (MATRIX_H * MATRIX_W)
    for idx, k in enumerate(LED_KEYS):
        matrix[KEYS[k][0]] = idx
    body += struct.pack("<H", (2 + len(matrix)) * 4)
    body += struct.pack(f"<II{len(matrix)}I", MATRIX_H, MATRIX_W, *matrix)
    if version >= 4:
        body += struct.pack("<H", 0)                                        # segmentos
    # LEDs
    body += struct.pack("<H", n)
    for idx, k in enumerate(LED_KEYS):
        body += _string(led_name(k)) + struct.pack("<I", idx)
    # Colores actuales
    body += struct.pack("<H", n)
    for k in LED_KEYS:
        r, g, b = colors.get(k, (0, 0, 0))
        body += struct.pack("<BBBx", r, g, b)
    return struct.pack("<I", len(body) + 4) + body


def parse_colors(data: bytes, offset: int, count: int) -> list[tuple[int, int, int]]:
    out = []
    for i in range(count):
        r, g, b, _ = struct.unpack_from("<BBBB", data, offset + i * 4)
        out.append((r, g, b))
    return out


# --------------------------------------------------------------------------- servidor
class OpenRGBServer:
    """Servidor TCP del SDK de OpenRGB.

    ``on_colors(frame)`` recibe un frame completo cada vez que un cliente actualiza LEDs.
    """

    def __init__(self, on_colors: Callable[[Frame], None], host: str = "127.0.0.1",
                 port: int = DEFAULT_PORT, on_clients: Callable[[list[str]], None] | None = None):
        self.host, self.port = host, port
        self._on_colors = on_colors
        self._on_clients = on_clients
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._clients: dict[socket.socket, str] = {}
        self._lock = threading.Lock()
        self._colors: dict[str, tuple[int, int, int]] = {}
        self._running = threading.Event()

    @property
    def clients(self) -> list[str]:
        with self._lock:
            return list(self._clients.values())

    def start(self):
        if self._running.is_set():
            return
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if hasattr(socket, "SO_EXCLUSIVEADDRUSE")
                     else socket.SO_REUSEADDR, 1)
        s.bind((self.host, self.port))       # OSError si el puerto está ocupado (p. ej. OpenRGB abierto)
        s.listen(8)
        s.settimeout(0.5)
        self._sock = s
        self.port = s.getsockname()[1]
        self._running.set()
        self._thread = threading.Thread(target=self._accept_loop, name="k636-openrgb", daemon=True)
        self._thread.start()
        log.info("servidor OpenRGB en %s:%d", self.host, self.port)

    def stop(self):
        self._running.clear()
        if self._sock:
            self._sock.close()
        with self._lock:
            for c in list(self._clients):
                try:
                    c.close()
                except OSError:
                    pass
            self._clients.clear()
        if self._thread:
            self._thread.join(2)
        self._notify_clients()

    def _notify_clients(self):
        if self._on_clients:
            try:
                self._on_clients(self.clients)
            except Exception:
                log.exception("on_clients")

    def _accept_loop(self):
        while self._running.is_set():
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self._lock:
                self._clients[conn] = f"{addr[0]}:{addr[1]}"
            self._notify_clients()
            threading.Thread(target=self._client_loop, args=(conn,), daemon=True).start()

    @staticmethod
    def _recv_exact(conn: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("cliente desconectado")
            buf += chunk
        return bytes(buf)

    def _send(self, conn: socket.socket, dev: int, pkt: int, data: bytes = b""):
        conn.sendall(HEADER.pack(MAGIC, dev, pkt, len(data)) + data)

    def _client_loop(self, conn: socket.socket):
        version = 0
        try:
            while self._running.is_set():
                magic, dev, pkt, size = HEADER.unpack(self._recv_exact(conn, HEADER.size))
                if magic != MAGIC or size > MAX_PACKET:
                    log.warning("paquete OpenRGB inválido; cierro la conexión")
                    break
                data = self._recv_exact(conn, size) if size else b""
                version = self._handle(conn, dev, pkt, data, version)
        except (ConnectionError, OSError, struct.error):
            pass
        finally:
            with self._lock:
                self._clients.pop(conn, None)
            try:
                conn.close()
            except OSError:
                pass
            self._notify_clients()

    def _handle(self, conn, dev: int, pkt: int, data: bytes, version: int) -> int:
        if pkt == REQUEST_PROTOCOL_VERSION:
            client = struct.unpack_from("<I", data)[0] if len(data) >= 4 else 0
            self._send(conn, 0, pkt, struct.pack("<I", SERVER_PROTOCOL))
            return min(client, SERVER_PROTOCOL)
        if pkt == SET_CLIENT_NAME:
            name = data.split(b"\x00", 1)[0].decode("utf-8", "replace")
            with self._lock:
                if conn in self._clients:
                    self._clients[conn] = f"{name} ({self._clients[conn]})"
            self._notify_clients()
        elif pkt == REQUEST_CONTROLLER_COUNT:
            self._send(conn, 0, pkt, struct.pack("<I", 1))
        elif pkt == REQUEST_CONTROLLER_DATA:
            v = min(struct.unpack_from("<I", data)[0], version) if len(data) >= 4 else 0
            if dev == 0:
                with self._lock:
                    colors = dict(self._colors)
                self._send(conn, 0, pkt, controller_data(v, colors))
        elif pkt in (REQUEST_PROFILE_LIST, REQUEST_PLUGIN_LIST):
            self._send(conn, 0, pkt, struct.pack("<IH", 6, 0))      # lista vacía
        elif dev != 0:
            pass                                                     # solo hay un dispositivo
        elif pkt == UPDATELEDS:
            n = struct.unpack_from("<H", data, 4)[0]
            self._apply({LED_KEYS[i]: c for i, c in enumerate(parse_colors(data, 6, min(n, len(LED_KEYS))))})
        elif pkt == UPDATEZONELEDS:
            zone, n = struct.unpack_from("<IH", data, 4)
            if zone == 0:
                self._apply({LED_KEYS[i]: c for i, c in enumerate(parse_colors(data, 10, min(n, len(LED_KEYS))))})
        elif pkt == UPDATESINGLELED:
            idx = struct.unpack_from("<i", data)[0]
            if 0 <= idx < len(LED_KEYS):
                self._apply({LED_KEYS[idx]: parse_colors(data, 4, 1)[0]})
        # SETCUSTOMMODE / UPDATEMODE / SAVEMODE / RESIZEZONE: no hay nada que cambiar (solo Direct,
        # nada se guarda en la flash).
        return version

    def _apply(self, changes: dict[str, tuple[int, int, int]]):
        with self._lock:
            self._colors.update(changes)
            frame = dict(self._colors)
        self._on_colors(frame)
