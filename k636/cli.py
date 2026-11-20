"""CLI del K636.

Sin escritura en la flash:
    python -m k636 info                       # solo lectura: firma + config
    python -m k636 live Esc=ff0000 [--seg 5]  # colores en vivo (RAM) durante N segundos
    python -m k636 list-keys | list-effects

Escriben en la flash (requieren --persistente):
    python -m k636 --persistente key Esc=ff0000      # una tecla (Self-define)
    python -m k636 --persistente keys Esc=ff0000 W=00ff00 --replace
    python -m k636 --persistente all 0000ff          # todas las teclas
    python -m k636 --persistente effect 3 [--color 7]
    python -m k636 --persistente brightness 0..4
    python -m k636 --persistente speed 1..4

    --dry-run  muestra los paquetes sin abrir el teclado
"""
import argparse
import time

from .driver import EFFECTS, K636, parse_color
from .keymap import KEYS

PERSISTENT_CMDS = {"key", "keys", "all", "effect", "brightness", "speed"}


def _pairs(items):
    out = {}
    for it in items:
        k, _, c = it.partition("=")
        if k not in KEYS:
            raise SystemExit(f"tecla desconocida {k!r} (usa list-keys)")
        out[k] = parse_color(c)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="k636")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("info")
    sp.add_parser("list-keys")
    sp.add_parser("list-effects")
    p = sp.add_parser("live"); p.add_argument("pairs", nargs="+"); p.add_argument("--seg", type=float, default=5)
    p.add_argument("--fps", type=float, default=28,
                   help="reenviar a N fps mientras dura (0 = un solo frame; no siempre se ve)")
    p.add_argument("--order", default="RGB")
    ap.add_argument("--persistente", action="store_true",
                    help="obligatorio para los comandos que escriben en la flash del teclado")
    p = sp.add_parser("key"); p.add_argument("pair")
    p = sp.add_parser("keys"); p.add_argument("pairs", nargs="+"); p.add_argument("--replace", action="store_true")
    p = sp.add_parser("all"); p.add_argument("color")
    p = sp.add_parser("effect"); p.add_argument("id", type=int); p.add_argument("--color", type=int)
    p = sp.add_parser("brightness"); p.add_argument("level", type=int)
    p = sp.add_parser("speed"); p.add_argument("level", type=int)
    a = ap.parse_args(argv)

    if a.cmd == "list-keys":
        for k, (ps, cs, _) in KEYS.items():
            print(f"{k:10s} packet_slot={ps:3d} cfg_slot={cs:3d}")
        return
    if a.cmd == "list-effects":
        for i, n in EFFECTS.items():
            print(f"{i:2d} {n}")
        return
    if a.cmd in PERSISTENT_CMDS and not (a.persistente or a.dry_run):
        raise SystemExit(f"'{a.cmd}' escribe en la flash del teclado. Repite con --persistente "
                         "(o usa --dry-run para ver los paquetes). Para colores temporales usa 'live'.")

    with K636(dry_run=a.dry_run, verbose=a.verbose) as kb:
        if a.cmd == "info":
            print("firma:", kb.identify().hex(" "))
            print("estado:", kb.get_state())
        elif a.cmd == "live":
            kb.live_order = a.order
            colors = _pairs(a.pairs)
            t_end = time.time() + a.seg
            kb.live_frame(colors)
            while a.fps > 0 and time.time() < t_end:
                time.sleep(1 / a.fps)
                kb.live_frame(colors)
            if a.fps <= 0 and not a.dry_run:
                time.sleep(a.seg)
        elif a.cmd == "key":
            k, c = next(iter(_pairs([a.pair]).items()))
            kb.set_key_color(k, c)
        elif a.cmd == "keys":
            kb.set_all_colors(_pairs(a.pairs), replace=a.replace)
        elif a.cmd == "all":
            c = parse_color(a.color)
            kb.set_all_colors({k: c for k in KEYS})
        elif a.cmd == "effect":
            kb.set_effect(a.id, a.color)
        elif a.cmd == "brightness":
            kb.set_brightness(a.level)
        elif a.cmd == "speed":
            kb.set_speed(a.level)


if __name__ == "__main__":
    main()
