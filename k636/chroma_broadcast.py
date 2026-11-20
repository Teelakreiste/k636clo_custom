"""Fuente Razer Chroma Broadcast (RzChromaBroadcastAPI64.dll, instalada con Razer Synapse).

La Broadcast API entrega **5 colores** (CL1..CL5, como Chroma Link), no la matriz por tecla.
Se reparten por zonas con ``effects.distribute``.

Requisitos:
- Razer Synapse con el módulo Chroma Connect y la emisión (Broadcast) activada.
- **Un App ID propio emitido por Razer** (programa de socios de Chroma Connect). Este proyecto no
  incluye ninguno y no usa los App ID de otras empresas.

API (cabeceras públicas del SDK de Chroma Broadcast):
    RZRESULT Init(GUID app_id)
    RZRESULT RegisterEventNotification(RZRESULT (*cb)(BYTE type, void* data))
    RZRESULT UnRegisterEventNotification()
    RZRESULT UnInit()
    type 1 (EFFECT): data -> struct { RZCOLOR CL1..CL5; BOOL IsAppSpecific; }  (pack 1)
    type 2 (STATUS): data = 1 (LIVE) o 2 (NOT_LIVE), pasado como valor
    RZCOLOR: byte 0 = rojo, 1 = verde, 2 = azul
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import uuid
from typing import Callable

log = logging.getLogger(__name__)

BROADCAST_EFFECT = 1
BROADCAST_STATUS = 2
LIVE, NOT_LIVE = 1, 2

RZRESULT_MESSAGES = {   # RzErrors.h
    -1: "inválido",
    0: "correcto",
    5: "acceso denegado (App ID no válido)",
    12: "App ID desconocido",
    87: "parámetro inválido",
    1062: "servicio de Razer no activo",
    1167: "dispositivo no conectado",
    1168: "módulo Chroma Broadcast no instalado",
    1247: "ya inicializado",
    4309: "recurso deshabilitado (App ID de prueba sin configurar)",
    4319: "dispositivo no disponible",
    5023: "estado no válido",
}


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_string(cls, text: str) -> "GUID":
        u = uuid.UUID(text.strip().strip("{}"))
        f = u.fields
        g = cls(f[0], f[1], f[2])
        g.Data4[:] = u.bytes[8:]
        return g


class CHROMA_BROADCAST_EFFECT(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("CL1", ctypes.c_uint32), ("CL2", ctypes.c_uint32), ("CL3", ctypes.c_uint32),
                ("CL4", ctypes.c_uint32), ("CL5", ctypes.c_uint32), ("IsAppSpecific", ctypes.c_int32)]


CALLBACK = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_ubyte, ctypes.c_void_p)


def rzcolor_to_rgb(c: int) -> tuple[int, int, int]:
    return c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF


def parse_effect(ptr: int) -> list[tuple[int, int, int]]:
    e = CHROMA_BROADCAST_EFFECT.from_address(ptr)
    return [rzcolor_to_rgb(c) for c in (e.CL1, e.CL2, e.CL3, e.CL4, e.CL5)]


def dll_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        ctypes.WinDLL("RzChromaBroadcastAPI64.dll" if sys.maxsize > 2**32 else "RzChromaBroadcastAPI.dll")
        return True
    except OSError:
        return False


class ChromaBroadcast:
    """Cliente de Chroma Broadcast. ``on_colors(lista_de_5)`` y ``on_live(bool)`` se llaman desde
    un hilo de Razer: deben ser rápidos y no tocar la interfaz directamente."""

    def __init__(self, app_id: str, on_colors: Callable[[list[tuple[int, int, int]]], None],
                 on_live: Callable[[bool], None] | None = None, dll=None):
        self.app_id = GUID.from_string(app_id)       # ValueError si no es un GUID
        self._on_colors = on_colors
        self._on_live = on_live
        self._dll = dll
        self._cb = CALLBACK(self._callback)           # referencia viva mientras dure el objeto
        self._started = False
        self._lock = threading.Lock()

    def _load(self):
        if self._dll is None:
            name = "RzChromaBroadcastAPI64.dll" if sys.maxsize > 2**32 else "RzChromaBroadcastAPI.dll"
            self._dll = ctypes.WinDLL(name)
        d = self._dll
        d.Init.argtypes, d.Init.restype = [GUID], ctypes.c_long
        d.RegisterEventNotification.argtypes = [CALLBACK]
        d.RegisterEventNotification.restype = ctypes.c_long
        d.UnRegisterEventNotification.argtypes, d.UnRegisterEventNotification.restype = [], ctypes.c_long
        d.UnInit.argtypes, d.UnInit.restype = [], ctypes.c_long

    def start(self):
        with self._lock:
            if self._started:
                return
            self._load()
            res = self._dll.Init(self.app_id)
            if res != 0:
                raise RuntimeError(f"Chroma Broadcast Init falló: {res} ({RZRESULT_MESSAGES.get(res, '?')})")
            res = self._dll.RegisterEventNotification(self._cb)
            if res != 0:
                self._dll.UnInit()
                raise RuntimeError(f"RegisterEventNotification falló: {res} ({RZRESULT_MESSAGES.get(res, '?')})")
            self._started = True

    def stop(self):
        with self._lock:
            if not self._started:
                return
            try:
                self._dll.UnRegisterEventNotification()
            finally:
                self._dll.UnInit()
                self._started = False

    def _callback(self, msg_type: int, data: int | None) -> int:
        try:
            if msg_type == BROADCAST_EFFECT and data:
                self._on_colors(parse_effect(data))
            elif msg_type == BROADCAST_STATUS and self._on_live:
                self._on_live((data or 0) == LIVE)
        except Exception:
            log.exception("callback de Chroma Broadcast")
        return 0
