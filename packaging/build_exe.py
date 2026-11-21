"""Construye la aplicación de escritorio como carpeta con un .exe (PyInstaller, modo onedir).

Uso (desde la raíz del proyecto, con el entorno virtual):
    pip install -e ".[gui]" pyinstaller
    python packaging/build_exe.py

Resultado: dist/K636 Lighting/K636 Lighting.exe  (copia la carpeta entera donde quieras).
Comprobación sin tocar el teclado:  "dist/K636 Lighting/K636 Lighting.exe" --check
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
BUILD = ROOT / "build"
NAME = "K636 Lighting"


def make_icon(path: Path):
    """Genera el icono a partir del mismo dibujo que usa la aplicación."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    sys.path.insert(0, str(ROOT))
    from k636.gui.app import app_icon
    app = QApplication.instance() or QApplication([])
    pm = app_icon().pixmap(256, 256)
    if not pm.save(str(path), "ICO"):
        raise SystemExit("no se pudo generar el icono")
    del app


def main():
    BUILD.mkdir(exist_ok=True)
    icon = BUILD / "k636.ico"
    make_icon(icon)
    entry = BUILD / "k636_gui_entry.py"
    entry.write_text("import sys\nfrom k636.gui.app import main\nsys.exit(main())\n", encoding="utf-8")
    sep = ";" if sys.platform == "win32" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", NAME,
        "--icon", str(icon),
        "--add-data", f"{ROOT / 'k636' / 'data'}{sep}k636/data",
        "--collect-submodules", "k636",
        "--exclude-module", "tkinter",
        "--exclude-module", "pytest",
        "--exclude-module", "openrgb",
        "--exclude-module", "PyInstaller",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(BUILD / "pyinstaller"),
        "--specpath", str(BUILD),
        "--paths", str(ROOT),
        str(entry),
    ]
    print(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)
    exe = ROOT / "dist" / NAME / f"{NAME}.exe"
    print("\nListo:", exe)


if __name__ == "__main__":
    main()
