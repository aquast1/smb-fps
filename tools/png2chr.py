#!/usr/bin/env python3
"""Convert PNG sprite sheets to NES tiles and metasprite tables.

Usage: png2chr.py art/art.json base.chr out.chr out.inc

A sheet is one row of equally sized frames, left to right. Each 8x8 tile gets
whichever of the sheet's allowed palettes fits it best, and each pixel becomes
the nearest colour in that palette, so any PNG converts; the tool reports how
many pixels had to change. Transparent pixels (alpha < 128, or the sheet's
optional "transparent": "RRGGBB") are colour 0. Empty tiles are dropped and
repeated or mirrored tiles are stored once.

Manifest (art/art.json):
  sprite_palettes  four lists of three NES colours (hex); colour 0 is shared
  background_palettes  four more: floor and HUD (the same in all four), wall,
                   darker wall. Palettes 0-2 are near to far walls, 3 doors.
  sprites.NAME     image, frame [w, h], palettes (indices), first_tile (hex),
                   max_tiles, max_sprites (per frame)

out.chr is base.chr with the tiles added to the sprite table ($0000).
out.inc has SPRITE_PALETTES and BACKGROUND_PALETTES macros (stored backwards,
like doom_ram.s wants) and a NAME_DATA macro: NAME_lo / NAME_hi frame pointers and, per frame,
y, tile, attributes, x for each sprite, ended by $FF.

Reads non-interlaced 8-bit RGB, RGBA and grey PNGs and 1-8 bit indexed ones.
Standard library only.
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify import NES_RGB  # noqa: E402


def read_png(path):
    """-> width, height, rows of (r, g, b, a)"""
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        sys.exit(f"{path}: not a PNG")
    pos, idat, plte, trns, hdr = 8, b"", b"", b"", None
    while pos < len(data):
        n, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if tag == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif tag == b"PLTE":
            plte = body
        elif tag == b"tRNS":
            trns = body
        elif tag == b"IDAT":
            idat += body
    w, h, depth, ctype, _, _, lace = hdr
    chans = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    if lace or (depth != 8 and not (ctype == 3 and depth < 8)):
        sys.exit(f"{path}: save it as a non-interlaced 8-bit PNG")
    raw = zlib.decompress(idat)
    stride, bpp = (w * chans * depth + 7) // 8, chans
    prev, rows = bytearray(stride), []
    for y in range(h):
        o = y * (stride + 1)
        f, line = raw[o], bytearray(raw[o + 1:o + 1 + stride])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 1:
                p = a
            elif f == 2:
                p = b
            elif f == 3:
                p = (a + b) // 2
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                p = a if pa <= pb and pa <= pc else b if pb <= pc else c
            else:
                p = 0
            line[i] = (line[i] + p) & 0xFF
        prev = line
        row = []
        for x in range(w):
            if ctype == 3:
                bit = x * depth
                i = line[bit >> 3] >> (8 - depth - (bit & 7)) & ((1 << depth) - 1)
                row.append((*plte[i * 3:i * 3 + 3], trns[i] if i < len(trns) else 255))
                continue
            v = tuple(line[x * chans:x * chans + chans])
            if ctype in (0, 4):
                key = ctype == 0 and trns and v[0] == trns[1]
                row.append((v[0],) * 3 + ((v[1],) if ctype == 4 else (0 if key else 255,)))
            else:
                key = ctype == 2 and trns and v == (trns[1], trns[3], trns[5])
                row.append(v if ctype == 6 else v + (0 if key else 255,))
        rows.append(row)
    return w, h, rows


def rgb(nes):
    v = NES_RGB[nes & 0x3F]
    return v >> 16, v >> 8 & 255, v & 255


def dist(a, b):
    return sum((p - q) ** 2 for p, q in zip(a, b))


def quantise(tile, pals):
    """8x8 RGB/None pixels -> (palette index, 8x8 colour numbers, changed)"""
    best = None
    for n, cols in pals:
        err, changed, out = 0, 0, []
        for row in tile:
            line = []
            for c in row:
                if c is None:
                    line.append(0)
                    continue
                d, i = min((dist(c, q), i + 1) for i, q in enumerate(cols))
                err += d
                changed += d > 0
                line.append(i)
            out.append(tuple(line))
        if best is None or err < best[0]:
            best = err, n, tuple(out), changed
    return best[1:]


def encode(px):
    planes = [sum((c >> p & 1) << (7 - x) for x, c in enumerate(row)) for p in (0, 1) for row in px]
    return bytes(planes)


def convert(name, spec, root, palettes, chr_):
    path = os.path.join(root, spec["image"])
    w, h, rows = read_png(path)
    fw, fh = spec["frame"]
    if fw % 8 or fh % 8 or h != fh or w % fw:
        sys.exit(f"{path}: {w}x{h} is not a row of {fw}x{fh} frames (sizes must be multiples of 8)")
    key = spec.get("transparent")
    key = tuple(bytes.fromhex(key)) if key else None
    pals = [(p, [rgb(c) for c in palettes[p]]) for p in spec["palettes"]]
    first = int(spec["first_tile"], 16)
    known, tiles, frames, changed = {}, 0, [], 0
    for f in range(w // fw):
        sprites = []
        for ty in range(0, fh, 8):
            line = 0
            for tx in range(0, fw, 8):
                tile = [[None if p[3] < 128 or p[:3] == key else p[:3]
                         for p in rows[ty + y][f * fw + tx:f * fw + tx + 8]] for y in range(8)]
                if not any(c for row in tile for c in row):
                    continue
                pal, px, ch = quantise(tile, pals)
                changed += ch
                if px not in known:
                    idx = first + tiles
                    if tiles == spec["max_tiles"] or idx > 255:
                        sys.exit(f"{path}: more than {tiles} different tiles")
                    if any(chr_[idx * 16:idx * 16 + 16]):
                        sys.exit(f"{path}: tile ${idx:02X} is already in use")
                    chr_[idx * 16:idx * 16 + 16] = encode(px)
                    tiles += 1
                    hf = tuple(r[::-1] for r in px)
                    for v, flip in ((px, 0), (hf, 0x40), (px[::-1], 0x80), (hf[::-1], 0xC0)):
                        known.setdefault(v, (idx, flip))
                idx, flip = known[px]
                sprites.append((ty, idx, flip | pal, tx))
                line += 1
            if line > 8:
                sys.exit(f"{path}: frame {f} has more than 8 sprites side by side")
        if len(sprites) > spec["max_sprites"]:
            sys.exit(f"{path}: frame {f} needs {len(sprites)} sprites (max {spec['max_sprites']})")
        frames.append(sprites)
    print(f"{spec['image']}: {len(frames)} frames, {tiles}/{spec['max_tiles']} tiles, "
          f"up to {max(map(len, frames))} sprites, {changed} pixels recoloured to fit")
    return frames


def main(manifest, base, out_chr, out_inc):
    spec = json.load(open(manifest))
    root = os.path.dirname(os.path.abspath(manifest))
    chr_ = bytearray(open(base, "rb").read())
    sets = {}
    for kind in ("sprite", "background"):
        sets[kind] = [[int(c, 16) for c in p] for p in spec[kind + "_palettes"]]
        if len(sets[kind]) != 4 or any(len(p) != 3 for p in sets[kind]):
            sys.exit(f"{manifest}: {kind}_palettes needs four lists of three colours")
    palettes = sets["sprite"]
    if len({p[0] for p in sets["background"]}) != 1:
        sys.exit(f"{manifest}: the first colour (floor and HUD) must be the same in all background palettes")
    hexs = lambda v: ",".join(f"${b:02X}" for b in v)
    inc = ["; generated by tools/png2chr.py - do not edit"]
    for kind, pals in sets.items():
        inc.append(f".macro {kind.upper()}_PALETTES")
        inc += [f"  .byte {hexs(p[::-1])}, PAL_BG0" for p in reversed(pals)]
        inc.append(".endmacro")
    for name, s in spec["sprites"].items():
        frames = convert(name, s, root, palettes, chr_)
        inc += [f"{name}_frames = {len(frames)}", f".macro {name.upper()}_DATA"]
        for part, op in (("lo", "<"), ("hi", ">")):
            inc.append(f"{name}_{part}: .byte " + ", ".join(f"{op}{name}_{i}" for i in range(len(frames))))
        for i, sprites in enumerate(frames):
            inc.append(f"{name}_{i}:")
            inc += [f"  .byte {hexs(q)}" for q in sprites]
            inc.append("  .byte $FF")
        inc.append(".endmacro")
    open(out_chr, "wb").write(chr_)
    open(out_inc, "w").write("\n".join(inc) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
