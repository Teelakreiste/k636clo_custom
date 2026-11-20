"""Genera k636/keymap.py a partir del Cfg.ini del software oficial (solo lee el .ini).

Cada línea de [KEY] tiene la forma:
    ;Nombre
    Kn=x1,y1,x2,y2, tipo,vk,mod, cfg_slot, packet_slot

- cfg_slot    : índice por columnas que usa el software (col*6 + fila)
- packet_slot : índice dentro de cada plano R/G/B del paquete (fila*21 + col)
"""
import re
import sys
from pathlib import Path

CFG = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files (x86)\Redragon K636WGC-RGB\Cfg.ini")
OUT = Path(__file__).resolve().parent.parent / "k636" / "keymap.py"

HEADER = '''"""Mapa de LEDs del Redragon K636 (generado por tools/generar_mapa.py desde Cfg.ini).

packet_slot = índice en cada plano R/G/B de 126 bytes de la matriz 09 xx (fila*21 + col).
cfg_slot    = índice por columnas del Cfg.ini (col*6 + fila); en el K668 indexa el frame
              en vivo del report 0x08. Cuál usa el K636 se confirma con la captura.
rect        = posición de la tecla en la imagen del software oficial (x1, y1, x2, y2).
"""

# nombre: (packet_slot, cfg_slot, (x1, y1, x2, y2))
KEYS = {
'''

FOOTER = '''}

PACKET_SLOT_TO_KEY = {v[0]: k for k, v in KEYS.items()}
CFG_SLOT_TO_KEY = {v[1]: k for k, v in KEYS.items()}
NUM_SLOTS = 126
'''


def main():
    lines = CFG.read_bytes().decode("latin-1").splitlines()
    keys, name, in_keys = [], None, False
    for ln in lines:
        s = ln.strip()
        if s.startswith("["):
            in_keys = s == "[KEY]"
            continue
        if not in_keys:
            continue
        if s.startswith(";"):
            name = s[1:]
            continue
        m = re.match(r"K(\d+)=(.*)", s)
        if m:
            f = [x.strip() for x in m.group(2).split(",")]
            x1, y1, x2, y2 = map(int, f[:4])
            keys.append((name, int(f[7]), int(f[8]), (x1, y1, x2, y2)))

    pslots = [k[2] for k in keys]
    cslots = [k[1] for k in keys]
    print(f"{len(keys)} teclas; packet_slots únicos={len(set(pslots))}; cfg_slots únicos={len(set(cslots))}")
    distintos = [k[0] for k in keys if (k[1] % 6) * 21 + k[1] // 6 != k[2]]
    print("teclas donde packet_slot != fórmula(cfg_slot):", distintos or "ninguna")

    keys.sort(key=lambda k: k[2])
    body = "".join(f"    {n!r}: ({p}, {c}, {r}),\n" for n, c, p, r in keys)
    OUT.write_text(HEADER + body + FOOTER, encoding="utf-8")
    print("escrito", OUT)


if __name__ == "__main__":
    main()
