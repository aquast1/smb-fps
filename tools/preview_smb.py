#!/usr/bin/env python3
"""Preview the RAM payload on top of the real Super Mario Bros. CHR-ROM.

Runs build/doom_ram.bin in the verify.py 6502/PPU model, renders every frame
with SMB's 8 KB CHR-ROM (read from the user's own ROM file, in memory only),
drives a scripted demo (turning, walking to a door and opening it, walking to
an enemy and shooting it) and writes:

  build/smb_shot_start.png   first full view (all PNGs 512x480)
  build/smb_shot_door.png    closed door (SMB pipe tiles) straight ahead
  build/smb_shot_enemy.png   enemy (SMB Koopa Troopa) in the crosshair
  build/smb_shot_fire.png    muzzle flash while shooting it
  build/smb_preview.mp4      the whole demo, 60 fps, 512x480 nearest neighbour

The ROM is never modified or copied: only its CHR bytes are read into memory,
and everything rendered with them stays in build/ (gitignored).

Usage: preview_smb.py [--rom PATH] [--no-video]
       (default ROM: $SMB_ROM, else ~/.local/share/smb-doom/smb.nes)
"""
import argparse
import os
import struct
import subprocess
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verify as v  # noqa: E402

B = v.B
SCALE = 2
W, H = 256 * SCALE, 240 * SCALE
RGB = [bytes(((h >> 16) & 255, (h >> 8) & 255, h & 255)) for h in v.NES_RGB]


def load_smb_chr(path):
    rom = open(path, "rb").read()
    if rom[:4] != b"NES\x1a":
        sys.exit(f"{path}: not an iNES file")
    prg, chrn, mapper = rom[4], rom[5], (rom[6] >> 4) | (rom[7] & 0xF0)
    if (prg, chrn, mapper) != (2, 1, 0):
        sys.exit(f"{path}: expected NROM-256 (2x16 KB PRG, 1x8 KB CHR, mapper 0), got "
                 f"{prg}x16 KB PRG, {chrn}x8 KB CHR, mapper {mapper}")
    off = 16 + (512 if rom[6] & 4 else 0) + prg * 0x4000
    chr_ = bytes(rom[off:off + 0x2000])
    if len(chr_) != 0x2000:
        sys.exit(f"{path}: truncated CHR-ROM")
    return chr_


