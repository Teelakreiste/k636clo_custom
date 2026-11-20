"""Lee los report descriptors de cada colección del teclado (solo lectura).

Abrir el handle y pedir el descriptor NO envía reportes al teclado.
"""
import hid

VID, PID = 0x258A, 0x0049


def parse(desc):
    """Parser mínimo de report descriptor: imprime report IDs, tipo y tamaño."""
    i, usage_page, rid, rsize, rcount = 0, 0, 0, 0, 0
    out = []
    while i < len(desc):
        b = desc[i]
        size = [0, 1, 2, 4][b & 3]
        typ, tag = (b >> 2) & 3, b >> 4
        data = int.from_bytes(bytes(desc[i + 1:i + 1 + size]), "little")
        i += 1 + size
        if typ == 1:  # global
            if tag == 0: usage_page = data
            elif tag == 7: rsize = data
            elif tag == 9: rcount = data
            elif tag == 8: rid = data
        elif typ == 0:  # main
            kind = {8: "INPUT", 9: "OUTPUT", 11: "FEATURE"}.get(tag)
            if kind:
                out.append((rid, kind, rsize * rcount // 8, usage_page))
    return out


for d in hid.enumerate(VID, PID):
    print(f"if={d['interface_number']} usage_page=0x{d['usage_page']:04X} usage=0x{d['usage']:04X}")
    print(f"   {d['path'].decode()}")
    try:
        h = hid.device()
        h.open_path(d["path"])
        desc = h.get_report_descriptor()
        h.close()
        print("   desc:", bytes(desc).hex(" "))
        for rid, kind, nbytes, up in parse(desc):
            print(f"   -> report_id=0x{rid:02X} {kind:7s} {nbytes:4d} bytes (usage_page 0x{up:04X})")
    except Exception as e:
        print("   (no se pudo abrir/leer:", e, ")")
