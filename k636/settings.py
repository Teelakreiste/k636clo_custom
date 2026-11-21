"""Preferencias de la aplicación (%APPDATA%/k636/settings.json). Nada de esto va al teclado."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import effects as fx

log = logging.getLogger(__name__)

CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / "k636"
SETTINGS_FILE = CONFIG_DIR / "settings.json"


@dataclass
class Settings:
    effect: str = fx.Wave.name
    color: tuple[int, int, int] = (0, 160, 255)
    color2: tuple[int, int, int] = (255, 0, 80)
    speed: float = 0.5                       # 0..1, se traduce a cada efecto
    direction: str = "derecha"
    perkey: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    brightness: int = 100                    # 0..100 (por software)
    fps: int = 30
    idle_saving: bool = True                 # 5 fps cuando no hay cambios (probado en hardware)
    blank_on_exit: bool = False
    start_minimized: bool = False
    openrgb_enabled: bool = True
    openrgb_port: int = 6742
    chroma_enabled: bool = False
    chroma_app_id: str = ""
    chroma_layout: str = "columnas"
    chroma_smooth: bool = True
    prismatik_enabled: bool = False
    prismatik_saturation: float = 1.6          # realce de color para la fuente Prismatik
    prismatik_gain: float = 1.4
    openrgb_transparent_black: bool = True     # negro de Artemis deja ver la capa de abajo

    # ------------------------------------------------------------------ persistencia
    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> "Settings":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as e:
            log.warning("preferencias ilegibles (%s); uso valores por defecto", e)
            return cls()
        s = cls()
        names = {f.name for f in fields(cls)}
        for k, v in raw.items():
            if k not in names:
                continue
            if k in ("color", "color2"):
                v = tuple(int(x) for x in v)[:3]
            elif k == "perkey":
                v = {key: tuple(int(x) for x in c)[:3] for key, c in v.items()}
            setattr(s, k, v)
        s.brightness = max(0, min(100, int(s.brightness)))
        s.fps = max(10, min(60, int(s.fps)))
        s.speed = max(0.0, min(1.0, float(s.speed)))
        return s

    def save(self, path: Path = SETTINGS_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)                     # escritura atómica

    # ------------------------------------------------------------------ efecto
    def build_effect(self) -> fx.Effect:
        sp = self.speed
        name = self.effect
        if name == fx.Static.name:
            return fx.Static(self.color)
        if name == fx.PerKey.name:
            return fx.PerKey(dict(self.perkey))
        if name == fx.Wave.name:
            return fx.Wave(speed=0.05 + sp * 0.95, direction=self.direction)
        if name == fx.Spectrum.name:
            return fx.Spectrum(speed=0.02 + sp * 0.3)
        if name == fx.Breathing.name:
            return fx.Breathing(self.color, period=8.0 - sp * 6.5)
        if name == fx.Gradient.name:
            return fx.Gradient(self.color2, self.color)
        if name == fx.Starlight.name:
            return fx.Starlight(None, density=2 + sp * 18)
        return fx.Off()
