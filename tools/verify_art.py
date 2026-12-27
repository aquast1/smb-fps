#!/usr/bin/env python3
"""Verification for the art edition cartridge (build/hangar-breach.nes).

Boots the cartridge from its reset vector in verify.py's emulator and checks
that it plays like the RAM edition (same walls from the same positions), that
every weapon pose on screen matches art/weapon.png pixel for pixel, and that
the firing animation, bob, sprite limits and VBlank timing hold.

Writes build/art_shot_*.png.
"""
import json
import os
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

        # Same view as the RAM edition, from every open cell
        RL = v.load_labels()
        ram = v.NES(open(os.path.join(B, "doom_ram.bin"), "rb").read(), v.load_segments()["CODE"])
        ram.run_frames(40)
        level = [ln.strip() for ln in open(os.path.join(ROOT, "src", "hangar.map"))
                 if len(ln.strip()) == 16 and set(ln.strip()) <= set("#.DXEP")]
        views = differ = 0
        time = [0, 0]
        for n, (y, x) in enumerate((y, x) for y in range(16) for x in range(16) if level[y][x] in ".PE"):
            got = []
            for k, (m, lab) in enumerate(((ram, RL), (nes, L))):
                while m.pc != lab["sweep"]:
                    m.step()
                m.ram[lab["state"]] = 2             # freeze the game logic
                for name, val in (("pxh", x << 4 | 8), ("pyh", y << 4 | 8), ("ang", n * 5 & 63)):
                    m.ram[lab[name]] = val
                t0 = m.cycles
                m.step()
                while m.pc != lab["sweep"]:
                    m.step()
                time[k] += m.cycles - t0
                got.append(bytes(m.ram[lab["colh"]:lab["colh"] + 32] + m.ram[lab["colt"]:lab["colt"] + 32]))
            views += 1
            differ += got[0] != got[1]
        v.check(differ == 0, f"walls match the RAM edition in {views} views")
        fr = [t / views / v.FRAME for t in time]
        v.check(fr[1] <= fr[0] + 0.01, f"it is no slower (frames per sweep: RAM {fr[0]:.2f}, art {fr[1]:.2f})")
        v.check(nes.bad_vram_writes == 0, f"all PPU writes land in VBlank (latest at cycle {nes.max_vbl_used} of {v.VBL_LEN})")
    except v.Violation as ex:
        v.check(False, f"emulator violation: {ex}")
    if v.FAILS:
        print(f"FAILED: {len(v.FAILS)} check(s)")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
