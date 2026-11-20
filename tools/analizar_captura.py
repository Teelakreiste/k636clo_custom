"""Analiza capturas USBPcap (.pcapng) del K636: extrae SET_REPORT / GET_REPORT de control.

No usa pyshark: parsea pcapng + cabecera USBPcap directamente.

Uso:
    python tools/analizar_captura.py capturas/02_esc_rojo.pcapng [--dev 3] [--full]
"""
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPORT_TYPE = {1: "INPUT", 2: "OUTPUT", 3: "FEATURE"}


@dataclass
class Transfer:
    t: float
    device: int
    direction: str          # "SET" (host->dev) o "GET" (dev->host)
    request: int
    report_type: str
    report_id: int
    interface: int
    length: int
    data: bytes = b""
    status: int = 0
    frames: list = field(default_factory=list)


def read_pcapng(path):
    """Devuelve lista de (timestamp, bytes) de los Enhanced Packet Blocks."""
    buf = Path(path).read_bytes()
    pos, out, tsres = 0, [], 1e-6
    endian = "<"
    while pos + 12 <= len(buf):
        btype, blen = struct.unpack_from(endian + "II", buf, pos)
        if btype == 0x0A0D0D0A:  # Section header
            bom = buf[pos + 8:pos + 12]
            endian = "<" if bom == b"\x4d\x3c\x2b\x1a" else ">"
            btype, blen = struct.unpack_from(endian + "II", buf, pos)
        elif btype == 6:  # Enhanced packet
            _, th, tl, caplen, _ = struct.unpack_from(endian + "IIIII", buf, pos + 8)
            data = buf[pos + 28:pos + 28 + caplen]
            out.append((((th << 32) | tl) * tsres, data))
        pos += blen
    return out


def parse_usbpcap(pkt):
    hlen, irp, status, func, info, bus, dev, ep, xfer, dlen = struct.unpack_from("<HQIHBHHBBI", pkt, 0)
    stage = pkt[27] if xfer == 2 and hlen >= 28 else None
    return dict(hlen=hlen, irp=irp, status=status, info=info, device=dev, ep=ep,
                xfer=xfer, stage=stage, payload=pkt[hlen:])


def transfers(path, only_dev=None):
    pkts = read_pcapng(path)
    t0 = pkts[0][0] if pkts else 0
    pending = {}
    result = []
    for ts, raw in pkts:
        h = parse_usbpcap(raw)
        if h["xfer"] != 2:
            continue
        if only_dev is not None and h["device"] != only_dev:
            continue
        p = h["payload"]
        if h["stage"] == 0 and len(p) >= 8:   # setup
            bm, breq, wval, widx, wlen = struct.unpack_from("<BBHHH", p, 0)
            if bm not in (0x21, 0xA1):          # solo peticiones de clase HID a interfaz
                continue
            tr = Transfer(ts - t0, h["device"], "SET" if bm == 0x21 else "GET", breq,
                          REPORT_TYPE.get(wval >> 8, hex(wval >> 8)), wval & 0xFF, widx, wlen,
                          data=bytes(p[8:]))
            pending[h["irp"]] = tr
            result.append(tr)
        elif h["stage"] in (2, 3) and h["irp"] in pending:  # status / complete
            tr = pending.pop(h["irp"])
            tr.status = h["status"]
            if tr.direction == "GET" and p:
                tr.data = bytes(p)
    return result


def fmt(b, n):
    if n is None:
        return b.hex(" ")
    return b[:n].hex(" ") + (" ..." if len(b) > n else "")


def main():
    args = sys.argv[1:]
    full = "--full" in args
    dev = None
    if "--dev" in args:
        dev = int(args[args.index("--dev") + 1])
    files = [a for a in args if a.endswith(".pcapng")]
    for f in files:
        print(f"===== {f}")
        for tr in transfers(f, dev):
            req = {0x09: "SET_REPORT", 0x01: "GET_REPORT"}.get(tr.request, hex(tr.request))
            print(f"{tr.t:8.3f} dev{tr.device} {req:10s} {tr.report_type} id=0x{tr.report_id:02X} "
                  f"if={tr.interface} len={tr.length} st=0x{tr.status:08X} | {fmt(tr.data, None if full else 24)}")


if __name__ == "__main__":
    main()
