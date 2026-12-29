"""Public portrait keys and the only conversion to the 16 px Desk protocol."""

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "plugins" / "desk" / "lib"
LOOKS = json.loads((LIB / "looks.json").read_text(encoding="utf-8"))
FIELDS = LOOKS["fields"]
SYMBOLS = LOOKS["symbols"]
MAX_LENGTH = 64 * 64 + 1 + 6 * (len(SYMBOLS) - 1)
PRESETS = {"fox", "raccoon", "chick", "snow", "panda", "mint"}


def _design(key: str) -> dict:
    digits = key.removeprefix("look1-")
    if len(digits) != len(FIELDS) or not re.fullmatch("[0-9a-f]+", digits):
        raise ValueError("invalid portrait key")
    try:
        return {
            field: choices[int(digit, 16)]
            for (field, choices), digit in zip(FIELDS.items(), digits, strict=True)
        }
    except IndexError as exc:
        raise ValueError("unknown portrait option") from exc


def validate_avatar(key: str) -> str:
    if key in PRESETS:
        return key
    if key.startswith("look1-"):
        _design(key)
        return key
    # Older profiles included solid tiles. Leave all existing v1 keys valid.
    if len(key) == 256 and re.fullmatch("[0-9a-f]+", key) and key.strip("0"):
        return key
    pixels, sep, palette = key.partition("~")
    if len(pixels) not in (1024, 4096):
        raise ValueError("invalid portrait dimensions")
    if sep and not re.fullmatch(r"(?:[0-9a-f]{6}){1,63}", palette):
        raise ValueError("invalid portrait palette")
    count = len(palette) // 6 if sep else len(LOOKS["palette"])
    used = set(pixels)
    if (
        not used.issubset(SYMBOLS[: count + 1])
        or len(used) < 2
        or len(pixels) - pixels.count("0") < 8
    ):
        raise ValueError("invalid portrait pixels")
    return key


def _tiny_look(design: dict) -> str:
    # Designed separately on the device grid so a one-pixel highlight or a
    # distinctive accessory survives even at the smallest supported size.
    colors = {}
    for field, pair in (("color", "hH"), ("skin", "Ss"), ("coat", "cC"), ("scarf", "RA")):
        colors.update(zip(pair, LOOKS["tones"][design[field]], strict=True))
    if design["hair"] in ("cat", "fox", "bunny"):
        colors["S"] = colors["h"]
    image = list("".join(LOOKS["body"]))
    for field, variants in LOOKS["layers"].items():
        part = variants.get(design[field])
        if part:
            x, y, rows = part
            for j, row in enumerate(rows, y):
                for i, v in enumerate(row, x):
                    if v != ".":
                        image[j * 16 + i] = v
    return "".join(colors.get(v, v) for v in image)


DESK_RGB = tuple(bytes.fromhex(c) for c in LOOKS["palette"])


def _nearest(hex_color: str) -> str:
    r, g, b = bytes.fromhex(hex_color)
    errors = [3 * (r - x) ** 2 + 4 * (g - y) ** 2 + 2 * (b - z) ** 2 for x, y, z in DESK_RGB]
    return SYMBOLS[1 + errors.index(min(errors))]


@lru_cache(maxsize=256)
def pocket(key: str) -> str:
    """The web client, plugin and Desk share a deterministic thumbnail. Keep DB keys intact."""
    if key.startswith("look1-"):
        return _tiny_look(_design(key))
    if len(key) <= 256:
        return key
    pixels, sep, palette = key.partition("~")
    if sep:
        lookup = {
            SYMBOLS[i // 6 + 1]: _nearest(palette[i : i + 6]) for i in range(0, len(palette), 6)
        }
        pixels = pixels.translate(str.maketrans(lookup))
    side = 32 if len(pixels) == 1024 else 64
    step = side // 16
    coverage = min(step * step // 4, max(1, (len(pixels) - pixels.count("0")) // 256))
    image = []
    for y in range(0, side, step):
        for x in range(0, side, step):
            block = "".join(
                pixels[j * side + x : j * side + x + step] for j in range(y, y + step)
            ).replace("0", "")
            image.append(Counter(block).most_common(1)[0][0] if len(block) >= coverage else "0")
    return "".join(image)
