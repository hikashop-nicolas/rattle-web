"""A deterministic PNG without third-party libraries."""
import struct
import zlib


def gradient_png(w=240, h=160, seed=0):
    rows = b"".join(b"\x00" + bytes(((x * 255 // w + seed) % 256, (y * 255 // h) % 256, 160) [i % 3]
                                    for x in range(w) for i in range(3)) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def noise_png(w=400, h=300, seed=1):
    """A PNG that compresses badly (a few hundred KB), for upload bodies."""
    state = seed
    out = bytearray()
    for _ in range(h):
        out.append(0)
        for _ in range(w * 3):
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            out.append(state >> 16 & 0xFF)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(out), 6)) + chunk(b"IEND", b""))
