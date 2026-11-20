"""Driver del Redragon K636 (258A:0049) por HID feature reports.

Solo envía paquetes con la forma exacta vista en las capturas del software oficial
(ver PROTOCOLO.md). Cualquier otra cosa lanza ProtocolError antes de tocar el USB.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import hid

from .keymap import KEYS, NUM_SLOTS

VID, PID = 0x258A, 0x0049
DATA = Path(__file__).resolve().parent / "data"

# --- Paquetes y constantes capturados --------------------------------------------------
CMD_IDENTIFY = bytes([0x05, 0x05, 0x81, 0x00, 0x00, 0x00])
IDENTIFY_REPLY = bytes([0x05, 0x01, 0x02, 0x00, 0x00, 0x00, 0x01, 0x5D])
CMD_READ_CONFIG = bytes([0x05, 0x83, 0xB6, 0x00, 0x00, 0x00])

HDR_CONFIG_READ = bytes([0x06, 0x83, 0xB6])
HDR_CONFIG_WRITE = bytes([0x06, 0x03, 0xB6])
HDR_FRAME_BC = bytes([0x06, 0x09, 0xBC, 0x00, 0x40, 0x00, 0x00, 0x00])
HDR_FRAME_C0 = bytes([0x06, 0x09, 0xC0, 0x00, 0x40, 0x00, 0x00, 0x00])
HDR_LIVE = bytes([0x08, 0x0A, 0x7A, 0x01])

CONFIG_LEN = 262
BIG_LEN = 1032
LIVE_LEN = 382
MARKERS = (0x0E, 0x4E, 0x89)            # offsets de los "5a a5"
OFF_PERKEY, OFF_MODE = 0x14, 0x15
MODE_OFF, MODE_SELF_DEFINE = 0, 21
EFFECTS = {
    0: "OFF", 1: "Fixed_on", 2: "Respire", 3: "Rainbow", 4: "Flash_away", 5: "Raindrops",
    6: "Rainbow_wheel", 7: "Ripples_shining", 8: "Stars_twinkle", 9: "Shadow_disappear",
    10: "Retro_snake", 11: "Neon_stream", 12: "Reaction", 13: "Sine_wave",
    14: "Retinue_scanning", 15: "Rotating_windmill", 16: "Colorful_waterfall",
    17: "Blossoming", 18: "Rotating_storm", 19: "Collision", 20: "Perfect",
    21: "Self-define",
}
COLOR_RANDOM = 7

FRAME_BC_TEMPLATE = (DATA / "frame_bc_negro.bin").read_bytes()
FRAME_C0 = (DATA / "frame_c0.bin").read_bytes()
assert len(FRAME_BC_TEMPLATE) == BIG_LEN and FRAME_BC_TEMPLATE[:8] == HDR_FRAME_BC
assert not any(FRAME_BC_TEMPLATE[8:386])
assert len(FRAME_C0) == BIG_LEN and FRAME_C0[:8] == HDR_FRAME_C0

EXPECTED_FEATURES = {0x05: 5, 0x06: 1031, 0x08: 381}   # tamaños del descriptor (sin ID)
STATE_FILE = Path(os.environ.get("APPDATA", Path.home())) / "k636" / "perkey.json"


class ProtocolError(RuntimeError):
    """Paquete fuera de la lista blanca, respuesta inesperada o fallo de USB."""


class DeviceNotFound(ProtocolError):
    """El teclado no está conectado (o faltan sus colecciones HID)."""


class SignatureError(ProtocolError):
    """El dispositivo no es el K636 capturado: nunca reintentar ni escribir."""


def effect_pair_offsets(effect: int) -> tuple[int, int]:
    if not 1 <= effect <= 20:
        raise ProtocolError(f"el efecto {effect} no tiene byte de color/velocidad/brillo")
    return 0x24 + 2 * effect, 0x25 + 2 * effect


def allowed_config_offsets() -> set[int]:
    s = {OFF_PERKEY, OFF_MODE}
    for n in range(1, 21):
        s.update(effect_pair_offsets(n))
    return s


def _feature_reports(desc: list[int]) -> dict[int, int]:
    """report_id -> bytes de los FEATURE declarados en un report descriptor."""
    i, rid, rsize, rcount, out = 0, 0, 0, 0, {}
    while i < len(desc):
        b = desc[i]
        size = (0, 1, 2, 4)[b & 3]
        typ, tag = (b >> 2) & 3, b >> 4
        val = int.from_bytes(bytes(desc[i + 1:i + 1 + size]), "little")
        i += 1 + size
        if typ == 1:
            if tag == 7: rsize = val
            elif tag == 9: rcount = val
            elif tag == 8: rid = val
        elif typ == 0 and tag == 11:
            out[rid] = out.get(rid, 0) + rsize * rcount // 8
    return out


def _check_rgb(rgb) -> tuple[int, int, int]:
    r, g, b = (int(x) for x in rgb)
    for v in (r, g, b):
        if not 0 <= v <= 255:
            raise ValueError(f"componente de color fuera de rango: {rgb}")
    return r, g, b


def parse_color(text: str) -> tuple[int, int, int]:
    t = text.strip().lstrip("#")
    if len(t) != 6:
        raise ValueError(f"color inválido {text!r}, usa RRGGBB")
    return int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)


class K636:
    """Controlador del teclado. Usar como context manager.

    dry_run=True: no abre el USB; imprime los paquetes que mandaría.
    """

    def __init__(self, dry_run: bool = False, verbose: bool = False):
        self.dry_run = dry_run
        self.verbose = verbose or dry_run
        self._dev: dict[int, hid.device] = {}
        self._broken = False
        self._identified = False
        self.live_order = "RGB"          # orden de canales del frame en vivo (por confirmar)
        self._perkey = self._load_state()

    # ---------------------------------------------------------------- apertura
    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    def open(self):
        if self.dry_run:
            return
        found: dict[int, hid.device] = {}
        try:
            for d in hid.enumerate(VID, PID):
                if d["interface_number"] != 1 or d["usage_page"] != 0xFF00:
                    continue
                h = hid.device()
                try:
                    h.open_path(d["path"])
                    feats = _feature_reports(h.get_report_descriptor())
                except OSError as e:
                    h.close()
                    raise DeviceNotFound(f"no se pudo abrir el teclado: {e}") from e
                rid = next((r for r in feats if r in EXPECTED_FEATURES), None)
                if rid is None or rid in found:
                    h.close()
                    continue
                if feats[rid] != EXPECTED_FEATURES[rid]:
                    h.close()
                    raise SignatureError(f"report 0x{rid:02X} declara {feats[rid]} bytes, se esperaban "
                                         f"{EXPECTED_FEATURES[rid]}: este no es el firmware capturado")
                found[rid] = h
            missing = set(EXPECTED_FEATURES) - set(found)
            if missing:
                raise DeviceNotFound(f"no se encontraron las colecciones HID de los reports {sorted(missing)}")
        except BaseException:
            for h in found.values():
                h.close()
            raise
        self._dev = found

    def close(self):
        for h in self._dev.values():
            try:
                h.close()
            except Exception:
                pass
        self._dev = {}

    # ---------------------------------------------------------------- transporte
    def _validate_out(self, pkt: bytes):
        """Lista blanca: única puerta de salida hacia el teclado."""
        if pkt in (CMD_IDENTIFY, CMD_READ_CONFIG):
            return
        if len(pkt) == LIVE_LEN and pkt[:4] == HDR_LIVE:
            return
        if len(pkt) == BIG_LEN and pkt == FRAME_C0:
            return
        if len(pkt) == BIG_LEN and pkt[:8] == HDR_FRAME_BC:
            if pkt[386:] != FRAME_BC_TEMPLATE[386:]:
                raise ProtocolError("frame bc con cola distinta a la capturada")
            return
        if len(pkt) == BIG_LEN and pkt[:3] == HDR_CONFIG_WRITE:
            if any(pkt[CONFIG_LEN:]):
                raise ProtocolError("config con bytes después de 262")
            for m in MARKERS:
                if pkt[m:m + 2] != b"\x5a\xa5":
                    raise ProtocolError(f"marcador 5a a5 ausente en 0x{m:02x}")
            return
        raise ProtocolError(f"paquete no permitido: {pkt[:8].hex(' ')} (len {len(pkt)})")

    def _send(self, pkt: bytes, pause: float = 0.02):
        if self._broken:
            raise ProtocolError("hubo un error antes; desconecta y vuelve a conectar antes de seguir")
        pkt = bytes(pkt)
        self._validate_out(pkt)
        if self.verbose:
            print(f"  SET 0x{pkt[0]:02X} [{len(pkt)}] {pkt[:16].hex(' ')}{' ...' if len(pkt) > 16 else ''}")
        if self.dry_run:
            return
        try:
            n = self._dev[pkt[0]].send_feature_report(pkt)
        except Exception as e:
            self._broken = True
            raise ProtocolError(f"fallo al enviar report 0x{pkt[0]:02X}: {e}") from e
        if n < 0:
            self._broken = True
            raise ProtocolError(f"el teclado rechazó el report 0x{pkt[0]:02X} ({n})")
        time.sleep(pause)

    def _get(self, rid: int, length: int) -> bytes:
        if self.dry_run:
            raise ProtocolError("dry-run: no se puede leer del teclado")
        try:
            data = bytes(self._dev[rid].get_feature_report(rid, length))
        except Exception as e:
            self._broken = True
            raise ProtocolError(f"fallo al leer report 0x{rid:02X}: {e}") from e
        if self.verbose:
            print(f"  GET 0x{rid:02X} [{len(data)}] {data[:16].hex(' ')}{' ...' if len(data) > 16 else ''}")
        return data

    # ---------------------------------------------------------------- lectura
    def identify(self) -> bytes:
        """Comando que el software oficial manda al arrancar. Exige la firma capturada."""
        self._send(CMD_IDENTIFY)
        if self.dry_run:
            self._identified = True
            return IDENTIFY_REPLY
        reply = self._get(0x05, 8)
        if reply[:len(IDENTIFY_REPLY)] != IDENTIFY_REPLY:
            self._broken = True
            raise SignatureError(f"firma inesperada {reply.hex(' ')}; esperada {IDENTIFY_REPLY.hex(' ')}")
        self._identified = True
        return reply

    def read_config(self) -> bytearray:
        if not self._identified:
            self.identify()
        if self.dry_run:
            return bytearray((DATA / "config_ejemplo_lectura.bin").read_bytes())
        self._send(CMD_READ_CONFIG)
        data = self._get(0x06, BIG_LEN)
        cfg = bytearray(data[:CONFIG_LEN])
        if len(cfg) != CONFIG_LEN or cfg[:3] != HDR_CONFIG_READ:
            self._broken = True
            raise ProtocolError(f"lectura de config inesperada: {data[:8].hex(' ')} (len {len(data)})")
        for m in MARKERS:
            if cfg[m:m + 2] != b"\x5a\xa5":
                self._broken = True
                raise ProtocolError(f"config sin marcador 5a a5 en 0x{m:02x}: disposición desconocida")
        return cfg

    def get_state(self) -> dict:
        cfg = self.read_config()
        mode = cfg[OFF_MODE]
        st = {"mode": mode, "mode_name": EFFECTS.get(mode, "?"), "perkey_flag": cfg[OFF_PERKEY]}
        if 1 <= mode <= 20:
            c, p = effect_pair_offsets(mode)
            st.update(color=cfg[c], speed=cfg[p] >> 4, brightness=cfg[p] & 0x0F)
        return st

    # ---------------------------------------------------------------- config
    def _write_config(self, changes: dict[int, int], cfg: bytearray | None = None):
        if cfg is None:
            cfg = self.read_config()
        allowed = allowed_config_offsets()
        for off, val in changes.items():
            if off not in allowed:
                raise ProtocolError(f"offset de config 0x{off:02x} no permitido")
            if not 0 <= val <= 255:
                raise ProtocolError(f"valor {val} inválido")
        new = bytearray(cfg)
        for off, val in changes.items():
            new[off] = val
        if self.verbose:
            diff = [(hex(i), cfg[i], new[i]) for i in range(CONFIG_LEN) if cfg[i] != new[i]]
            print(f"  cambios de config: {diff or 'ninguno'}")
        pkt = bytearray(BIG_LEN)
        pkt[:CONFIG_LEN] = new
        pkt[1] = 0x03
        self._send(pkt, pause=0.06)

    def set_effect(self, effect: int, color: int | None = None):
        """effect 0 = OFF, 1..20 efectos de hardware, 21 = Self-define (colores por tecla).

        color: 0..6 entrada de la paleta del efecto, 7 aleatorio (None = no cambiar).
        """
        if effect not in EFFECTS:
            raise ValueError(f"efecto {effect} desconocido")
        ch = {OFF_MODE: effect, OFF_PERKEY: 1 if effect == MODE_SELF_DEFINE else 0}
        if color is not None:
            if not 0 <= color <= 7:
                raise ValueError("color debe ser 0..7")
            ch[effect_pair_offsets(effect)[0]] = color
        self._write_config(ch)

    def _set_speed_brightness(self, speed=None, brightness=None):
        cfg = self.read_config()
        mode = cfg[OFF_MODE]
        _, p = effect_pair_offsets(mode)   # error si el modo actual no tiene brillo/velocidad
        sp, br = cfg[p] >> 4, cfg[p] & 0x0F
        if speed is not None:
            if not 1 <= speed <= 4:
                raise ValueError("velocidad 1..4")
            sp = speed
        if brightness is not None:
            if not 0 <= brightness <= 4:
                raise ValueError("brillo 0..4")
            br = brightness
        self._write_config({p: (sp << 4) | br}, cfg)

    def set_brightness(self, level: int):
        """Brillo 0..4 del efecto de hardware activo."""
        self._set_speed_brightness(brightness=level)

    def set_speed(self, level: int):
        """Velocidad 1..4 del efecto de hardware activo."""
        self._set_speed_brightness(speed=level)

    # ---------------------------------------------------------------- por tecla (persistente)
    @staticmethod
    def _load_state() -> dict[str, tuple[int, int, int]]:
        try:
            return {k: tuple(v) for k, v in json.loads(STATE_FILE.read_text()).items() if k in KEYS}
        except Exception:
            return {}

    def _save_state(self):
        if self.dry_run:
            return
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(self._perkey, indent=1))

    def set_all_colors(self, colors: dict[str, tuple[int, int, int]], replace: bool = True):
        """Guarda en el teclado (persistente) los colores por tecla y activa Self-define.

        colors: {"Esc": (255, 0, 0), ...}. replace=True apaga las teclas no incluidas.
        Escribe en la flash: no usar para animaciones (para eso, live_*).
        """
        for k in colors:
            if k not in KEYS:
                raise ValueError(f"tecla desconocida {k!r}")
        state = {} if replace else dict(self._perkey)
        state.update({k: _check_rgb(v) for k, v in colors.items()})
        pkt = bytearray(FRAME_BC_TEMPLATE)
        for name, (r, g, b) in state.items():
            slot = KEYS[name][0]
            pkt[8 + slot], pkt[134 + slot], pkt[260 + slot] = r, g, b
        cfg = self.read_config()                     # igual que el software oficial
        self._send(pkt, pause=0.06)
        self._send(FRAME_C0, pause=0.06)
        changes = {}
        if cfg[OFF_MODE] != MODE_SELF_DEFINE:
            changes[OFF_MODE] = MODE_SELF_DEFINE
        if cfg[OFF_PERKEY] != 1:
            changes[OFF_PERKEY] = 1
        self._write_config(changes, cfg)
        self._perkey = {k: v for k, v in state.items() if any(v)}
        self._save_state()

    def set_key_color(self, key: str, rgb):
        """Cambia una tecla conservando las demás (según el último estado guardado por este driver)."""
        self.set_all_colors({key: rgb}, replace=False)

    # ---------------------------------------------------------------- en vivo (RAM)
    def live_frame(self, colors: dict[str, tuple[int, int, int]]):
        """Frame en vivo (modo música): no toca la configuración. Teclas ausentes = negro."""
        pkt = bytearray(LIVE_LEN)
        pkt[:4] = HDR_LIVE
        idx = {c: i for i, c in enumerate(self.live_order)}
        for name, rgb in colors.items():
            if name not in KEYS:
                raise ValueError(f"tecla desconocida {name!r}")
            r, g, b = _check_rgb(rgb)
            base = 4 + KEYS[name][1] * 3
            for ch, v in zip("RGB", (r, g, b)):
                pkt[base + idx[ch]] = v
        self._send(pkt, pause=0)

    def live_slots(self, slot_rgb: list[tuple[int, int, int]]):
        """Frame en vivo crudo: lista de 126 colores indexados por cfg_slot."""
        if len(slot_rgb) != NUM_SLOTS:
            raise ValueError("se necesitan 126 colores")
        pkt = bytearray(LIVE_LEN)
        pkt[:4] = HDR_LIVE
        idx = {c: i for i, c in enumerate(self.live_order)}
        for s, rgb in enumerate(slot_rgb):
            for ch, v in zip("RGB", _check_rgb(rgb)):
                pkt[4 + s * 3 + idx[ch]] = v
        self._send(pkt, pause=0)
