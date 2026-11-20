"""Chroma Broadcast con una DLL simulada (no se carga la DLL real de Razer en los tests)."""
import ctypes
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from k636.chroma_broadcast import (  # noqa: E402
    BROADCAST_EFFECT, BROADCAST_STATUS, CHROMA_BROADCAST_EFFECT, GUID, LIVE, NOT_LIVE, ChromaBroadcast,
)

APP_ID = "12345678-9abc-def0-1122-334455667788"


class FakeFn:
    def __init__(self, ret=0, record=None, name=""):
        self.ret, self.record, self.name = ret, record, name
        self.argtypes = self.restype = None

    def __call__(self, *args):
        self.record.append((self.name, args))
        return self.ret


class FakeDLL:
    def __init__(self, init_ret=0):
        self.calls = []
        self.Init = FakeFn(init_ret, self.calls, "Init")
        self.RegisterEventNotification = FakeFn(0, self.calls, "Register")
        self.UnRegisterEventNotification = FakeFn(0, self.calls, "UnRegister")
        self.UnInit = FakeFn(0, self.calls, "UnInit")


def test_guid():
    g = GUID.from_string("{" + APP_ID.upper() + "}")
    assert (g.Data1, g.Data2, g.Data3) == (0x12345678, 0x9ABC, 0xDEF0)
    assert bytes(g.Data4) == bytes.fromhex("1122334455667788")
    with pytest.raises(ValueError):
        GUID.from_string("no-es-un-guid")


def test_struct_layout():
    assert ctypes.sizeof(CHROMA_BROADCAST_EFFECT) == 24


def test_callback_colores_y_estado():
    got, live = [], []
    dll = FakeDLL()
    cb = ChromaBroadcast(APP_ID, got.append, live.append, dll=dll)
    cb.start()
    assert [c[0] for c in dll.calls] == ["Init", "Register"]
    eff = CHROMA_BROADCAST_EFFECT(0x0000FF, 0x00FF00, 0xFF0000, 0x00FFFF, 0x123456, 0)
    cb._callback(BROADCAST_EFFECT, ctypes.addressof(eff))
    assert got[-1] == [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0x56, 0x34, 0x12)]
    cb._callback(BROADCAST_STATUS, LIVE)
    cb._callback(BROADCAST_STATUS, NOT_LIVE)
    assert live == [True, False]
    cb.stop()
    assert [c[0] for c in dll.calls][-2:] == ["UnRegister", "UnInit"]


def test_init_fallido_informa_el_codigo():
    cb = ChromaBroadcast(APP_ID, lambda c: None, dll=FakeDLL(init_ret=12))
    with pytest.raises(RuntimeError, match="App ID desconocido"):
        cb.start()


def test_excepcion_en_callback_no_se_propaga():
    def boom(_):
        raise ValueError("x")
    cb = ChromaBroadcast(APP_ID, boom, dll=FakeDLL())
    eff = CHROMA_BROADCAST_EFFECT()
    assert cb._callback(BROADCAST_EFFECT, ctypes.addressof(eff)) == 0
