#!/usr/bin/env python3
"""Verification for the RAM-resident payload and the NROM test cartridge.

1. build/doom_ram.bin size <= 1,280 bytes
2. build/smb-doom.nes iNES header (mapper 0, 1x16 KB PRG, 1x8 KB CHR, 24,592 B)
3. ROM independence (static): every absolute operand in the CODE segment
   targets internal RAM, PPU, APU/controller registers - never $0800+ RAM
   mirrors, cartridge space or $8000-$FFFF
4. Functional smoke test: a small 6502 + PPU + controller emulator loads the
   payload at $0300 with $8000-$FFFF filled with $02 (KIL), runs it, drives
   the pad and checks rendering, movement, turning, shooting, doors, enemy
   damage, the exit/win state and restart. Any access outside the allowed
   address map, any illegal opcode, any PC outside the payload's CODE, or a
   VRAM write outside VBlank while rendering fails the test.

Writes build/shot_*.png screenshots of key moments.
"""
import os
import re
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_chr import parse_inc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = os.path.join(ROOT, "build")
MAXRAM = 1280
LOAD = 0x0300

FAILS = []


def check(cond, msg):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)
    return cond


# ---------------------------------------------------------------- opcodes
MODES_LEN = {"imp": 1, "acc": 1, "imm": 2, "zp": 2, "zpx": 2, "zpy": 2, "izx": 2,
             "izy": 2, "rel": 2, "abs": 3, "abx": 3, "aby": 3, "ind": 3}
OPS = {}
_alu = ["ORA", "AND", "EOR", "ADC", "STA", "LDA", "CMP", "SBC"]
_alu_modes = [("izx", 6), ("zp", 3), ("imm", 2), ("abs", 4), ("izy", 5), ("zpx", 4), ("aby", 4), ("abx", 4)]
for a, name in enumerate(_alu):
    for b, (mode, cyc) in enumerate(_alu_modes):
        if name == "STA" and mode == "imm":
            continue
        if name == "STA" and mode in ("izy", "aby", "abx"):
            cyc += 1
        OPS[(a << 5) | (b << 2) | 1] = (name, mode, cyc)
for name, base in (("ASL", 0x00), ("ROL", 0x20), ("LSR", 0x40), ("ROR", 0x60)):
    OPS[base + 0x0A] = (name, "acc", 2)
    OPS[base + 0x06] = (name, "zp", 5)
    OPS[base + 0x16] = (name, "zpx", 6)
    OPS[base + 0x0E] = (name, "abs", 6)
    OPS[base + 0x1E] = (name, "abx", 7)
for name, op in (("BPL", 0x10), ("BMI", 0x30), ("BVC", 0x50), ("BVS", 0x70),
                 ("BCC", 0x90), ("BCS", 0xB0), ("BNE", 0xD0), ("BEQ", 0xF0)):
    OPS[op] = (name, "rel", 2)
OPS.update({
    0x24: ("BIT", "zp", 3), 0x2C: ("BIT", "abs", 4), 0x00: ("BRK", "imp", 7),
    0x18: ("CLC", "imp", 2), 0xD8: ("CLD", "imp", 2), 0x58: ("CLI", "imp", 2),
    0xB8: ("CLV", "imp", 2), 0x38: ("SEC", "imp", 2), 0xF8: ("SED", "imp", 2),
    0x78: ("SEI", "imp", 2), 0xE0: ("CPX", "imm", 2), 0xE4: ("CPX", "zp", 3),
    0xEC: ("CPX", "abs", 4), 0xC0: ("CPY", "imm", 2), 0xC4: ("CPY", "zp", 3),
    0xCC: ("CPY", "abs", 4), 0xC6: ("DEC", "zp", 5), 0xD6: ("DEC", "zpx", 6),
    0xCE: ("DEC", "abs", 6), 0xDE: ("DEC", "abx", 7), 0xE6: ("INC", "zp", 5),
    0xF6: ("INC", "zpx", 6), 0xEE: ("INC", "abs", 6), 0xFE: ("INC", "abx", 7),
    0xCA: ("DEX", "imp", 2), 0x88: ("DEY", "imp", 2), 0xE8: ("INX", "imp", 2),
    0xC8: ("INY", "imp", 2), 0x4C: ("JMP", "abs", 3), 0x6C: ("JMP", "ind", 5),
    0x20: ("JSR", "abs", 6), 0x60: ("RTS", "imp", 6), 0x40: ("RTI", "imp", 6),
    0xA2: ("LDX", "imm", 2), 0xA6: ("LDX", "zp", 3), 0xB6: ("LDX", "zpy", 4),
    0xAE: ("LDX", "abs", 4), 0xBE: ("LDX", "aby", 4), 0xA0: ("LDY", "imm", 2),
    0xA4: ("LDY", "zp", 3), 0xB4: ("LDY", "zpx", 4), 0xAC: ("LDY", "abs", 4),
    0xBC: ("LDY", "abx", 4), 0xEA: ("NOP", "imp", 2), 0x48: ("PHA", "imp", 3),
    0x08: ("PHP", "imp", 3), 0x68: ("PLA", "imp", 4), 0x28: ("PLP", "imp", 4),
    0x86: ("STX", "zp", 3), 0x96: ("STX", "zpy", 4), 0x8E: ("STX", "abs", 4),
    0x84: ("STY", "zp", 3), 0x94: ("STY", "zpx", 4), 0x8C: ("STY", "abs", 4),
    0xAA: ("TAX", "imp", 2), 0xA8: ("TAY", "imp", 2), 0xBA: ("TSX", "imp", 2),
    0x8A: ("TXA", "imp", 2), 0x9A: ("TXS", "imp", 2), 0x98: ("TYA", "imp", 2),
})


