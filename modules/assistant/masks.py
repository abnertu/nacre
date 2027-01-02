"""Write the soft masks of the cloud as JSON: six PNG files with a palette.

Each file is split around its palette, both parts in base64, so the panel can put
a color in between (Masks.js). The random numbers have a fixed seed: each run
gives the same files.
"""

from __future__ import annotations

import base64
import json
import math
import random
import struct
import sys
import zlib
from collections.abc import Callable

Mask = Callable[[float, float], float]
"""The alpha at a place from -1 to 1 on both axes: 0 to 1."""

SIZE = 176
HALO_SIZE = 96
EDGE = 1.28
"""The ball ends inside the picture, so a turn cuts nothing off."""
Vector = tuple[float, float, float]


def make_gradients() -> tuple[list[int], list[Vector]]:
    source = random.Random(7)
    order = list(range(256))
    source.shuffle(order)
    gradients: list[Vector] = []
    while len(gradients) < 256:
        x, y, z = (source.uniform(-1, 1) for _ in range(3))
        length = math.hypot(x, y, z)
        if 0.2 < length < 1:
            gradients.append((x / length, y / length, z / length))

    return order * 2, gradients


ORDER, GRADIENTS = make_gradients()


def noise(x: float, y: float, z: float) -> float:
    """Gradient noise, about -1 to 1."""
    i, j, k = math.floor(x), math.floor(y), math.floor(z)
    a, b, c = x - i, y - j, z - k
    u, v, w = (t * t * t * (t * (t * 6 - 15) + 10) for t in (a, b, c))
    total = 0.0
    for corner in range(8):
        p, q, r = corner >> 2, corner >> 1 & 1, corner & 1
        row = ORDER[ORDER[(i + p) & 255] + ((j + q) & 255)]
        gradient = GRADIENTS[ORDER[row + ((k + r) & 255)]]
        weight = (u if p else 1 - u) * (v if q else 1 - v) * (w if r else 1 - w)
        total += weight * math.sumprod(gradient, (a - p, b - q, c - r))

    return total * 1.5


def smooth(low: float, high: float, value: float) -> float:
    part = max(0.0, min(1.0, (value - low) / (high - low)))

    return part * part * (3 - 2 * part)


def ball(x: float, y: float) -> float:
    radius = math.hypot(x, y) * EDGE

    return 1 - smooth(0.48, 1.12, radius + noise(x * 1.3 + 2, y * 1.3, 2.4) * 0.16)


def body(x: float, y: float) -> float:
    return ball(x, y) * 0.98


def halo(x: float, y: float) -> float:
    radius = math.hypot(x, y)
    fall = math.exp(-max(radius * 2 - 0.42, 0) * 1.35)

    return fall * 0.95 * (1 - smooth(0.35, 1, radius))


def shade(x: float, y: float) -> float:
    radius = math.hypot(x, y) * EDGE
    rough = 0.35 * noise(x * 1.2, y * 1.2, 4)
    dark = smooth(-0.5, 1.15, 0.75 * y + 0.35 * x + 0.42 * radius + rough)

    return ball(x, y) * dark * 0.9


def smoke(
    seed: float,
    scale: float,
    high: float,
    low: float = -0.12,
    fade: tuple[float, float] = (0.28, 1.0),
) -> Mask:
    """A veil of smoke, which two other noises bend."""

    def mask(x: float, y: float) -> float:
        inside = 1 - smooth(*fade, math.hypot(x, y) * EDGE)
        if inside <= 0:
            return 0

        u, v = x * scale, y * scale
        bend, turn = noise(u + seed, v, seed), noise(u, v + seed, seed + 5)
        value = noise(
            u * 1.25 + bend * 0.9 + seed, v * 1.25 + turn * 0.9, seed + 9
        ) + 0.3 * noise(u * 2.6 + turn, v * 2.6 + seed, seed + 2)

        return smooth(low, high, value) * inside

    return mask


# Masks.js and SoftCloud.qml know them by these names.
MASKS: dict[str, tuple[int, Mask]] = {
    "halo": (HALO_SIZE, halo),
    "body": (SIZE, body),
    "shade": (SIZE, shade),
    "pale": (SIZE, smoke(1.3, 1.0, 0.62)),
    "deep": (SIZE, smoke(7.9, 0.95, 0.5)),
    "other": (SIZE, smoke(4.4, 0.95, 0.34, low=-0.1, fade=(0.45, 1.1))),
}


def chunk(name: bytes, data: bytes) -> bytes:
    checksum = struct.pack(">I", zlib.crc32(name + data))

    return struct.pack(">I", len(data)) + name + data + checksum


def picture(size: int, mask: Mask, seed: int) -> list[str]:
    """The file before and after the palette, in base64."""
    dither = random.Random(seed)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            place = ((x + 0.5) / size * 2 - 1, (y + 0.5) / size * 2 - 1)
            value = mask(*place) * 255
            rows.append(0 if value < 0.02 else min(255, int(value + dither.random())))

    head = b"\x89PNG\r\n\x1a\n"
    head += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 3, 0, 0, 0))
    # A private chunk fills the head to a multiple of 3 bytes, so that the parts
    # join in base64. Its frame has 12 bytes, and the palette starts with 8.
    head += chunk(b"paDd", bytes(-(len(head) + 12 + 8) % 3))
    head += struct.pack(">I", 768) + b"PLTE"
    # The palette and its checksum have 772 bytes, one more than a multiple of 3.
    # So Masks.js writes the first two bytes of the next chunk, which are zero.
    tail = chunk(b"tRNS", bytes(range(256)))
    tail += chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")

    return [base64.b64encode(part).decode() for part in (head, tail[2:])]


def main() -> None:
    json.dump(
        {
            name: picture(size, mask, seed)
            for seed, (name, (size, mask)) in enumerate(MASKS.items(), 1)
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
