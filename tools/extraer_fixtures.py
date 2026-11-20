"""Extrae de las capturas .pcapng solo los feature reports de control del K636.

Las capturas USBPcap completas incluyen todo el bus (también pulsaciones de teclas), por eso
no se versionan. Este script guarda en tests/fixtures/<captura>.json únicamente las
transferencias SET/GET FEATURE de los reports 0x05, 0x06 y 0x08 de la interfaz 1.

Uso:
    python tools/extraer_fixtures.py [carpeta_capturas] [--dev N]
"""
import json
import sys
from pathlib import Path

from analizar_captura import transfers

ROOT = Path(__file__).resolve().parent.parent
REPORTS = {0x05, 0x06, 0x08}


def main():
    args = sys.argv[1:]
    dev = int(args[args.index("--dev") + 1]) if "--dev" in args else 3
    src = Path(next((a for a in args if not a.startswith("--") and not a.isdigit()), ROOT / "capturas"))
    out_dir = ROOT / "tests" / "fixtures"
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.glob("*.pcapng")):
        items = [
            {"t": round(t.t, 6), "dir": t.direction, "report_id": t.report_id, "data": t.data.hex()}
            for t in transfers(f, dev)
            if t.report_type == "FEATURE" and t.interface == 1 and t.report_id in REPORTS
        ]
        (out_dir / f"{f.stem}.json").write_text(json.dumps(items, indent=0))
        print(f"{f.stem}: {len(items)} transferencias")


if __name__ == "__main__":
    main()