def allowed_addr(a):
    return a < 0x0800 or 0x2000 <= a <= 0x2007 or 0x4000 <= a <= 0x4017


# ---------------------------------------------------------------- build info
def load_labels(name="doom_ram"):
    labels = {}
    for line in open(os.path.join(B, name + ".lbl")):
        parts = line.split()
        if len(parts) == 3 and parts[0] == "al":
            labels[parts[2].lstrip(".")] = int(parts[1], 16)
    return labels


def load_segments(name="doom_ram"):
    segs = {}
    text = open(os.path.join(B, name + ".map")).read()
    for m in re.finditer(r"^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})", text, re.M):
        segs[m.group(1)] = (int(m.group(2), 16), int(m.group(3), 16))
    return segs


# ---------------------------------------------------------------- emulator
class Violation(Exception):
    pass


FRAME = 29781          # CPU cycles per NTSC frame
VBL_START = 27394      # cycle within frame where VBlank begins (scanline 241)
VBL_LEN = 2273         # 20 scanlines


class NES:
    def __init__(self, payload, code_range):
        self.ram = bytearray(0x800)
        self.ram[LOAD:LOAD + len(payload)] = payload
        self.rom = bytearray([0x02]) * 0x8000       # KIL sentinels
        self.vram = bytearray(0x4000)
        self.oam = bytearray(256)
        self.code_lo, self.code_hi = code_range
        self.a = self.x = self.y = 0
        self.sp = 0xFD
        self.pc = LOAD
        self.c = self.z = self.v = self.n = self.d = 0
        self.i = 1
        self.cycles = 0
        self.next_vbl = VBL_START
        self.next_vbl_end = VBL_START + VBL_LEN
        self.vbl = False
        self.frame = 0
        self.ctrl = self.mask = 0
        self.latch = 0
        self.vaddr = 0
        self.oamaddr = 0
        self.buttons = 0
        self.shift = 0
        self.strobe = 0
        self.apu = {}
        self.noise_triggers = 0
        self.bad_vram_writes = 0
        self.vram_writes = 0
        self.max_vbl_used = 0
        self.vbl_entry = None

    # ---- bus
    def in_vblank(self):
        return (self.cycles - VBL_START) % FRAME < VBL_LEN

    def read(self, a):
        if a < 0x0800:
            return self.ram[a]
        if 0x2000 <= a <= 0x2007:
            r = a & 7
            if r == 2:
                v = 0x80 if self.vbl else 0
                self.vbl = False
                self.latch = 0
                return v
            if r == 7:
                v = self.vram[self.vaddr & 0x3FFF]
                self.vaddr += 32 if self.ctrl & 4 else 1
                return v
            return 0
        if a == 0x4016:
            if self.strobe:
                return 0x40 | (self.buttons & 1)
            v = self.shift & 1
            self.shift = (self.shift >> 1) | 0x80
            return 0x40 | v
        if 0x4000 <= a <= 0x4017:
            return 0
        raise Violation(f"read ${a:04X} at PC ${self.pc:04X}")

    def write(self, a, v):
        if a < 0x0800:
            self.ram[a] = v
            return
        if 0x2000 <= a <= 0x2007:
            r = a & 7
            if r == 0:
                self.ctrl = v
            elif r == 1:
                self.mask = v
            elif r == 3:
                self.oamaddr = v
            elif r == 4:
                self.oam[self.oamaddr] = v
                self.oamaddr = (self.oamaddr + 1) & 0xFF
            elif r == 5:
                self.latch ^= 1
            elif r == 6:
                if self.latch == 0:
                    self.vaddr = (v & 0x3F) << 8 | (self.vaddr & 0xFF)
                else:
                    self.vaddr = (self.vaddr & 0xFF00) | v
                self.latch ^= 1
                self._vram_access()
            elif r == 7:
                self._vram_access()
                addr = self.vaddr & 0x3FFF
                if addr >= 0x3F00:
                    addr = 0x3F00 | (addr & 0x1F)
                    if addr & 0x13 == 0x10:
                        addr &= ~0x10
                self.vram[addr] = v
                self.vram_writes += 1
                self.vaddr += 32 if self.ctrl & 4 else 1
            return
        if a == 0x4014:
            if v >= 0x08:
                raise Violation(f"OAM DMA from page ${v:02X}")
            self.oam[:] = self.ram[v << 8:(v << 8) + 256]
            self.cycles += 513
            self._vram_access()
            return
        if a == 0x4016:
            self.strobe = v & 1
            if self.strobe:
                self.shift = self.buttons
            return
        if 0x4000 <= a <= 0x4017:
            self.apu[a] = v
            if a == 0x400F:
                self.noise_triggers += 1
            return
        raise Violation(f"write ${a:04X} at PC ${self.pc:04X}")

    def _vram_access(self):
        if self.mask & 0x18:
            if not self.in_vblank():
                self.bad_vram_writes += 1
            else:
                used = (self.cycles - VBL_START) % FRAME
                self.max_vbl_used = max(self.max_vbl_used, used)

    # ---- cpu helpers
    def push(self, v):
        self.ram[0x100 | self.sp] = v
        self.sp = (self.sp - 1) & 0xFF

    def pull(self):
        self.sp = (self.sp + 1) & 0xFF
        return self.ram[0x100 | self.sp]

    def getp(self):
        return (self.n << 7) | (self.v << 6) | 0x20 | (self.d << 3) | (self.i << 2) | (self.z << 1) | self.c

    def setp(self, p):
        self.n, self.v, self.d = p >> 7 & 1, p >> 6 & 1, p >> 3 & 1
        self.i, self.z, self.c = p >> 2 & 1, p >> 1 & 1, p & 1

    def nz(self, v):
        self.z = int(v == 0)
        self.n = v >> 7
        return v

    def step(self):
        pc = self.pc
        if not (self.code_lo <= pc <= self.code_hi):
            raise Violation(f"PC ${pc:04X} outside payload CODE")
        op = self.read(pc)
        ent = OPS.get(op)
        if ent is None:
            raise Violation(f"illegal opcode ${op:02X} at ${pc:04X}")
        name, mode, cyc = ent
        rd = self.read
        addr = None
        if mode == "imm":
            addr = pc + 1
        elif mode == "zp":
            addr = rd(pc + 1)
        elif mode == "zpx":
            addr = (rd(pc + 1) + self.x) & 0xFF
        elif mode == "zpy":
            addr = (rd(pc + 1) + self.y) & 0xFF
        elif mode in ("abs", "abx", "aby", "ind"):
            base = rd(pc + 1) | rd(pc + 2) << 8
            if mode == "abs":
                addr = base
            elif mode == "ind":
                addr = rd(base) | rd((base & 0xFF00) | ((base + 1) & 0xFF)) << 8
            else:
                addr = (base + (self.x if mode == "abx" else self.y)) & 0xFFFF
                if (addr ^ base) & 0xFF00 and name in ("LDA", "LDX", "LDY", "ORA", "AND", "EOR", "ADC", "SBC", "CMP"):
                    cyc += 1
        elif mode == "izx":
            p = (rd(pc + 1) + self.x) & 0xFF
            addr = self.ram[p] | self.ram[(p + 1) & 0xFF] << 8
        elif mode == "izy":
            p = rd(pc + 1)
            base = self.ram[p] | self.ram[(p + 1) & 0xFF] << 8
            addr = (base + self.y) & 0xFFFF
        self.pc = (pc + MODES_LEN[mode]) & 0xFFFF
        getattr(self, "op_" + name)(addr, mode)
        if mode == "rel" and self.branch_taken:
            cyc += 1
        self.cycles += cyc
        if self.cycles >= self.next_vbl:
            self.vbl = True
            self.frame += 1
            self.next_vbl += FRAME
        if self.cycles >= self.next_vbl_end:
            self.vbl = False
            self.next_vbl_end += FRAME

    # ---- ops
    def _val(self, addr, mode):
        return self.a if mode == "acc" else self.read(addr)

    def _store(self, addr, mode, v):
        if mode == "acc":
            self.a = v
        else:
            self.write(addr, v)

    def op_LDA(self, a, m): self.a = self.nz(self.read(a))
    def op_LDX(self, a, m): self.x = self.nz(self.read(a))
    def op_LDY(self, a, m): self.y = self.nz(self.read(a))
    def op_STA(self, a, m): self.write(a, self.a)
    def op_STX(self, a, m): self.write(a, self.x)
    def op_STY(self, a, m): self.write(a, self.y)
    def op_ORA(self, a, m): self.a = self.nz(self.a | self.read(a))
    def op_AND(self, a, m): self.a = self.nz(self.a & self.read(a))
    def op_EOR(self, a, m): self.a = self.nz(self.a ^ self.read(a))

    def op_ADC(self, a, m):
        v = self.read(a)
        r = self.a + v + self.c
        self.v = int(((self.a ^ r) & (v ^ r) & 0x80) != 0)
        self.c = int(r > 0xFF)
        self.a = self.nz(r & 0xFF)

    def op_SBC(self, a, m):
        v = self.read(a) ^ 0xFF
        r = self.a + v + self.c
        self.v = int(((self.a ^ r) & (v ^ r) & 0x80) != 0)
        self.c = int(r > 0xFF)
        self.a = self.nz(r & 0xFF)

    def _cmp(self, reg, a):
        v = self.read(a)
        self.c = int(reg >= v)
        self.nz((reg - v) & 0xFF)

    def op_CMP(self, a, m): self._cmp(self.a, a)
    def op_CPX(self, a, m): self._cmp(self.x, a)
    def op_CPY(self, a, m): self._cmp(self.y, a)

    def op_BIT(self, a, m):
        v = self.read(a)
        self.z = int((self.a & v) == 0)
        self.n, self.v = v >> 7 & 1, v >> 6 & 1

    def op_ASL(self, a, m):
        v = self._val(a, m)
        self.c = v >> 7
        self._store(a, m, self.nz((v << 1) & 0xFF))

    def op_LSR(self, a, m):
        v = self._val(a, m)
        self.c = v & 1
        self._store(a, m, self.nz(v >> 1))

    def op_ROL(self, a, m):
        v = self._val(a, m)
        r = ((v << 1) | self.c) & 0xFF
        self.c = v >> 7
        self._store(a, m, self.nz(r))

    def op_ROR(self, a, m):
        v = self._val(a, m)
        r = (v >> 1) | (self.c << 7)
        self.c = v & 1
        self._store(a, m, self.nz(r))

    def op_INC(self, a, m): self.write(a, self.nz((self.read(a) + 1) & 0xFF))
    def op_DEC(self, a, m): self.write(a, self.nz((self.read(a) - 1) & 0xFF))
    def op_INX(self, a, m): self.x = self.nz((self.x + 1) & 0xFF)
    def op_INY(self, a, m): self.y = self.nz((self.y + 1) & 0xFF)
    def op_DEX(self, a, m): self.x = self.nz((self.x - 1) & 0xFF)
    def op_DEY(self, a, m): self.y = self.nz((self.y - 1) & 0xFF)
    def op_TAX(self, a, m): self.x = self.nz(self.a)
    def op_TAY(self, a, m): self.y = self.nz(self.a)
    def op_TXA(self, a, m): self.a = self.nz(self.x)
    def op_TYA(self, a, m): self.a = self.nz(self.y)
    def op_TSX(self, a, m): self.x = self.nz(self.sp)
    def op_TXS(self, a, m): self.sp = self.x
    def op_PHA(self, a, m): self.push(self.a)
    def op_PLA(self, a, m): self.a = self.nz(self.pull())
    def op_PHP(self, a, m): self.push(self.getp() | 0x10)
    def op_PLP(self, a, m): self.setp(self.pull())
    def op_CLC(self, a, m): self.c = 0
    def op_SEC(self, a, m): self.c = 1
    def op_CLI(self, a, m): self.i = 0
    def op_SEI(self, a, m): self.i = 1
    def op_CLD(self, a, m): self.d = 0
    def op_SED(self, a, m): self.d = 1
    def op_CLV(self, a, m): self.v = 0
    def op_NOP(self, a, m): pass

    def op_JMP(self, a, m): self.pc = a

    def op_JSR(self, a, m):
        ret = (self.pc - 1) & 0xFFFF
        self.push(ret >> 8)
        self.push(ret & 0xFF)
        self.pc = a

    def op_RTS(self, a, m):
        lo = self.pull()
        self.pc = ((self.pull() << 8) | lo) + 1

    def op_RTI(self, a, m):
        raise Violation("RTI executed (no interrupt handlers exist)")

    def op_BRK(self, a, m):
        raise Violation(f"BRK at ${self.pc - 1:04X}")

    def _branch(self, cond):
        off = self.read(self.pc - 1)
        self.branch_taken = cond
        if cond:
            self.pc = (self.pc + (off - 256 if off & 0x80 else off)) & 0xFFFF

    def op_BPL(self, a, m): self._branch(not self.n)
    def op_BMI(self, a, m): self._branch(bool(self.n))
    def op_BVC(self, a, m): self._branch(not self.v)
    def op_BVS(self, a, m): self._branch(bool(self.v))
    def op_BCC(self, a, m): self._branch(not self.c)
    def op_BCS(self, a, m): self._branch(bool(self.c))
    def op_BNE(self, a, m): self._branch(not self.z)
    def op_BEQ(self, a, m): self._branch(bool(self.z))

    branch_taken = False

    # ---- harness
    def run_frames(self, n, buttons=0):
        self.buttons = buttons
        target = self.frame + n
        limit = self.cycles + (n + 2) * FRAME * 2
        while self.frame < target:
            self.step()
            if self.cycles > limit:
                raise Violation("emulator cycle limit exceeded (hang?)")


