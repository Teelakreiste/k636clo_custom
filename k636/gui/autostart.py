"""Inicio automático con Windows (clave Run del usuario actual; no requiere administrador)."""
from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "K636Lighting"


def command() -> str:
    """Comando para arrancar esta misma instalación: el .exe empaquetado o pythonw -m k636.gui."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else exe}" -m k636.gui'


def current() -> str | None:
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, VALUE)[0]
    except OSError:
        return None


def is_enabled() -> bool:
    return current() is not None


def set_enabled(on: bool):
    if sys.platform != "win32":
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(k, VALUE)
            except FileNotFoundError:
                pass


def refresh() -> bool:
    """Si el inicio automático está activado pero apunta a otra instalación (p. ej. antes era
    ``pythonw -m k636.gui`` y ahora se usa el .exe), lo actualiza. Devuelve True si cambió."""
    cur = current()
    if cur is not None and cur != command():
        set_enabled(True)
        return True
    return False
