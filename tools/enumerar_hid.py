"""Lista todas las interfaces HID del sistema (solo lectura, no envía nada).

Uso:
    python tools/enumerar_hid.py            # todo
    python tools/enumerar_hid.py teclado    # filtra por texto en fabricante/producto
"""
import sys
import hid

# VIDs típicos de chips de teclados RGB genéricos
VID_CONOCIDOS = {
    0x0C45: "Sonix / EVision (SN32F2xx)",
    0x258A: "Sinowealth (BYK/SH68F90)",
    0x320F: "Evision (EV-RGB)",
    0x3402: "Redragon (algunos modelos nuevos)",
    0x05AC: "Apple (falso, usado por algunos clones)",
    0x1A2C: "China Resource Semico",
    0x04D9: "Holtek",
    0x3151: "Sinowealth/Compx variantes",
    0x0416: "Winbond / Nuvoton",
    0x342D: "Hangzhou / Yichip",
    0x36B0: "Varios clones",
}


def main():
    filtro = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    devs = hid.enumerate()
    devs.sort(key=lambda d: (d["vendor_id"], d["product_id"], d["interface_number"]))
    for d in devs:
        texto = f"{d['manufacturer_string']} {d['product_string']}".lower()
        if filtro and filtro not in texto:
            continue
        vid, pid = d["vendor_id"], d["product_id"]
        nota = VID_CONOCIDOS.get(vid, "")
        print(
            f"VID={vid:04X} PID={pid:04X} if={d['interface_number']:>2} "
            f"usage_page=0x{d['usage_page']:04X} usage=0x{d['usage']:04X} "
            f"| {d['manufacturer_string']!r} / {d['product_string']!r} {('<-- ' + nota) if nota else ''}"
        )
        print(f"    path={d['path'].decode(errors='replace')}")


if __name__ == "__main__":
    main()