# ---------------------------------------------------------------- screenshot
NES_RGB = [int(h, 16) for h in (
    "7C7C7C 0000FC 0000BC 4428BC 940084 A80020 A81000 881400 503000 007800 006800 005800 004058 000000 000000 000000 "
    "BCBCBC 0078F8 0058F8 6844FC D800CC E40058 F83800 E45C10 AC7C00 00B800 00A800 00A844 008888 000000 000000 000000 "
    "F8F8F8 3CBCFC 6888FC 9878F8 F878F8 F85898 F87858 FCA044 F8B800 B8F818 58D854 58F898 00E8D8 787878 000000 000000 "
    "FCFCFC A4E4FC B8B8F8 D8B8F8 F8B8F8 F8A4C0 F0D0B0 FCE0A8 F8D878 D8F878 B8F8B8 B8F8D8 00FCFC F8D8F8 000000 000000"
).split()]


def screenshot(nes, chr_, path):
    w, h = 256, 240
    px = [[0] * w for _ in range(h)]
    bgt = 0x1000 if nes.ctrl & 0x10 else 0
    spt = 0x1000 if nes.ctrl & 0x08 else 0
    pal = nes.vram[0x3F00:0x3F20]

    def tilepix(table, t, x, y):
        o = table + t * 16
        return ((chr_[o + y] >> (7 - x)) & 1) | (((chr_[o + 8 + y] >> (7 - x)) & 1) << 1)

    for ty in range(30):
        for tx in range(32):
            t = nes.vram[0x2000 + ty * 32 + tx]
            at = nes.vram[0x23C0 + (ty // 4) * 8 + tx // 4]
            p = (at >> (((ty & 2) << 1) | (tx & 2))) & 3
            for y in range(8):
                for x in range(8):
                    c = tilepix(bgt, t, x, y)
                    px[ty * 8 + y][tx * 8 + x] = pal[p * 4 + c] if c else pal[0]
    for i in range(63, -1, -1):
        sy, t, at, sx = nes.oam[i * 4:i * 4 + 4]
        if sy >= 0xEF:
            continue
        for y in range(8):
            for x in range(8):
                xx, yy = (7 - x) if at & 0x40 else x, (7 - y) if at & 0x80 else y
                c = tilepix(spt, t, xx, yy)
                if c and sx + x < w and sy + 1 + y < h:
                    px[sy + 1 + y][sx + x] = pal[16 + (at & 3) * 4 + c]
    raw = b"".join(b"\0" + b"".join(NES_RGB[v & 0x3F].to_bytes(3, "big") for v in row) for row in px)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    open(path, "wb").write(png)


# ---------------------------------------------------------------- tests
BTN_A, BTN_B, BTN_SEL, BTN_START, BTN_UP, BTN_DOWN, BTN_LEFT, BTN_RIGHT = (1 << i for i in range(8))


T = {}


def main():
    T.update(parse_inc(os.path.join(ROOT, "src", "tiles.inc")))
    print("== 1. payload size")
    binp = os.path.join(B, "doom_ram.bin")
    payload = open(binp, "rb").read()
    size = len(payload)
    check(size <= MAXRAM, f"doom_ram.bin = {size} / {MAXRAM} bytes ({MAXRAM - size} free) at ${LOAD:04X}-${LOAD + size - 1:04X}")

    print("== 2. iNES header")
    rom = open(os.path.join(B, "smb-doom.nes"), "rb").read()
    hdr = rom[:16]
    check(hdr[:4] == b"NES\x1a", "magic NES<1A>")
    check(hdr[4] == 1 and hdr[5] == 1, f"PRG x16KB = {hdr[4]}, CHR x8KB = {hdr[5]}")
    check(((hdr[6] >> 4) | (hdr[7] & 0xF0)) == 0, "mapper 0 (NROM)")
    check(len(rom) == 24592, f"file size {len(rom)} == 24592")
    prg = rom[16:16 + 0x4000]
    check(payload in prg, "PRG contains doom_ram.bin verbatim")
    chr_ = rom[16 + 0x4000:]
    check(chr_ == open(os.path.join(B, "chr.bin"), "rb").read(), "CHR matches build/chr.bin")

    print("== 3. ROM independence (static)")
    labels = load_labels()
    segs = load_segments()
    c0, c1 = segs["CODE"]
    check(c0 == LOAD, f"CODE starts at ${c0:04X}")
    end = max(e for _, e in segs.values() if _ >= LOAD)
    check(end <= 0x07FF, f"payload ends at ${end:04X} (<= $07FF)")
    pc, bad, count, abs_refs = c0, [], 0, set()
    while pc <= c1:
        op = payload[pc - LOAD]
        ent = OPS.get(op)
        if ent is None:
            bad.append(f"${pc:04X}: illegal opcode ${op:02X}")
            break
        name, mode, _ = ent
        n = MODES_LEN[mode]
        if n == 3:
            target = payload[pc - LOAD + 1] | payload[pc - LOAD + 2] << 8
            abs_refs.add(target)
            if not allowed_addr(target):
                bad.append(f"${pc:04X}: {name} ${target:04X}")
            if name in ("JMP", "JSR") and not (c0 <= target <= c1):
                bad.append(f"${pc:04X}: {name} ${target:04X} leaves CODE")
        if mode == "rel":
            off = payload[pc - LOAD + 1]
            target = pc + 2 + (off - 256 if off & 0x80 else off)
            if not (c0 <= target <= c1):
                bad.append(f"${pc:04X}: branch to ${target:04X} leaves CODE")
        pc += n
        count += 1
    check(pc == c1 + 1, f"linear disassembly of CODE ${c0:04X}-${c1:04X} is clean ({count} instructions)")
    check(not bad, f"no references to $0800-$1FFF, $2008-$3FFF, $4018-$FFFF ({len(abs_refs)} distinct absolute operands)")
    for b in bad[:10]:
        print("        " + b)
    print("        absolute operands outside RAM: " + ", ".join(f"${a:04X}" for a in sorted(abs_refs) if a >= 0x0800))

    print("== 4. functional smoke test (6502 + PPU + pad, $8000-$FFFF = $02 KIL)")
    zp = lambda name: nes.ram[labels[name]]
    nes = NES(payload, (c0, c1))
    try:
        nes.run_frames(40)
        view = nes.vram[0x2000:0x2000 + 28 * 32]
        check(nes.vram_writes > 900, f"{nes.vram_writes} writes to $2007 in 40 frames")
        known = {T[k] for k in T if k.startswith(("T_CEIL", "T_FLOOR", "T_WALL", "T_DOOR", "T_EXIT", "T_CAP"))}
        stray = sum(1 for v in view if v not in known)
        walls = {T[k] for k in ("T_WALL0", "T_WALL1", "T_WALL2")}
        nwall = sum(1 for v in view if v in walls)
        check(stray == 0 and nwall >= 64, f"view rows 0-27 rendered from tiles.inc tiles ({nwall} wall tiles, {stray} stray)")
        cols_ok = all(view[x] == T["T_CEIL"] and view[27 * 32 + x] == T["T_FLOOR"] for x in range(32))
        check(cols_ok, "every column has ceiling at row 0 and floor at row 27")
        ncap = sum(1 for v in view if v in (T["T_CAPT"], T["T_CAPB"]))
        caps_ok = True
        for x in range(32):
            col = [view[r * 32 + x] for r in range(28)]
            t, b = col.count(T["T_CAPT"]), col.count(T["T_CAPB"])
            if t != b or t > 1 or (t and col.index(T["T_CAPT"]) + col.index(T["T_CAPB"]) != 27):
                caps_ok = False
        check(caps_ok and ncap > 0, f"sub-tile wall caps: {ncap} cap tiles, symmetric top/bottom pairs")
        attr = nes.vram[0x23C0:0x2400]
        pals = {(attr[(ty // 4) * 8 + tx // 4] >> (((ty & 2) << 1) | (tx & 2))) & 3
                for ty in range(28) for tx in range(32)}
        rows_same = all(attr[r * 8:r * 8 + 8] == attr[0:8] for r in range(7))
        check(len(pals) >= 2 and rows_same, f"attribute table rows 0-6 colour the view by depth (palettes used {sorted(pals)})")
        check(all(a == 0x24 for a in attr[56:64]), "HUD attribute row = $24 (palettes 0/1)")
        p = nes.vram[0x3F00:0x3F10]
        check(p[0] == 0x0F and p[1] == p[5] and len({p[2], p[6], p[10], p[14]}) == 4 and all(p[i] == 0x0F for i in (3, 7, 11, 15)),
              "4 background palettes: black colour 0/3, palettes 0/1 share colour 1, 4 distinct wall colours")
        hud = bytes(nes.vram[0x2380:0x2380 + 20])
        check(hud[2:4] == bytes([0x11, 0x19]) and hud[5:7] == bytes([9, 9]), "HUD shows HP 99")
        check(hud[9:11] == bytes([0x0A, 0x16]) and hud[12:14] == bytes([4, 0]), "HUD shows AM 40")
        check(nes.mask & 0x18 == 0x18 and nes.ctrl & 0x80 == 0, "rendering on, NMI off")
        screenshot(nes, chr_, os.path.join(B, "shot_start.png"))

        def press(btn, frames):
            nes.run_frames(frames, btn)
            nes.run_frames(24)              # let pending sweeps flush

        a0 = zp("ang")
        press(BTN_RIGHT, 24)
        a1 = zp("ang")
        check((a1 - a0) & 63 >= 4 and (a1 - a0) & 63 < 32, f"Right turns clockwise (angle {a0} -> {a1})")
        press(BTN_LEFT, 24)
        a2 = zp("ang")
        check((a1 - a2) & 63 >= 4 and (a1 - a2) & 63 < 32, f"Left turns anticlockwise (angle {a1} -> {a2})")

        nes.ram[labels["ang"]] = 0
        x0 = zp("pxh") << 8 | zp("pxl")
        press(BTN_UP, 16)
        x1 = zp("pxh") << 8 | zp("pxl")
        check(x1 > x0, f"Up moves forward (x ${x0:04X} -> ${x1:04X})")
        press(BTN_DOWN, 16)
        x2 = zp("pxh") << 8 | zp("pxl")
        check(x2 < x1, f"Down moves back (x ${x1:04X} -> ${x2:04X})")
        press(BTN_UP, 200)
        x3 = zp("pxh")
        check(x3 >> 4 == 6, f"wall collision stops the player before the door (x ${x3:02X}xx, cell {x3 >> 4})")
        press(BTN_UP, 40)
        check(zp("pxh") == x3, "pushing into the closed door does not move the player")

        ammo0, n0 = zp("ammo"), nes.noise_triggers
        press(BTN_B, 10)
        check(zp("ammo") == ammo0 - 1, f"B fires once per press (ammo {ammo0} -> {zp('ammo')})")
        check(nes.noise_triggers > n0, "gunshot written to the noise channel")
        attr = nes.vram[0x23C0:0x23C8]
        check(all(a in (0xFF, 0x33, 0xCC) for a in attr[3:5]) and (attr[3] | attr[4]) == 0xFF,
              f"closed door ahead fills the centre with palette 3 (attributes {attr.hex()})")
        screenshot(nes, chr_, os.path.join(B, "shot_closed.png"))
        doors0 = [nes.ram[labels["doors"] + i] for i in range(3)]
        press(BTN_A, 10)
        doors1 = [nes.ram[labels["doors"] + i] for i in range(3)]
        check(doors1[0] == 0xFF and doors0[0] != 0xFF, f"A opens the door ahead (doors {doors0} -> {doors1})")
        screenshot(nes, chr_, os.path.join(B, "shot_door.png"))
        press(BTN_UP, 64)
        check(zp("pxh") >> 4 >= 8, f"player walks through the opened door (cell x = {zp('pxh') >> 4})")

        # East hangar: stand 2.5 cells west of the enemy at (13,5), face east, fire
        e = labels["epos"]
        enemy_cell = nes.ram[e]
        nes.ram[labels["pxh"]] = ((enemy_cell & 15) - 3) << 4 | 8
        nes.ram[labels["pyh"]] = (enemy_cell & 0xF0) | 8
        nes.ram[labels["ang"]] = 0
        nes.run_frames(24)
        vis = nes.ram[labels["emin"]], nes.ram[labels["emax"]]
        check(vis[0] != 0xFF and vis[0] <= 16 <= vis[1] + 1, f"enemy at cell ${enemy_cell:02X} seen in centre columns {vis[0]}-{vis[1]}")
        nes.run_frames(16)
        oam_y = [nes.oam[72 + i * 4] for i in range(6)]    # enemy 0 is drawn last
        check(all(y < 0xEF for y in oam_y), f"enemy drawn as 6 OAM sprites (x {nes.oam[75]}, y {oam_y})")
        screenshot(nes, chr_, os.path.join(B, "shot_enemy.png"))
        hp_before = nes.ram[labels["ehp"]]
        press(BTN_B, 10)
        check(nes.ram[labels["ehp"]] == hp_before - 1, f"hitscan damages the enemy (hp {hp_before} -> {nes.ram[labels['ehp']]})")
        check(nes.oam[74] == 1, "a wounded enemy is drawn in sprite palette 1")
        press(BTN_B, 10)
        check(nes.ram[labels["ehp"]] == 0, "enemy dies on the second hit")
        nes.run_frames(16)
        oam_y = [nes.oam[72 + i * 4] for i in range(6)]    # enemy 0 is drawn last
        check(all(y >= 0xEF for y in oam_y), "dead enemy sprite is hidden")
        a_before = zp("ammo")
        press(BTN_B, 10)
        check(zp("ammo") == a_before - 1 and nes.ram[labels["ehp"]] == 0, "shooting past a dead enemy only costs ammo")

        # Contact damage: teleport next to the maze enemy, facing it
        hp0 = zp("hp")
        cell = nes.ram[e + 1]
        nes.ram[labels["pxh"]] = ((cell & 15) - 1) << 4 | 8
        nes.ram[labels["pyh"]] = (cell & 0xF0) | 8
        nes.ram[labels["ang"]] = 0
        nes.run_frames(80)
        check(zp("hp") < hp0, f"adjacent enemy damages the player (hp {hp0} -> {zp('hp')})")
        screenshot(nes, chr_, os.path.join(B, "shot_contact.png"))

        # Exit: stand east of the exit switch at (0,13), face west, press A
        nes.ram[labels["pxh"]] = 0x18
        nes.ram[labels["pyh"]] = 0xD8
        nes.ram[labels["ang"]] = 32
        nes.ram[labels["hp"]] = 99
        nes.run_frames(24)
        nes.run_frames(10, BTN_A)
        nes.run_frames(24)
        check(zp("state") == 2, f"A on the exit switch wins (state = {zp('state')})")
        win = bytes(nes.vram[0x2380 + 15:0x2380 + 19])
        check(win == bytes([0x20, 0x12, 0x17, 0x24]), "HUD shows WIN")
        screenshot(nes, chr_, os.path.join(B, "shot_win.png"))
        nes.run_frames(10, BTN_A)
        nes.run_frames(24)
        check(zp("state") == 0 and zp("ammo") == 40 and zp("hp") == 99 and nes.ram[labels["doors"]] != 0xFF,
              "A restarts with a fresh level")

        # Death
        cell = nes.ram[e + 1]                   # (enemies move: read it now)
        nes.ram[labels["hp"]] = 3
        nes.ram[labels["pxh"]] = ((cell & 15) - 1) << 4 | 8
        nes.ram[labels["pyh"]] = (cell & 0xF0) | 8
        nes.ram[labels["ang"]] = 0
        nes.run_frames(80)
        check(zp("state") == 1 and zp("hp") == 0, f"HP 0 -> dead (state {zp('state')})")
        dead = bytes(nes.vram[0x2380 + 15:0x2380 + 19])
        check(dead == bytes([0x0D, 0x0E, 0x0A, 0x0D]), "HUD shows DEAD")

        # Enemy behaviour, each case on a freshly restarted level
        def restart(px, py, ang=0):
            nes.ram[labels["state"]] = 1
            nes.run_frames(10, BTN_A)
            nes.run_frames(24)
            nes.ram[labels["pxh"]], nes.ram[labels["pyh"]] = px << 4 | 8, py << 4 | 8
            nes.ram[labels["ang"]] = ang

        solid = lambda c: open_map[c >> 4][c & 15] == "#"
        open_map = [ln.strip() for ln in open(os.path.join(ROOT, "src", "hangar.map"))
                    if set(ln.strip()) <= set("#.DXEP") and len(ln.strip()) == 16]
        dist = lambda a, b: abs((a >> 4) - (b >> 4)) + abs((a & 15) - (b & 15))

        restart(9, 5, 32)                       # same room, facing away
        path = [nes.ram[e]]
        for _ in range(400):
            nes.run_frames(1)
            if nes.ram[e] != path[-1]:
                path.append(nes.ram[e])
        check(len(path) > 2 and all(dist(a, b) == 1 for a, b in zip(path, path[1:])) and not any(map(solid, path)),
              "an enemy walks to the player cell by cell, avoiding walls (" + " ".join(f"${c:02X}" for c in path) + ")")
        check(dist(path[-1], 0x59) == 1 and zp("hp") < 99, f"it stops in the next cell and attacks from behind (hp {zp('hp')})")

        restart(2, 3)                           # start bay, doors closed
        nes.run_frames(600)
        check(nes.ram[e] & 15 >= 8 and zp("hp") == 99, "closed doors keep enemies out")

        restart(9, 5)                           # two enemies in line, higher index behind
        nes.ram[e], nes.ram[e + 2] = 0x5B, 0x5D
        nes.ram[labels["sweepc"]] = 0           # no enemy step for a while
        nes.run_frames(16)
        press(BTN_B, 10)
        hps = nes.ram[labels["ehp"]], nes.ram[labels["ehp"] + 2]
        check(hps == (1, 2), f"a shot hits the nearer of two enemies in line (hp {hps[0]}, {hps[1]})")

        restart(9, 5)
        nes.ram[labels["ehp"]] = 0
        h0 = zp("hp")
        nes.ram[e] = 0x5A
        nes.run_frames(160)
        check(nes.ram[e] == 0x5A and zp("hp") == h0, "a dead enemy neither moves nor attacks")

        print(f"        emulated {nes.frame} frames, {nes.cycles} CPU cycles")
        check(nes.bad_vram_writes == 0, f"all PPU writes land in VBlank (latest at cycle {nes.max_vbl_used} of {VBL_LEN})")
    except Violation as ex:
        check(False, f"emulator violation: {ex}")

    print()
    if FAILS:
        print(f"FAILED: {len(FAILS)} check(s)")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
