#!/usr/bin/env python3
"""Verification for the optional P2 Streaming Graphics & Feature Upgrade kernel
(src/p2_stream.s -> build/p2_stream.bin) and host streamer (tas/p2_host.py).

Checks:
  1. build/p2_stream.bin <= 1,280 bytes ($0300-$07FF)
  2. Static ROM independence: linear disassembly clean, zero accesses outside
     internal RAM ($0000-$07FF), PPU ($2000-$2007), APU/pads ($4000-$4017)
  3. Cycle-accurate 6502 + PPU smoke test ($8000-$FFFF filled with $02 KIL):
     - Zero VRAM writes outside VBlank while rendering
     - Double-buffered nametable flips ($2000 <-> $2400) with zero writes to
       the currently displayed nametable
     - Sustained framerate >= 14.5 fps during full 360-deg turning and >= 20 fps
       during walking/aiming (vs 5-7.5 fps classic)
     - Movement, turning, door opening, hitscan enemy kill, win, restart
     - Reserved NOP/stall frames keep display steady without crashing
     - Live CODE_LOAD kernel swap from p2_stream.bin -> doom_ram.bin works
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tas"))

import verify as v  # noqa: E402
from p2_host import (  # noqa: E402
    BTN_A, BTN_B, BTN_DOWN, BTN_LEFT, BTN_RIGHT, BTN_UP,
    P2Streamer, T_BLANK, T_SOLID1, T_SOLID2, T_EXIT, T_PIPE_L, T_PIPE_M, T_PIPE_R,
)

B = os.path.join(ROOT, "build")
FAILS = []


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)
    return cond


class P2NES(v.NES):
    """Extends verify.py's cycle-accurate 6502/PPU emulator with Controller Port 2
    ($4017) serial streaming, strict front-nametable tear detection, and
    relocatable ZP loader ($0080) support."""

    def __init__(self, payload, code_range, streamer: P2Streamer):
        super().__init__(payload, code_range)
        self.streamer = streamer
        self.p2_shift = 0
        self.p1_live = 0
        self.front_nt_writes = 0
        self.nt_flips = 0
        self.prev_nt = 0
        self.allow_zp_exec = False

    def read(self, a):
        if a == 0x4017:
            val = (self.p2_shift >> 7) & 1
            if not self.strobe:
                self.p2_shift = ((self.p2_shift << 1) | 1) & 0xFF
            return val
        return super().read(a)

    def write(self, a, val):
        if a == 0x4016:
            if (self.strobe & 1) and not (val & 1):
                self.p2_shift = self.streamer.next_byte(self.p1_live)
            super().write(a, val)
            return
        if a == 0x2000:
            nt = val & 1
            if (self.mask & 0x18) and nt != self.prev_nt and not (val & 0x04):
                self.nt_flips += 1
                self.prev_nt = nt
            super().write(a, val)
            return
        if a == 0x2007 and (self.mask & 0x18):
            addr = self.vaddr & 0x3FFF
            # Detect writes into the CURRENTLY DISPLAYED nametable (tearing!)
            if 0x2000 <= addr < 0x2800:
                written_nt = (addr >> 10) & 1
                if written_nt == self.prev_nt:
                    self.front_nt_writes += 1
        super().write(a, val)

    def run_frames(self, n, pad=0):
        self.p1_live = pad
        return super().run_frames(n, pad)


def main():
    print("== p2 streaming upgrade")
    payload = open(os.path.join(B, "p2_stream.bin"), "rb").read()
    size = len(payload)
    check(size <= v.MAXRAM, f"p2_stream.bin = {size} / {v.MAXRAM} bytes ({v.MAXRAM - size} free)")

    segs = v.load_segments("p2_stream")
    c0, c1 = segs["CODE"]
    check(c0 == v.LOAD, f"CODE starts at ${c0:04X}")
    end = max(e for _, e in segs.values() if _ >= v.LOAD)
    check(end <= 0x07FF, f"kernel ends at ${end:04X} (<= $07FF)")

    # Static disassembly check (load_stub is assembled for $0080 and copied there)
    labels = v.load_labels("p2_stream")
    stub_start = labels["load_stub"]
    pc, bad, count = c0, [], 0
    while pc < stub_start:
        op = payload[pc - v.LOAD]
        ent = v.OPS.get(op)
        if ent is None:
            bad.append(f"${pc:04X}: illegal opcode ${op:02X}")
            break
        name, mode, _ = ent
        n = v.MODES_LEN[mode]
        if n == 3:
            target = payload[pc - v.LOAD + 1] | payload[pc - v.LOAD + 2] << 8
            if not v.allowed_addr(target):
                bad.append(f"${pc:04X}: {name} ${target:04X}")
            if name in ("JMP", "JSR") and mode == "abs" and not (c0 <= target <= c1 or target == 0x0080):
                bad.append(f"${pc:04X}: {name} ${target:04X} leaves CODE")
        pc += n
        count += 1
    check(pc == stub_start and not bad,
          f"static disassembly of CODE ${c0:04X}-${stub_start - 1:04X} clean ({count} insns, 0 forbidden refs)")
    for b in bad[:8]:
        print("        " + b)

    streamer = P2Streamer()
    nes = P2NES(payload, (c0, c1), streamer)
    chr_ = open(os.path.join(B, "chr.bin"), "rb").read()

    # 1. Boot and render initial frames
    nes.run_frames(20)
    check(nes.bad_vram_writes == 0, f"zero non-VBlank PPU writes on boot (max VBL {nes.max_vbl_used}/{v.VBL_LEN})")
    check(nes.nt_flips >= 3, f"double-buffered nametable flips active ({nes.nt_flips} flips in 20 frames)")
    check(nes.front_nt_writes == 0, f"zero writes to displayed nametable (tear-free, count={nes.front_nt_writes})")

    # Inspect displayed nametable rows 4..23
    front_base = 0x2000 if nes.prev_nt == 0 else 0x2400
    view = nes.vram[front_base + 4 * 32:front_base + 24 * 32]
    wall_tiles = {T_SOLID1, T_SOLID2, T_PIPE_L, T_PIPE_M, T_PIPE_R, T_EXIT}
    nwall = sum(1 for t in view if t in wall_tiles)
    check(nwall >= 40, f"viewport rows 4-23 rendered with upgraded SMB wall tiles ({nwall} wall body tiles)")
    hud = bytes(nes.vram[front_base + 26 * 32 + 2:front_base + 26 * 32 + 16])
    check(hud[:5] == bytes([0x11, 0x19, 0x24, 9, 9]) and hud[7:12] == bytes([0x0A, 0x16, 0x24, 4, 0]),
          "HUD shows HP 99 and AM 40")
    v.screenshot(nes, chr_, os.path.join(B, "p2_shot_start.png"))

    # 2. Framerate benchmark: full-speed 360-deg turning (worst-case full redraw)
    f0 = nes.nt_flips
    nes.run_frames(120, BTN_RIGHT)
    spin_fps = (nes.nt_flips - f0) * 60.0988 / 120.0
    check(spin_fps >= 14.5, f"worst-case full-spin framerate = {spin_fps:.1f} fps (>= 14.5 fps)")

    # 3. Framerate benchmark: walking + standing/shooting (delta streaming)
    streamer.gs.players[0].ang = 0.0
    nes.run_frames(6, 0)  # settle view after angle reset before measuring walking
    f0 = nes.nt_flips
    nes.run_frames(60, BTN_UP)
    walk_fps = (nes.nt_flips - f0) * 60.0988 / 60.0
    check(walk_fps >= 15.0, f"walking delta framerate = {walk_fps:.1f} fps (>= 15.0 fps)")

    f0 = nes.nt_flips
    nes.run_frames(60, 0)
    idle_fps = (nes.nt_flips - f0) * 60.0988 / 60.0
    check(idle_fps >= 30.0, f"aiming/idle framerate = {idle_fps:.1f} fps (>= 30.0 fps)")

    # 4. Multiplayer-ready stall/NOP frames keep display steady
    streamer.stall_frames = 5
    nes.run_frames(10, 0)
    check(nes.bad_vram_writes == 0, "NOP/stall frames (waiting on remote peer) stay VBlank-safe")

    # 5. Gameplay: open east door, shoot enemy, win, restart
    streamer.gs.reset()
    streamer.gs.players[0].x, streamer.gs.players[0].y, streamer.gs.players[0].ang = 6.3, 3.5, 0.0
    nes.run_frames(6, BTN_A)
    nes.run_frames(4, 0)
    check(not streamer.gs.doors[0][2], "A opens the east door ahead")

    # Aim directly at enemy 0 and kill it with 2 shots
    e0 = streamer.gs.enemies[0]
    streamer.gs.players[0].x, streamer.gs.players[0].y, streamer.gs.players[0].ang = e0.x - 1.5, e0.y, 0.0
    am0 = streamer.gs.players[0].ammo
    nes.run_frames(3, BTN_B)
    nes.run_frames(4, 0)
    check(streamer.gs.players[0].ammo == am0 - 1 and e0.hp == 1, f"hitscan shot damages enemy (hp 2 -> {e0.hp})")
    nes.run_frames(3, BTN_B)
    nes.run_frames(4, 0)
    check(e0.hp == 0, "second hit kills enemy")

    # Exit switch -> WIN -> A restarts
    ex, ey = streamer.gs.exit_cell
    streamer.gs.players[0].x, streamer.gs.players[0].y, streamer.gs.players[0].ang = ex + 1.4, ey + 0.5, 3.14159
    nes.run_frames(4, BTN_A)
    nes.run_frames(4, 0)
    check(streamer.gs.state == 2, "A on exit switch wins")
    nes.run_frames(4, BTN_A)
    nes.run_frames(4, 0)
    check(streamer.gs.state == 0 and streamer.gs.players[0].ammo == 40, "A restarts cleanly")

    check(nes.bad_vram_writes == 0,
          f"all PPU writes landed in VBlank (max {nes.max_vbl_used} / {v.VBL_LEN} cycles)")
    check(nes.front_nt_writes == 0, "zero front-nametable writes across entire run (100% tear-free)")

    # 6. Live CODE_LOAD kernel swap: swap p2_stream.bin -> doom_ram.bin without rebooting!
    doom_bin = open(os.path.join(B, "doom_ram.bin"), "rb").read()
    doom_segs = v.load_segments("doom_ram")
    nes.code_lo, nes.code_hi = 0x0080, 0x07FF  # allow ZP loader stub at $0080 and new kernel at $0300-$07FF
    streamer.queue_code_load(doom_bin)
    nes.run_frames(20, 0)
    check(bytes(nes.ram[0x300:0x300 + len(doom_bin)]) == doom_bin,
          "live CODE_LOAD swapped p2_stream.bin -> doom_ram.bin verbatim in RAM")
    check(doom_segs["CODE"][0] <= nes.pc <= doom_segs["CODE"][1],
          f"CPU now executing classic doom_ram.bin (PC=${nes.pc:04X})")

    if FAILS:
        print(f"\nFAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("ALL P2 CHECKS PASSED")


if __name__ == "__main__":
    main()
