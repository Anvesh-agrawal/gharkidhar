"""Landmark photos (Round 2, F-36): checks and metadata stripping, no extra library.

The browser re-encodes every photo to a plain JPEG (a canvas drops the camera's
metadata). The server does not trust that: it walks the WHOLE file, keeps only
what is needed to draw the picture, removes every metadata segment (EXIF with GPS,
XMP, ICC, comments) wherever it appears, including between the scans of a
progressive JPEG, and cuts off anything after the end-of-image marker (a second
image or a file glued on the end). So a photo can never reveal where the home is.
"""
from typing import Optional

MAX_BYTES = 1536 * 1024
MAX_SIDE = 2048
MIN_SIDE = 64

_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
_KEEP = {0xC4, 0xCC, 0xDB, 0xDD, 0xE0} | _SOF   # Huffman/arith tables, quant tables, restart interval, JFIF


class PhotoError(ValueError):
    pass


def _damaged() -> PhotoError:
    return PhotoError("The photo file is damaged.")


def _walk(data: bytes):
    """Yields ("seg", marker, bytes) for each marker segment and ("scan", None, bytes)
    for entropy-coded image data, in file order, ending with ("eoi", 0xD9, b"").
    Raises PhotoError on anything malformed. Stops at the first end-of-image marker."""
    n = len(data)
    if n < 4 or data[:2] != b"\xff\xd8":
        raise PhotoError("That isn't a photo. Use a JPEG picture.")
    i, in_scan = 2, False
    while True:
        if in_scan:
            # Entropy-coded data runs until a marker that isn't a stuffed 0xFF00 or a restart.
            j = i
            while True:
                k = data.find(b"\xff", j)
                if k < 0 or k + 1 >= n:
                    raise _damaged()          # no end-of-image marker
                nxt = data[k + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                    j = k + 2
                    continue
                if nxt == 0xFF:               # fill byte before a marker
                    j = k + 1
                    continue
                break
            yield "scan", None, data[i:k]
            i, in_scan = k, False
        if i >= n or data[i] != 0xFF:
            raise _damaged()
        while i < n and data[i] == 0xFF:      # fill bytes
            i += 1
        if i >= n:
            raise _damaged()
        marker = data[i]
        i += 1
        if marker == 0xD9:
            yield "eoi", 0xD9, i              # i = where the image ends
            return
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            raise _damaged()                  # stray markers outside a scan
        if i + 2 > n:
            raise _damaged()
        seg_len = (data[i] << 8) | data[i + 1]
        if seg_len < 2 or i + seg_len > n:
            raise _damaged()
        yield "seg", marker, data[i:i + seg_len]
        i += seg_len
        if marker == 0xDA:
            in_scan = True


def clean_jpeg(data: bytes) -> tuple[bytes, int, int]:
    """Returns (jpeg without metadata, width, height). Raises PhotoError."""
    if len(data) > MAX_BYTES:
        raise PhotoError("Photo is too large. Use one under 1.5 MB.")
    if len(data) < 200 or data[:3] != b"\xff\xd8\xff":
        raise PhotoError("That isn't a photo. Use a JPEG picture.")
    out = bytearray(b"\xff\xd8")
    w = h = 0
    frames = scans = 0
    for kind, marker, body in _walk(data):
        if kind == "scan":
            out += body
            continue
        if kind == "eoi":
            out += b"\xff\xd9"
            break                             # anything after this is dropped
        if marker in _SOF:
            frames += 1
            if frames > 1 or len(body) < 7:
                raise _damaged()              # one picture per file, with a real size
            h, w = (body[3] << 8) | body[4], (body[5] << 8) | body[6]
            if not (MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE):
                raise PhotoError(f"Photo size must be between {MIN_SIDE} and {MAX_SIDE} pixels on each side.")
        elif marker == 0xDA:
            if not frames:
                raise _damaged()
            scans += 1
        elif marker not in _KEEP:
            # APP1..APP15 (EXIF/GPS, XMP, ICC profile, maker notes), COM (comments),
            # and anything else not needed to draw the picture.
            continue
        out += bytes((0xFF, marker)) + body
    if not frames or not scans:
        raise _damaged()
    return bytes(out), w, h


def has_metadata(data: bytes) -> Optional[str]:
    """Test helper: what a cleaned photo must not contain. Checks the whole file:
    any metadata segment (APP1..APP15, COM) wherever it is, or bytes after the
    end-of-image marker. Returns a short description, or None."""
    try:
        for kind, marker, body in _walk(data):
            if kind == "seg" and (0xE1 <= marker <= 0xEF or marker == 0xFE):
                return hex(marker)
            if kind == "eoi":
                if data[body:].strip(b"\x00"):
                    return "data after end of image"
                return None
    except PhotoError:
        return "unreadable"
    return None
