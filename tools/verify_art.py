#!/usr/bin/env python3
"""Verification for the art edition cartridge (build/hangar-breach.nes).

Boots the cartridge from its reset vector in verify.py's emulator and checks
that walls match exact geometry, that every weapon pose on screen matches art/weapon.png pixel for pixel, and that
the firing animation, bob, sprite limits and VBlank timing hold.

Writes build/art_shot_*.png.
"""
import json
import math
import os
import random
import sys

import verify as v
from png2chr import read_png, rgb

B, ROOT = v.B, v.ROOT
WX, WY, ENEMY = 104, 160, 46 * 4        # weapon frame on screen; first enemy OAM byte


class Cart(v.NES):
    """The emulator with 16 KB PRG-ROM mirrored at $8000 and $C000."""

    def __init__(self, rom, code):
        super().__init__(b"", code)
        self.prg = rom[16:16 + 0x4000]
        self.pc = self.prg[0x3FFC] | self.prg[0x3FFD] << 8

    def read(self, a):
        return self.prg[a & 0x3FFF] if a >= 0x8000 else super().read(a)


LEVEL = [ln.strip() for ln in open(os.path.join(ROOT, "src", "hangar.map"))
         if len(ln.strip()) == 16 and set(ln.strip()) <= set("#.DXEP")]


def exact(px, py, ang, col):
    """Grid walk along the game's ray (doors closed) -> half-height, plane id"""
    sin = lambda a: round(math.sin(2 * math.pi * (a & 63) / 64) * 127)
    cs, sn = sin(ang + 16), sin(ang)
    dx, dy = ((64 * d + 2 * (col - 16) * p) / 16 / 512 for d, p in ((cs, -sn), (sn, cs)))
    x, y = px / 4096, py / 4096
    cx, cy = int(x), int(y)
    tx = (cx + (dx > 0) - x) / dx if dx else 1e9
    ty = (cy + (dy > 0) - y) / dy if dy else 1e9
    while True:
        side = ty <= tx
        if side:
            t, ty, cy = ty, ty + abs(1 / dy), cy + (1 if dy > 0 else -1)
        else:
            t, tx, cx = tx, tx + abs(1 / dx), cx + (1 if dx > 0 else -1)
        if LEVEL[cy][cx] in "#DX":
            return min(112, 112.5 / t), 16 | cy if side else cx