def write_png(path, rgb, w, h):
    stride = w * 3
    raw = b"".join(b"\0" + bytes(rgb[y * stride:(y + 1) * stride]) for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


class Renderer:
    """NES frame -> SCALE x nearest-neighbour RGB bytearray (W x H)."""

    def __init__(self, chr_):
        self.chr = chr_
        self.bg_cache = {}
        self.pix_cache = {}

    def pix(self, table, t):
        key = (table, t)
        p = self.pix_cache.get(key)
        if p is None:
            o, c = table + t * 16, self.chr
            p = [[((c[o + y] >> (7 - x)) & 1) | (((c[o + 8 + y] >> (7 - x)) & 1) << 1) for x in range(8)]
                 for y in range(8)]
            self.pix_cache[key] = p
        return p

    def bg_rows(self, table, t, cols):
        key = (table, t, cols)
        rows = self.bg_cache.get(key)
        if rows is None:
            rows = [b"".join(cols[c] * SCALE for c in r) for r in self.pix(table, t)]
            self.bg_cache[key] = rows
        return rows

    def frame(self, nes):
        pal = [RGB[c & 0x3F] for c in nes.vram[0x3F00:0x3F20]]
        bgt = 0x1000 if nes.ctrl & 0x10 else 0
        spt = 0x1000 if nes.ctrl & 0x08 else 0
        fb = bytearray(pal[0] * (W * H))
        stride, tw = W * 3, 8 * SCALE * 3
        if nes.mask & 0x08:
            for ty in range(30):
                for tx in range(32):
                    t = nes.vram[0x2000 + ty * 32 + tx]
                    at = nes.vram[0x23C0 + (ty // 4) * 8 + tx // 4]
                    p = (at >> (((ty & 2) << 1) | (tx & 2))) & 3
                    rows = self.bg_rows(bgt, t, (pal[0], pal[p * 4 + 1], pal[p * 4 + 2], pal[p * 4 + 3]))
                    base = ty * 8 * SCALE * stride + tx * tw
                    for y, row in enumerate(rows):
                        for k in range(SCALE):
                            o = base + (y * SCALE + k) * stride
                            fb[o:o + tw] = row
        if nes.mask & 0x10:
            for i in range(63, -1, -1):
                sy, t, at, sx = nes.oam[i * 4:i * 4 + 4]
                if sy >= 0xEF:
                    continue
                p = 16 + (at & 3) * 4
                px = self.pix(spt, t)
                for y in range(8):
                    yy = sy + 1 + y
                    if yy >= 240:
                        break
                    r = px[7 - y if at & 0x80 else y]
                    for x in range(8):
                        c = r[7 - x if at & 0x40 else x]
                        if not c or sx + x >= 256:
                            continue
                        col = pal[p + c] * SCALE
                        for k in range(SCALE):
                            o = (yy * SCALE + k) * stride + (sx + x) * SCALE * 3
                            fb[o:o + 3 * SCALE] = col
        return fb


class Demo:
    def __init__(self, nes, labels, renderer, video):
        self.nes, self.L, self.r, self.video = nes, labels, renderer, video
        self.last = None

    def zp(self, name, i=0):
        return self.nes.ram[self.L[name] + i]

    def step(self, buttons=0):
        self.nes.run_frames(1, buttons)
        self.last = self.r.frame(self.nes)
        if self.video:
            self.video.stdin.write(self.last)

    def run(self, n, buttons=0):
        for _ in range(n):
            self.step(buttons)

    def until(self, cond, buttons, limit=600):
        for _ in range(limit):
            if cond():
                return
            self.step(buttons)
        sys.exit(f"demo step timed out (pos x ${self.zp('pxh'):02X} y ${self.zp('pyh'):02X}, angle {self.zp('ang')})")

    def turn_to(self, ang):
        """Hold Left/Right while far from the target, then tap: input is
        sampled per sweep, so holding to the last step would overshoot."""
        for _ in range(64):
            diff = (ang - self.zp("ang")) & 63
            if diff == 0:
                self.run(24)            # a queued step may still land; let it draw
                if self.zp("ang") & 63 == ang:
                    return
                continue
            btn = v.BTN_RIGHT if diff < 32 else v.BTN_LEFT
            far = min(diff, 64 - diff) > 4
            a0 = self.zp("ang")
            # tap: hold until the payload has read it (joy is A..Right = bit 7..0)
            self.until(lambda: self.zp("joy") & int(f"{btn:08b}"[::-1], 2) or self.zp("ang") != a0, btn, 60)
            self.until(lambda: self.zp("ang") != a0, btn if far else 0, 60)
        sys.exit("demo: could not reach angle")

    def press(self, btn):
        self.run(10, btn)
        self.run(14)

    def shot(self, name):
        path = os.path.join(B, name)
        write_png(path, self.last, W, H)
        print(f"  wrote {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", default=os.environ.get("SMB_ROM") or
                    os.path.expanduser("~/.local/share/smb-doom/smb.nes"))
    ap.add_argument("--no-video", action="store_true")
    args = ap.parse_args()
    if not os.path.isfile(args.rom):
        sys.exit(f"SMB ROM not found: {args.rom} (set SMB_ROM=...)")
    chr_ = load_smb_chr(args.rom)

    payload = open(os.path.join(B, "doom_ram.bin"), "rb").read()
    labels, segs = v.load_labels(), v.load_segments()
    nes = v.NES(payload, segs["CODE"])
    video = None
    mp4 = os.path.join(B, "smb_preview.mp4")
    if not args.no_video:
        video = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", "60", "-i", "-",
             "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-tune", "animation",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", mp4],
            stdin=subprocess.PIPE)
    d = Demo(nes, labels, Renderer(chr_), video)
    try:
        d.run(60)                                       # first sweeps draw the view
        d.shot("smb_shot_start.png")
        d.turn_to(56)                                   # look around: left ...
        d.run(20)
        d.turn_to(8)                                    # ... right ...
        d.run(20)
        d.turn_to(0)                                    # ... and back east
        d.until(lambda: d.zp("pxh") >= 0x60, v.BTN_UP)  # walk up to the door
        d.run(60, v.BTN_UP)                             # (blocked by it)
        d.run(30)
        d.shot("smb_shot_door.png")
        d.press(v.BTN_A)                                # open it
        d.run(30)
        d.until(lambda: d.zp("pxh") >= 0x88, v.BTN_UP)  # through the doorway
        d.turn_to(16)                                   # face south
        d.until(lambda: d.zp("pyh") >= 0x58, v.BTN_UP)  # down to row 5
        d.turn_to(0)                                    # face east: Koopa ahead
        d.until(lambda: d.zp("pxh") >= 0x98, v.BTN_UP)
        d.run(30)
        d.shot("smb_shot_enemy.png")
        e0 = d.zp("ehp")
        d.run(3, v.BTN_B)                               # fire: grab the flash
        d.until(lambda: nes.oam[16] < 0xEF, 0, 60)      # flash sprites shown
        d.run(2)
        d.shot("smb_shot_fire.png")
        d.run(30)
        d.press(v.BTN_B)                                # second hit kills it
        d.run(60)
        print(f"  enemy hp {e0} -> {d.zp('ehp')}, player hp {d.zp('hp')}, ammo {d.zp('ammo')}, "
              f"{nes.frame} frames")
        if d.zp("ehp") != 0:
            sys.exit("demo: the enemy did not die")
    except v.Violation as ex:
        sys.exit(f"emulator violation: {ex}")
    finally:
        if video:
            video.stdin.close()
            video.wait()
    if video:
        if video.returncode:
            sys.exit("ffmpeg failed")
        print(f"  wrote {mp4} ({nes.frame} frames at 60 fps, {W}x{H})")


if __name__ == "__main__":
    main()
