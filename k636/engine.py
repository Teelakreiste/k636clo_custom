"""Motor en vivo: mantiene el stream de frames (RAM del teclado, nunca la flash).

- Un único hilo es dueño del dispositivo USB.
- Compone el frame en cada tick: una fuente externa reciente (Chroma u OpenRGB) tiene
  prioridad; si deja de llegar, vuelve al efecto local.
- Reconexión automática: si desconectas el teclado o la PC sale de suspensión, espera a que
  vuelva a aparecer, vuelve a comprobar la firma y sigue.
- Seguridad: si el dispositivo **está conectado** pero falla varias veces seguidas, o la firma
  no es la del K636, se detiene (estado ``FALLO``) y no reintenta hasta que se pida.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable

import hid

from .driver import PID, VID, DeviceNotFound, K636, ProtocolError, SignatureError
from .effects import Effect, Frame, Off, scale

log = logging.getLogger(__name__)


class State(str, Enum):
    DETENIDO = "detenido"
    BUSCANDO = "buscando teclado"
    CONECTADO = "conectado"
    FALLO = "fallo"


@dataclass
class Status:
    state: State
    message: str = ""
    source: str = ""            # "efecto", o el nombre de la fuente externa activa
    fps: float = 0.0
    frames: int = 0


class LiveEngine:
    def __init__(
        self,
        fps: float = 30.0,
        brightness: float = 1.0,
        external_timeout: float = 2.0,
        max_failures: int = 3,
        device_factory: Callable[[], K636] = K636,
        is_present: Callable[[], bool] | None = None,
        on_status: Callable[[Status], None] | None = None,
        on_frame: Callable[[Frame], None] | None = None,
        preview_fps: float = 15.0,
        idle_fps: float = 0.0,
        hot_hold: float = 1.0,
    ):
        """``idle_fps`` > 0 activa el ahorro: si el frame no cambia durante ``hot_hold`` segundos,
        se reenvía solo a ``idle_fps``; cualquier cambio vuelve a ``fps`` en el siguiente tick y
        se mantiene ahí al menos ``hot_hold`` segundos (un frame suelto no siempre se ve)."""
        self.fps = fps
        self.idle_fps = idle_fps
        self.hot_hold = hot_hold
        self.brightness = brightness
        self.external_timeout = external_timeout
        self.max_failures = max_failures
        self._factory = device_factory
        self._is_present = is_present or (lambda: bool(hid.enumerate(VID, PID)))
        self._on_status = on_status
        self._on_frame = on_frame
        self._preview_dt = 1.0 / preview_fps if preview_fps > 0 else 0.0

        self._lock = threading.Lock()
        self._effect: Effect = Off()
        self._effect_t0 = time.monotonic()
        self._external: dict[str, tuple[float, Frame, int, float | None, bool]] = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._status = Status(State.DETENIDO)
        self._frames = 0
        self._last_frame: Frame = {}

    # ------------------------------------------------------------------ API pública
    @property
    def status(self) -> Status:
        return self._status

    @property
    def effect(self) -> Effect:
        return self._effect

    @effect.setter
    def effect(self, effect: Effect):
        with self._lock:
            self._effect = effect
            self._effect_t0 = time.monotonic()

    def push_external(self, source: str, frame: Frame, priority: int = 0, ttl: float | None = -1.0,
                      transparent_black: bool = False):
        """Frame de una fuente externa (Chroma, OpenRGB, Prismatik).

        ``ttl``: segundos de validez sin nuevos frames (-1 = ``external_timeout``, None = hasta
        ``clear_external``). Las fuentes válidas se apilan por ``priority`` (a igualdad, la más
        reciente arriba). Una fuente opaca tapa todo lo de abajo; con ``transparent_black`` sus
        teclas en negro dejan ver la capa inferior (como *Transparent Black* de Artemis).
        """
        ttl = self.external_timeout if ttl is not None and ttl < 0 else ttl
        with self._lock:
            self._external[source] = (time.monotonic(), dict(frame), priority, ttl, transparent_black)

    def clear_external(self, source: str):
        with self._lock:
            self._external.pop(source, None)

    @property
    def last_frame(self) -> Frame:
        return self._last_frame

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="k636-live", daemon=True)
        self._thread.start()

    def stop(self, blank: bool = False, timeout: float = 3.0):
        """Detiene el stream. ``blank=True`` apaga las teclas antes de soltar el teclado."""
        self._blank_on_stop = blank
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)
        self._thread = None

    def retry(self):
        """Sale del estado FALLO (por ejemplo, después de reconectar el teclado)."""
        if self._status.state == State.FALLO:
            self.stop()
            self.start()

    # ------------------------------------------------------------------ hilo
    def _set_status(self, state: State, message: str = "", source: str = "", fps: float = 0.0):
        prev = self._status
        if state != prev.state or message != prev.message or source != prev.source:
            log.info("estado: %s%s%s", state.value, f" · {message}" if message else "",
                     f" · fuente: {source}" if source else "")
        self._status = Status(state, message, source, fps, self._frames)
        if self._on_status:
            try:
                self._on_status(self._status)
            except Exception:  # la interfaz no debe tumbar el motor
                log.exception("on_status")

    def _compose(self, now: float) -> tuple[Frame, str]:
        with self._lock:
            layers = sorted(((prio, t, src, f, tb) for src, (t, f, prio, ttl, tb) in self._external.items()
                             if ttl is None or now - t <= ttl), key=lambda x: (x[0], x[1]))
            effect, t0 = self._effect, self._effect_t0
        # Desde la capa opaca más alta hacia arriba; si no hay ninguna opaca, la base es el efecto.
        start = max((i for i, layer in enumerate(layers) if not layer[4]), default=-1)
        if start >= 0:
            frame, source = dict(layers[start][3]), layers[start][2]
        else:
            frame, source = effect.render(now - t0), "efecto"
        for _, _, src, f, _ in layers[start + 1:]:
            lit = {k: c for k, c in f.items() if any(c)}
            if lit:
                frame.update(lit)                      # frame ya es una copia propia
                source = src if len(lit) >= len(frame) // 2 else f"{source}+{src}"
        return frame, source

    def _sleep(self, seconds: float) -> bool:
        """Espera interrumpible. Devuelve True si hay que salir."""
        self._wake.wait(max(0.0, seconds))
        self._wake.clear()
        return self._stop.is_set()

    def _run(self):
        self._blank_on_stop = getattr(self, "_blank_on_stop", False)
        failures = 0
        kb: K636 | None = None
        backoff = 1.0
        try:
            while not self._stop.is_set():
                # --- conexión
                if kb is None:
                    if not self._is_present():
                        self._set_status(State.BUSCANDO, "Conecta el teclado por USB")
                        if self._sleep(1.0):
                            break
                        continue
                    try:
                        kb = self._factory()
                        kb.open()
                        kb.identify()
                        self._set_status(State.CONECTADO, "Teclado listo")
                        backoff = 1.0
                    except SignatureError as e:
                        self._close(kb)
                        kb = None
                        self._set_status(State.FALLO, f"No es el K636 esperado: {e}")
                        return
                    except DeviceNotFound as e:
                        self._close(kb)
                        kb = None
                        self._set_status(State.BUSCANDO, str(e))
                        if self._sleep(1.0):
                            break
                        continue
                    except (ProtocolError, OSError) as e:
                        self._close(kb)
                        kb = None
                        if self._fail(failures := failures + 1, e):
                            return
                        if self._sleep(backoff):
                            break
                        backoff = min(backoff * 2, 10.0)
                        continue

                # --- stream
                period = 1.0 / max(1.0, min(self.fps, 60.0))
                t_next = time.monotonic()
                t_stat, n_stat, t_prev = t_next, 0, 0.0
                ok_since = time.monotonic()
                last_sent: Frame | None = None         # tras (re)conectar, el primer frame siempre sale
                t_sent = hot_until = 0.0
                try:
                    while not self._stop.is_set():
                        now = time.monotonic()
                        frame, source = self._compose(now)
                        frame = scale(frame, self.brightness)
                        if frame != last_sent:
                            hot_until = now + self.hot_hold
                        idle = self.idle_fps > 0 and now >= hot_until
                        if not idle or now - t_sent >= 1.0 / self.idle_fps:
                            kb.live_frame(frame)
                            last_sent, t_sent = frame, now
                            self._frames += 1
                            n_stat += 1
                        self._last_frame = frame
                        if failures and now - ok_since > 10:
                            failures = 0
                        if self._on_frame and now - t_prev >= self._preview_dt:
                            t_prev = now
                            try:
                                self._on_frame(frame)
                            except Exception:
                                log.exception("on_frame")
                        if now - t_stat >= 1.0:
                            self._set_status(State.CONECTADO, "En reposo" if idle else "Transmitiendo",
                                             source, n_stat / (now - t_stat))
                            t_stat, n_stat = now, 0
                        period = 1.0 / max(1.0, min(self.fps, 60.0))
                        t_next += period
                        if t_next < now - period:      # nos atrasamos (p. ej. suspensión): resincronizar
                            t_next = now + period
                        if self._sleep(t_next - time.monotonic()):
                            break
                except (ProtocolError, OSError) as e:
                    self._close(kb)
                    kb = None
                    # Al desconectar, Windows tarda un poco en retirar el dispositivo de la lista:
                    # esperar antes de decidir si fue una desconexión o un error real.
                    if self._sleep(0.5):
                        break
                    if not self._is_present():
                        self._set_status(State.BUSCANDO, "Teclado desconectado")
                        continue
                    if self._fail(failures := failures + 1, e):
                        return
                    if self._sleep(backoff):
                        break
                    backoff = min(backoff * 2, 10.0)
        finally:
            if kb is not None:
                if self._blank_on_stop:
                    try:
                        for _ in range(5):
                            kb.live_frame({})
                            time.sleep(0.036)
                    except Exception:
                        pass
                self._close(kb)
            if self._status.state != State.FALLO:
                self._set_status(State.DETENIDO)

    def _fail(self, failures: int, error: Exception) -> bool:
        log.warning("fallo %d/%d: %s", failures, self.max_failures, error)
        if failures >= self.max_failures:
            self._set_status(State.FALLO, f"Se detuvo tras {failures} errores seguidos: {error}. "
                                          "Desconecta y reconecta el teclado y pulsa Reintentar.")
            return True
        self._set_status(State.BUSCANDO, f"Error ({failures}/{self.max_failures}): {error}")
        return False

    @staticmethod
    def _close(kb: K636 | None):
        if kb is not None:
            try:
                kb.close()
            except Exception:
                pass