def main():
    rom = open(os.path.join(B, "hangar-breach.nes"), "rb").read()
    chr_ = rom[16 + 0x4000:]
    L, segs = v.load_labels("art"), v.load_segments("art")
    code = segs["CODE"][0], segs["BOOT"][1]
    print("== art edition")
    v.check(rom[:8] == b"NES\x1a\x01\x01\x00\x00" and len(rom) == 24592, "iNES header: NROM-128, 24,592 bytes")
    v.check(chr_ == open(os.path.join(B, "art.chr"), "rb").read(), "CHR matches build/art.chr")

    spec = json.load(open(os.path.join(ROOT, "art", "art.json")))
    w, h, rows = read_png(os.path.join(ROOT, "art", "weapon.png"))
    fw = spec["sprites"]["weapon"]["frame"][0]
    pals = [[int(c, 16) for c in p] for p in spec["sprite_palettes"]]

    nes = Cart(rom, code)
    zp = lambda name, i=0: nes.ram[L[name] + i]

    def setzp(name, val, i=0):
        nes.ram[L[name] + i] = val

    def pose():
        """The weapon sprites in OAM as {(x, y): RGB}, relative to the frame."""
        out = {}
        for i in range(0, ENEMY, 4):
            y, t, at, x = nes.oam[i:i + 4]
            if y >= 0xEF:
                continue
            for py in range(8):
                for px in range(8):
                    sx, sy = 7 - px if at & 0x40 else px, 7 - py if at & 0x80 else py
                    c = (chr_[t * 16 + sy] >> (7 - sx) & 1) | (chr_[t * 16 + 8 + sy] >> (7 - sx) & 1) << 1
                    if c:
                        out.setdefault((x + px - WX, y + 1 + py - WY), rgb(nes.vram[0x3F10 + (at & 3) * 4 + c]))
        return out

    art = [{(x, y): rows[y][f * fw + x][:3] for y in range(h) for x in range(fw)
            if rows[y][f * fw + x][3] >= 128} for f in range(w // fw)]

    def shown():
        p = pose()
        return art.index(p) if p in art else None

    def crowded():
        lines = [0] * 256
        for i in range(0, 256, 4):
            for y in range(nes.oam[i] + 1, nes.oam[i] + 9):
                if nes.oam[i] < 0xEF:
                    lines[y] += 1
        return max(lines)

    try:
        nes.run_frames(40)
        v.check([list(nes.vram[0x3F11 + i * 4:0x3F14 + i * 4]) for i in range(4)] == pals,
                "sprite palettes match art.json")
        v.check(shown() == 0, "idle weapon matches frame 0 of the PNG")
        hud = bytes(nes.vram[0x2380:0x2394])
        v.check(hud[5:7] == b"\x09\x09" and hud[12:14] == b"\x04\x00", "HUD shows HP 99, AM 40")
        font = {c for i in range(36) for y in range(8) for c in [chr_[0x1008 + i * 16 + y]]}
        v.check(font == {0} and nes.vram[0x3F01] == nes.vram[0x3F05] != 0x0F, "HUD text is drawn in a visible colour")
        v.screenshot(nes, chr_, os.path.join(B, "art_shot_idle.png"))

        # Fire, one frame at a time
        seq, odd, held = [0], 0, 10
        ammo = zp("ammo")
        for i in range(60):
            nes.run_frames(1, v.BTN_B if i < held else 0)
            f = shown()
            if f is None:
                odd += 1
            elif f != seq[-1]:
                seq.append(f)
                v.screenshot(nes, chr_, os.path.join(B, f"art_shot_fire{len(seq) - 1}.png"))
        v.check(seq == [0, 1, 2, 3, 4, 3, 0], f"one shot plays the whole animation and ends idle (PNG frames {seq})")
        v.check(odd == 0, "every pose shown matches the PNG exactly")
        v.check(zp("ammo") == ammo - 1 and nes.noise_triggers == 1, "it costs one round and makes one gunshot")

        setzp("ammo", 0)
        nes.run_frames(10, v.BTN_B)
        nes.run_frames(6)
        v.check(shown() == 0 and zp("wstep") == 0, "firing with no ammo does not animate")

        # Bob while walking
        tops = set()
        for _ in range(60):
            nes.run_frames(1, v.BTN_UP)
            p = pose()
            tops.add((min(x for x, _ in p), min(y for _, y in p)))
        nes.run_frames(24)
        v.check(len(tops) >= 4, f"the weapon bobs while walking ({len(tops)} positions)")
        v.check(shown() == 0, "it returns to the centre when standing still")

        # Enemies share OAM with the weapon
        setzp("epos", 0x5D)                     # (it has walked off by now)
        setzp("sweepc", 0)
        setzp("pxh", 0xA8)
        setzp("pyh", 0x58)
        setzp("ang", 0)
        setzp("ammo", 40)
        nes.run_frames(24)
        v.check(all(nes.oam[ENEMY + 48 + i * 4] < 0xEF for i in range(6)), "an enemy ahead is drawn as 6 sprites")
        v.screenshot(nes, chr_, os.path.join(B, "art_shot_enemy.png"))
        most = 0
        for i in range(60):
            nes.run_frames(1, v.BTN_B if i % 24 < 10 else 0)
            most = max(most, crowded())
            if i == 12:
                v.screenshot(nes, chr_, os.path.join(B, "art_shot_hit.png"))
        v.check(zp("ehp") == 0, "two shots kill it")
        v.check(most <= 8, f"at most 8 sprites share a scanline with one enemy in view ({most})")

        # Restart redraws the weapon
        setzp("state", 1)
        nes.run_frames(10, v.BTN_A)
        nes.run_frames(24)
        v.check(zp("state") == 0 and zp("ammo") == 40 and shown() == 0, "A restarts with the weapon idle")

        # Walls against exact geometry, from random spots (fixed seed)
        rng = random.Random(1)
        cols = near = wrong = edges = 0
        ram_l, ram = v.load_labels(), v.NES(open(os.path.join(B, "doom_ram.bin"), "rb").read(), v.load_segments()["CODE"])
        ram.run_frames(40)
        time = [0, 0]
        cells = [(x, y) for y in range(16) for x in range(16) if LEVEL[y][x] in ".PE"]
        views = 150
        for _ in range(views):
            x, y = rng.choice(cells)
            px, py = (c * 4096 + rng.randrange(1024, 3072) for c in (x, y))
            ang = rng.randrange(64)
            for k, (m, lab) in enumerate(((ram, ram_l), (nes, L))):
                while m.pc != lab["sweep"]:
                    m.step()
                m.ram[lab["state"]] = 2             # freeze the game logic
                for name, val in (("pxl", px & 255), ("pxh", px >> 8), ("pyl", py & 255), ("pyh", py >> 8), ("ang", ang)):
                    m.ram[lab[name]] = val
                t0 = m.cycles
                m.step()
                while m.pc != lab["sweep"]:
                    m.step()
                time[k] += m.cycles - t0
            for c in range(32):
                want, plane = exact(px, py, ang, c)
                h = zp("colh", c)
                cols += 1
                wrong += nes.ram[L["colw"] + c] != plane
                near += abs(h - want) <= 1.5
                # topmost wall pixel in the middle of the column, on screen
                top = next((r * 8 + i for r in range(28) for i in range(8)
                            if chr_[0x1008 + nes.vram[0x2000 + r * 32 + c] * 16 + i] >> 4 & 1), 224)
                edges += abs(top - (112 - h)) <= 2
        v.check(wrong <= cols * 0.005, f"rays hit the right wall ({cols - wrong} of {cols} columns)")
        v.check(near >= cols * 0.99, f"wall heights within 1.5 pixels of exact ({near} of {cols})")
        v.check(edges >= cols * 0.99, f"wall edges on screen follow the heights ({edges} of {cols})")
        fr = [t / views / v.FRAME for t in time]
        v.check(fr[1] <= fr[0], f"no slower than the RAM edition (frames per sweep: RAM {fr[0]:.2f}, art {fr[1]:.2f})")
        v.check(nes.bad_vram_writes == 0, f"all PPU writes land in VBlank (latest at cycle {nes.max_vbl_used} of {v.VBL_LEN})")
    except v.Violation as ex:
        v.check(False, f"emulator violation: {ex}")
    if v.FAILS:
        print(f"FAILED: {len(v.FAILS)} check(s)")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
