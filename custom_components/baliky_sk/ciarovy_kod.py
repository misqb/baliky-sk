"""Code128 čiarový kód ako SVG data URI (bez externých knižníc)."""
from __future__ import annotations

import base64

VZORY = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 "
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 "
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
    "114131 311141 411131 211412 211214 211232 2331112"
).split()
START_B, START_C, STOP = 104, 105, 106


def _hodnoty(text: str) -> list[int]:
    if text.isdigit() and len(text) % 2 == 0 and len(text) >= 4:
        kody = [START_C] + [int(text[i:i + 2]) for i in range(0, len(text), 2)]
    else:
        kody = [START_B] + [ord(ch) - 32 for ch in text if 32 <= ord(ch) < 127]
    kontrola = kody[0] + sum(i * k for i, k in enumerate(kody[1:], 1))
    return kody + [kontrola % 103, STOP]


def svg(text: str, modul: int = 2, vyska: int = 60) -> str:
    sirky = "".join(VZORY[k] for k in _hodnoty(text))
    x = 10 * modul  # tichá zóna
    pruhy = []
    for i, w in enumerate(sirky):
        w = int(w) * modul
        if i % 2 == 0:
            pruhy.append(f'<rect x="{x}" y="0" width="{w}" height="{vyska}"/>')
        x += w
    sirka = x + 10 * modul
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {sirka} {vyska}" width="{sirka}" height="{vyska}">'
        f'<rect width="{sirka}" height="{vyska}" fill="#fff"/><g fill="#000">{"".join(pruhy)}</g></svg>'
    )


def data_uri(text: str) -> str:
    if not text:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(svg(text).encode()).decode()


def png(text: str, modul: int = 4, vyska: int = 150) -> bytes:
    """Čiarový kód ako PNG (8-bit šedý) s textom-less okrajom; pomer ~2:1 kvôli náhľadu v notifikácii Androidu."""
    import struct
    import zlib
    sirky = "".join(VZORY[k] for k in _hodnoty(text))
    riadok = bytearray(b"\xff" * (10 * modul))
    for i, w in enumerate(sirky):
        riadok += (b"\x00" if i % 2 == 0 else b"\xff") * (int(w) * modul)
    riadok += b"\xff" * (10 * modul)
    W = len(riadok)
    H = max(vyska + 40, W // 2)          # biele pásy hore/dole → ~2:1
    hore = (H - vyska) // 2
    biely = b"\x00" + b"\xff" * W
    kod = b"\x00" + bytes(riadok)
    raw = biely * hore + kod * vyska + biely * (H - hore - vyska)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
