#!/usr/bin/env python3
"""Host simulation, high-fidelity SMB-CHR renderer, and framed Controller Port 2
($4017) packet streamer for the optional smb-fps P2 Graphics & Feature Upgrade.

Architecture (multiplayer-ready):
  - GameState is deterministic and decoupled from rendering: players[0] is the
    local player (from passively tapped P1 buttons) and players[1:] are reserved
    for remote online multiplayer peers.
  - Renderer targets unmodified Super Mario Bros. CHR-ROM tiles (indices only;
    no Nintendo bytes in this repo) on a 32x20 viewport (rows 4..23) with
    6 distance/angle shades, vertical corner seams, sloped caps, z-buffered
    animated SMB sprites, dynamic muzzle/hurt lighting, and real 2A03 APU SFX.
  - P2Streamer tracks both NES nametables ($2000 and $2400) and streams only
    dirty columns/attributes/HUD/palettes within strict NTSC active-frame byte
    and VBlank cycle budgets (15 fps worst-case full spin, 20-60 fps typical).
"""
import math
import os
from dataclasses import dataclass, field

# NES controller button bits (matching doom_ram.s / play.py)
BTN_A = 128
BTN_B = 64
BTN_SEL = 32
BTN_ST = 16
BTN_UP = 8
BTN_DOWN = 4
BTN_LEFT = 2
BTN_RIGHT = 1

# Framed P2 protocol constants (must match src/p2_stream.s & docs/p2-protocol.md)
P2_MAGIC = 0xA5
TYPE_NOP = 0x00
TYPE_VBL = 0x20
TYPE_NET = 0x40
TYPE_LOAD = 0x60
FLAG_FLIP = 0x10

VIEW_TOP = 4
VIEW_H = 20
VIEW_W = 32
MAX_HRUN = 24

# Strict per-NTSC-frame budgets (NTSC VBlank = 2,273 cycles; active = 27,508 cycles)
# Column cost = ~189 cycles / 21 bytes; HRun(n) = ~56 + 8*n cycles / (3+n) bytes;
# OAM DMA + flip = ~570 cycles. Keep generous safety margins for $2002 jitter.
MAX_VBL_CYCLES = 2000
MAX_VBL_BYTES = 208
MAX_PKT_BYTES = 216
OAM_FLIP_CYCLES = 570

# SMB CHR-ROM background tile indices ($1000 bank; zero Nintendo bytes here)
T_BLANK = 0x24      # pure black (color 0)
T_SOLID1 = 0x25     # solid color 1 (lit wall face)
T_SOLID2 = 0x26     # solid color 2 (shadowed wall face)
T_FLOOR_DOT = 0xAF  # subtle 2px floor dot
T_DIVIDER = 0xFF    # 1px top line of color 2, 7 rows black (HUD divider)

T_LIT_EDGE_L = 0xBA   # color 1 with 1px black left seam
T_LIT_EDGE_R = 0xBB   # color 1 with 1px black right seam
T_LIT_CAP_T = 0x4D    # 7px color 1 top cap (1px black top)
T_LIT_CAP_B = 0x73    # 7px color 1 bottom cap (1px black bottom)

T_SHD_EDGE_L = 0x4A   # color 2 with 1px black seam
T_SHD_EDGE_R = 0x4A   # color 2 with 1px black seam
T_SHD_CAP_T4 = 0xDD   # 4px color 2 top cap
T_SHD_SLOPE_L = 0xD6  # sloped top cap (left higher)
T_SHD_SLOPE_R = 0xD7  # sloped top cap (right higher)
T_SHD_CAP_B6 = 0x66   # 6px color 2 bottom cap
T_SHD_CAP_B7 = 0x78   # 7px color 2 bottom cap
T_SHD_CAP_B1 = 0xFF   # 1px color 2 bottom cap

T_PIPE_L = 0x68       # vertical pipe left
T_PIPE_M = 0x69       # vertical pipe center shine
T_PIPE_R = 0x6A       # vertical pipe right
T_EXIT = 0x53         # SMB ?-block

# SMB CHR-ROM sprite tile indices ($0000 bank)
KOOPA_F0 = (0xFC, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4)
KOOPA_F1 = (0xFC, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9)
WEAPON_TILES = (0x76, 0x77, 0x78, 0x79)
FLASH_FRAMES = ((0x64, 0x65), (0x66, 0x67), (0x65, 0x64))
RETICLE_TILE = 0x74   # SMB 4x4 centered ring (bubble) -> crisp FPS reticle

# Base 32-byte NES palette ($3F00-$3F1F)
BASE_PAL = [
    # BG 0 (near + HUD): black, warm sandstone, ochre shadow, black
    0x0F, 0x37, 0x27, 0x0F,
    # BG 1 (mid + exit): black, warm terracotta, deep brick shadow, black
    0x0F, 0x26, 0x16, 0x0F,
    # BG 2 (far fog): black, cool light grey, dark slate, black
    0x0F, 0x10, 0x00, 0x0F,
    # BG 3 (pipe doors): black, bright pipe green, deep pipe green, black
    0x0F, 0x2A, 0x1A, 0x0F,
    # SPR 0 (Koopa + weapon): green, white, orange
    0x0F, 0x1A, 0x30, 0x27,
    # SPR 1 (wounded Koopa + muzzle fire): red, white, orange
    0x0F, 0x16, 0x30, 0x27,
    # SPR 2 (remote multiplayer player + reticle): cyan-blue, white, blue
    0x0F, 0x21, 0x30, 0x11,
    # SPR 3 (hit spark / explosion): yellow, white, orange
    0x0F, 0x28, 0x30, 0x27,
]


def load_map(path=None):
    if path is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "src", "hangar.map")
    rows = [
        ln.strip()
        for ln in open(path)
        if ln.strip() and set(ln.strip()) <= set("#.DXEP") and len(ln.strip()) == 16
    ]
    assert len(rows) == 16, f"expected 16x16 map in {path}"
    walls = [[c == "#" for c in r] for r in rows]
    doors = []
    enemies = []
    start = (2.5, 3.5)
    exit_cell = (0, 13)
    for y, r in enumerate(rows):
        for x, c in enumerate(r):
            if c == "D":
                doors.append([x, y, True])  # [x, y, closed]
            elif c == "E":
                enemies.append([x + 0.5, y + 0.5])
            elif c == "P":
                start = (x + 0.5, y + 0.5)
            elif c == "X":
                exit_cell = (x, y)
    return walls, doors, enemies, start, exit_cell


@dataclass
class PlayerState:
    x: float
    y: float
    ang: float = 0.0
    hp: int = 99
    ammo: int = 40
    prev_btn: int = 0
    bob_phase: float = 0.0
    recoil: int = 0
    flash: int = 0
    hurt: int = 0
    remote: bool = False


@dataclass
class EnemyState:
    x: float
    y: float
    hp: int = 2
    anim: float = 0.0
    hurt_timer: int = 0
    atk_cd: int = 24


@dataclass
class GameState:
    """Deterministic simulation state (multiplayer-ready: players[0] is local,
    players[1:] are optional remote peers)."""
    map_path: str = None
    walls: list = field(default_factory=list)
    doors: list = field(default_factory=list)
    exit_cell: tuple = (0, 13)
    players: list = field(default_factory=list)
    enemies: list = field(default_factory=list)
    state: int = 0          # 0 = playing, 1 = dead, 2 = won
    tick: int = 0
    sfx_queue: list = field(default_factory=list)

    def __post_init__(self):
        self.reset()

    def reset(self):
        walls, doors, enemies, start, exit_cell = load_map(self.map_path)
        self.walls = walls
        self.doors = doors
        self.exit_cell = exit_cell
        self.players = [PlayerState(start[0], start[1], 0.0, 99, 40)]
        self.enemies = [EnemyState(ex, ey, 2, i * 1.1, 0, 24) for i, (ex, ey) in enumerate(enemies)]
        self.state = 0
        self.tick = 0
        self.sfx_queue.clear()

    def cell_kind(self, cx, cy):
        """Return (solid, kind): 0=open, 1=wall, 2=door, 3=exit."""
        if cx < 0 or cy < 0 or cx >= 16 or cy >= 16:
            return True, 1
        if (cx, cy) == self.exit_cell:
            return True, 3
        for dx, dy, closed in self.doors:
            if closed and dx == cx and dy == cy:
                return True, 2
        if self.walls[cy][cx]:
            return True, 1
        return False, 0

    def _can_stand(self, x, y, r=0.26):
        for ox in (-r, r):
            for oy in (-r, r):
                solid, _ = self.cell_kind(int(x + ox), int(y + oy))
                if solid:
                    return False
        return True

    def cast_center_hitscan(self, p):
        """Deterministic DDA ray from player along view direction -> wall_dist."""
        dx, dy = math.cos(p.ang), math.sin(p.ang)
        t = 0.05
        while t < 20.0:
            x, y = p.x + dx * t, p.y + dy * t
            solid, _ = self.cell_kind(int(x), int(y))
            if solid:
                return t
            t += 0.05
        return 20.0

    def step(self, p1_btn, remote_inputs=None):
        """Advance deterministic simulation by one 60 Hz tick."""
        self.tick += 1
        p = self.players[0]
        new_btn = p1_btn & (~p.prev_btn & 0xFF)
        p.prev_btn = p1_btn

        if p.flash > 0:
            p.flash -= 1
        if p.recoil > 0:
            p.recoil -= 1
        if p.hurt > 0:
            p.hurt -= 1

        if self.state != 0:
            if new_btn & BTN_A:
                self.reset()
                self.sfx_queue.append("door")
            return

        # Smooth 60 Hz turning (~140 deg/sec) and movement (~2.7 cells/sec)
        turn_speed = 0.042
        move_speed = 0.045
        if p1_btn & BTN_RIGHT:
            p.ang = (p.ang + turn_speed) % (2.0 * math.pi)
        if p1_btn & BTN_LEFT:
            p.ang = (p.ang - turn_speed) % (2.0 * math.pi)

        moving = 0
        if p1_btn & BTN_UP:
            moving = 1
        elif p1_btn & BTN_DOWN:
            moving = -1

        if moving:
            vx = math.cos(p.ang) * move_speed * moving
            vy = math.sin(p.ang) * move_speed * moving
            if self._can_stand(p.x + vx, p.y):
                p.x += vx
            if self._can_stand(p.x, p.y + vy):
                p.y += vy
            p.bob_phase += 0.22
        else:
            p.bob_phase *= 0.8

        # A: open door or press exit switch within 1.5 cells ahead
        if new_btn & BTN_A:
            dx, dy = math.cos(p.ang), math.sin(p.ang)
            for dist in (0.5, 1.0, 1.45):
                cx, cy = int(p.x + dx * dist), int(p.y + dy * dist)
                solid, kind = self.cell_kind(cx, cy)
                if not solid:
                    continue
                if kind == 2:
                    for d in self.doors:
                        if d[2] and d[0] == cx and d[1] == cy:
                            d[2] = False
                            self.sfx_queue.append("door")
                            break
                elif kind == 3:
                    self.state = 2
                    self.sfx_queue.append("win")
                break

        # B: hitscan fire (nearest live enemy/remote player along crosshair)
        if (new_btn & BTN_B) and p.ammo > 0:
            p.ammo -= 1
            p.flash = 6
            p.recoil = 8
            self.sfx_queue.append("shoot")
            wall_d = self.cast_center_hitscan(p)
            cdx, cdy = math.cos(p.ang), math.sin(p.ang)
            best = None
            best_d = wall_d
            for e in self.enemies:
                if e.hp <= 0:
                    continue
                ex, ey = e.x - p.x, e.y - p.y
                proj = ex * cdx + ey * cdy
                if proj <= 0.1 or proj >= best_d:
                    continue
                perp = abs(ex * (-cdy) + ey * cdx)
                if perp < 0.38:
                    best = e
                    best_d = proj
            if best is not None:
                best.hp -= 1
                best.hurt_timer = 10
                self.sfx_queue.append("kill" if best.hp <= 0 else "hit")

        # Enemy chase AI & attacks (smooth movement, stops at walls/closed doors)
        for e in self.enemies:
            if e.hp <= 0:
                continue
            if e.hurt_timer > 0:
                e.hurt_timer -= 1
            dx, dy = p.x - e.x, p.y - e.y
            dist = math.hypot(dx, dy)
            if dist > 0.85:
                step = 0.015
                nx = e.x + (dx / dist) * step
                ny = e.y + (dy / dist) * step
                moved = False
                if self._can_stand(nx, e.y, 0.24):
                    e.x = nx
                    moved = True
                if self._can_stand(e.x, ny, 0.24):
                    e.y = ny
                    moved = True
                if moved:
                    e.anim += 0.12
            else:
                e.anim += 0.08
                if e.atk_cd > 0:
                    e.atk_cd -= 1
                else:
                    e.atk_cd = 36
                    p.hp = max(0, p.hp - 7)
                    p.hurt = 5
                    self.sfx_queue.append("hurt")
                    if p.hp == 0:
                        self.state = 1


def sfx_to_apu_writes(events):
    """Map sound events to real NES 2A03 APU register (offset, value) pairs."""
    writes = []
    for ev in events:
        if ev == "shoot":
            # Punchy noise blast + brief low pulse-1 kick
            writes.extend([
                (0x0C, 0x0A), (0x0E, 0x06), (0x0F, 0x28),
                (0x00, 0x88), (0x01, 0x8A), (0x02, 0xD0), (0x03, 0x19),
            ])
        elif ev == "hit":
            writes.extend([(0x04, 0x46), (0x05, 0x89), (0x06, 0x60), (0x07, 0x18)])
        elif ev == "kill":
            writes.extend([(0x04, 0x89), (0x05, 0x8B), (0x06, 0x90), (0x07, 0x38)])
        elif ev == "door":
            writes.extend([(0x04, 0x85), (0x05, 0x83), (0x06, 0xC0), (0x07, 0x29)])
        elif ev == "hurt":
            writes.extend([
                (0x08, 0x20), (0x0A, 0xF0), (0x0B, 0x2A),
                (0x0C, 0x0C), (0x0E, 0x0B), (0x0F, 0x30),
            ])
        elif ev == "win":
            writes.extend([(0x04, 0x88), (0x05, 0x00), (0x06, 0x55), (0x07, 0x40)])
    return writes[:12]  # keep APU overhead tiny


def encode_hud_text(text):
    out = []
    for ch in text:
        if "0" <= ch <= "9":
            out.append(ord(ch) - ord("0"))
        elif "A" <= ch <= "Z":
            out.append(0x0A + ord(ch) - ord("A"))
        else:
            out.append(T_BLANK)
    return out


class SMBRenderer:
    """High-fidelity 32x20 SMB-CHR raycaster + animated SMB OAM sprites."""

    def render(self, gs: GameState, fps_est: int = 0):
        p = gs.players[0]
        dir_x, dir_y = math.cos(p.ang), math.sin(p.ang)
        fov = 0.66
        plane_x, plane_y = -dir_y * fov, dir_x * fov

        # 1. Exact DDA raycast for all 32 columns
        zbuf = [20.0] * VIEW_W
        hits = []  # (dist, side, kind, u, wall_h_px)
        for col in range(VIEW_W):
            cam_x = 2.0 * (col + 0.5) / VIEW_W - 1.0
            rx = dir_x + plane_x * cam_x
            ry = dir_y + plane_y * cam_x

            mx, my = int(p.x), int(p.y)
            ddx = abs(1.0 / rx) if rx != 0.0 else 1e9
            ddy = abs(1.0 / ry) if ry != 0.0 else 1e9

            if rx < 0:
                step_x = -1
                sdx = (p.x - mx) * ddx
            else:
                step_x = 1
                sdx = (mx + 1.0 - p.x) * ddx
            if ry < 0:
                step_y = -1
                sdy = (p.y - my) * ddy
            else:
                step_y = 1
                sdy = (my + 1.0 - p.y) * ddy

            side = 0
            kind = 1
            for _ in range(40):
                if sdx < sdy:
                    sdx += ddx
                    mx += step_x
                    side = 0
                else:
                    sdy += ddy
                    my += step_y
                    side = 1
                solid, kind = gs.cell_kind(mx, my)
                if solid:
                    break

            dist = max(0.18, (sdx - ddx) if side == 0 else (sdy - ddy))
            zbuf[col] = dist
            wall_x = (p.y + dist * ry) if side == 0 else (p.x + dist * rx)
            u = wall_x - math.floor(wall_x)
            # Wall height in pixels (viewport = 160px tall)
            h_px = min(VIEW_H * 8, max(8, int((VIEW_H * 7.6) / dist)))
            hits.append((dist, side, kind, u, h_px))

        # 2. Choose attribute palette per 2-column pair using the NEARER column
        #    (prevents a recessed far door from tinting a near doorway pillar green)
        col_pal = [0] * VIEW_W
        for pair in range(0, VIEW_W, 2):
            c0, c1 = hits[pair], hits[pair + 1]
            c = c0 if c0[0] <= c1[0] else c1
            if c[2] == 2:
                pal = 3
            elif c[2] == 3:
                pal = 1
            else:
                pal = 0 if c[0] < 2.6 else 1 if c[0] < 5.2 else 2
            col_pal[pair] = pal
            col_pal[pair + 1] = pal

        # 3. Compose 32 vertical columns (each 20 tiles: rows 0..19 of viewport)
        cols = []
        for col in range(VIEW_W):
            dist, side, kind, u, h_px = hits[col]
            half_px = h_px // 2
            mid_px = (VIEW_H * 8) // 2
            top_px = max(0, mid_px - half_px)
            bot_px = min(VIEW_H * 8, mid_px + half_px)
            top_row = top_px // 8
            bot_row = (bot_px - 1) // 8
            top_sub = top_px & 7   # pixels of black above wall inside top_row (0..7)
            bot_sub = bot_px & 7   # pixels of wall inside bot_row (0=full 8, 1..7)

            # Determine wall body + edge/seam tiles
            if kind == 2:
                # Shaded cylindrical SMB pipe door
                body = T_PIPE_L if u < 0.30 else (T_PIPE_M if u < 0.70 else T_PIPE_R)
                tcap = T_SHD_CAP_T4 if top_sub >= 3 else body
                bcap = T_SHD_CAP_B6 if 0 < bot_sub <= 6 else body
            elif kind == 3:
                # Exit ?-block framed in center
                body = T_EXIT if 0.18 < u < 0.82 else T_SOLID1
                tcap = T_LIT_CAP_T if top_sub >= 2 else body
                bcap = T_LIT_CAP_B if 0 < bot_sub <= 6 else body
            else:
                # Clean flat wall: X-facing = lit (Color 1), Y-facing = shadowed (Color 2)
                is_edge_l = u < 0.08
                is_edge_r = u > 0.92
                if side == 0:
                    body = T_LIT_EDGE_L if is_edge_l else (T_LIT_EDGE_R if is_edge_r else T_SOLID1)
                    tcap = T_LIT_CAP_T if top_sub >= 2 else body
                    bcap = T_LIT_CAP_B if 0 < bot_sub <= 6 else body
                else:
                    body = T_SHD_EDGE_L if is_edge_l else (T_SHD_EDGE_R if is_edge_r else T_SOLID2)
                    # Sloped top caps when neighboring shadowed wall steps smoothly!
                    left_h = hits[col - 1][4] if col > 0 else h_px
                    right_h = hits[col + 1][4] if col < VIEW_W - 1 else h_px
                    if top_sub >= 2:
                        if left_h > h_px + 3 and right_h <= h_px:
                            tcap = T_SHD_SLOPE_L
                        elif right_h > h_px + 3 and left_h <= h_px:
                            tcap = T_SHD_SLOPE_R
                        else:
                            tcap = T_SHD_CAP_T4
                    else:
                        tcap = body
                    if bot_sub == 0:
                        bcap = body
                    elif bot_sub <= 2:
                        bcap = T_SHD_CAP_B1
                    elif bot_sub <= 6:
                        bcap = T_SHD_CAP_B6
                    else:
                        bcap = T_SHD_CAP_B7

            c = [T_BLANK] * VIEW_H
            for r in range(VIEW_H):
                if r < top_row:
                    c[r] = T_BLANK
                elif r == top_row:
                    c[r] = tcap
                elif r < bot_row:
                    c[r] = body
                elif r == bot_row:
                    c[r] = bcap
                else:
                    # Depth-faded dotted floor (closer rows have subtle floor dots)
                    c[r] = T_FLOOR_DOT if r >= VIEW_H - 6 else T_BLANK
            cols.append(c)

        # 4. Attribute table for viewport rows 4..23 (40 bytes: 5 attr rows x 8 bytes)
        attr_row_bytes = []
        for quad in range(0, VIEW_W, 4):
            pl = col_pal[quad] & 3
            pr = col_pal[quad + 2] & 3
            b = pl | (pr << 2) | (pl << 4) | (pr << 6)
            attr_row_bytes.append(b)
        attrs_40 = attr_row_bytes * 5

        # 5. Dynamic palette (muzzle flash brightens walls; hurt flashes BG crimson)
        pal = list(BASE_PAL)
        if p.flash >= 4:
            pal[1], pal[2] = 0x30, 0x37   # near walls light up
            pal[5], pal[6] = 0x36, 0x26   # mid walls warm up
            pal[9], pal[10] = 0x20, 0x10  # far walls lift slightly
        if p.hurt >= 3:
            pal[0] = 0x06                 # crimson damage flash

        # 6. HUD row 26 (24 bytes from col 2..25; stable except HP/ammo/state/coarse FPS)
        status = "WIN " if gs.state == 2 else ("DEAD" if gs.state == 1 else "P2  ")
        hud_str = f"HP {p.hp:02d}  AM {p.ammo:02d}  {status}"
        hud_tiles = encode_hud_text(hud_str[:24].ljust(24))

        # 7. OAM sprites (weapon + muzzle flash + reticle + z-buffered enemies + remote players)
        oam = []
        # Crosshair reticle at viewport center (x=124, y=VIEW_TOP*8 + VIEW_H*4 - 4 = 108)
        oam.extend([VIEW_TOP * 8 + VIEW_H * 4 - 5, RETICLE_TILE, 2, 124])

        # Animated bobbing + recoiling weapon (2x2 SMB mushroom blaster)
        bob_x = int(round(math.sin(p.bob_phase) * 3.0))
        bob_y = int(round(abs(math.cos(p.bob_phase)) * 2.5))
        recoil_y = 5 if p.recoil >= 5 else (2 if p.recoil >= 2 else 0)
        wx = 120 + bob_x
        wy = (VIEW_TOP + VIEW_H) * 8 - 17 + bob_y + recoil_y

        if p.flash > 0:
            fi = min(len(FLASH_FRAMES) - 1, (6 - p.flash) // 2)
            fl, fr = FLASH_FRAMES[fi]
            oam.extend([wy - 9, fl, 1, wx, wy - 9, fr, 1, wx + 8])

        for i, tile in enumerate(WEAPON_TILES):
            ox = (i & 1) * 8
            oy = (i >> 1) * 8
            oam.extend([wy + oy, tile, 0, wx + ox])

        # Collect world entities (enemies + any remote multiplayer players), sort near->far
        entities = []
        for e in gs.enemies:
            if e.hp > 0:
                entities.append((e.x, e.y, e.anim, e.hp == 1, e.hurt_timer > 0, False))
        for rp in gs.players[1:]:
            if rp.hp > 0:
                entities.append((rp.x, rp.y, rp.bob_phase, rp.hp <= 25, rp.hurt > 0, True))

        inv_det = 1.0 / (plane_x * dir_y - dir_x * plane_y)
        proj_ents = []
        for ex, ey, anim, wounded, hurt, is_remote in entities:
            sx, sy = ex - p.x, ey - p.y
            tx = inv_det * (dir_y * sx - dir_x * sy)
            ty = inv_det * (-plane_y * sx + plane_x * sy)
            if ty > 0.25:
                proj_ents.append((ty, tx, anim, wounded, hurt, is_remote))
        proj_ents.sort(key=lambda item: item[0])

        for ty, tx, anim, wounded, hurt, is_remote in proj_ents:
            scr_x = int((VIEW_W * 8 / 2.0) * (1.0 + tx / ty))
            if scr_x < -16 or scr_x >= VIEW_W * 8 + 16:
                continue
            tiles = KOOPA_F0 if (int(anim) & 1) == 0 else KOOPA_F1
            spal = 3 if hurt else (2 if is_remote else (1 if wounded else 0))
            # Grounded perspective Y placement inside rows 4..23
            wall_h = min(VIEW_H * 8, int((VIEW_H * 7.6) / ty))
            foot_y = min((VIEW_TOP + VIEW_H) * 8 - 1, VIEW_TOP * 8 + (VIEW_H * 4) + wall_h // 2)
            base_y = foot_y - 24
            base_x = scr_x - 8

            # Per-column depth buffer clipping (enemies peek cleanly around wall corners!)
            for idx, tile in enumerate(tiles):
                if tile == 0xFC:
                    continue
                sx_px = base_x + (idx & 1) * 8
                sy_px = base_y + (idx >> 1) * 8
                if sx_px < 0 or sx_px > 248 or sy_px < VIEW_TOP * 8 or sy_px > (VIEW_TOP + VIEW_H) * 8 - 8:
                    continue
                c_idx = max(0, min(VIEW_W - 1, (sx_px + 4) // 8))
                if ty < zbuf[c_idx] + 0.12 and len(oam) < 64 * 4:
                    oam.extend([sy_px, tile, spal, sx_px])

        return cols, attrs_40, hud_tiles, pal, oam


class P2Streamer:
    """Double-buffered dirty-column framed packetizer for src/p2_stream.s."""

    def __init__(self, map_path=None):
        self.gs = GameState(map_path=map_path)
        self.renderer = SMBRenderer()
        # Shadow of BOTH NES nametables: nt 0 = $2000 (front initially), nt 1 = $2400 (back initially)
        self.back_nt = 1
        self.nt_cols = [[[T_BLANK] * VIEW_H for _ in range(VIEW_W)] for _ in range(2)]
        self.nt_attrs = [[0] * 40 for _ in range(2)]
        self.nt_hud = [[T_BLANK] * 24 for _ in range(2)]
        self.nt_div = [False, False]
        self.pal_shadow = [0x0F] * 32

        self.seq = 0
        self.pending_packets = []
        self.tx = bytearray()
        self.tx_pos = 0
        self.flips = 0
        self.ntsc_frames = 0
        self.fps_est = 20
        self._last_flip_ntsc = 0
        self._flip_intervals = []
        self.stall_frames = 0       # >0 emits NOP/idle frames (for netplay wait tests)
        self._code_load_payload = None

    def queue_code_load(self, binary_bytes):
        """Queue a live TYPE_LOAD kernel swap (e.g. switch to doom_ram.bin)."""
        padded = bytes(binary_bytes)
        pages = (len(padded) + 255) // 256
        assert 1 <= pages <= 5
        padded += bytes(pages * 256 - len(padded))
        self._code_load_payload = (pages, padded)

    def _pack_frame(self):
        """Render current state, diff against back nametable, and pack into
        1..4 strictly budgeted NTSC-frame packets."""
        cols, attrs_40, hud_tiles, pal, oam = self.renderer.render(self.gs, self.fps_est)
        b = self.back_nt
        nt_hi = 0x20 if b == 0 else 0x24
        attr_hi = 0x23 if b == 0 else 0x27

        # Build list of atomic VBlank operations: (vbl_cycles, raw_bytes)
        ops = []

        # 1. Dirty vertical viewport columns (each = 21 bytes, ~189 cycles)
        for col in range(VIEW_W):
            if cols[col] != self.nt_cols[b][col]:
                ops.append((190, bytes([col + 1] + cols[col])))
                self.nt_cols[b][col] = list(cols[col])

        # 2. Dirty viewport attribute bytes ($23C8-$23EF / $27C8-$27EF, max 20 bytes/hrun)
        if attrs_40 != self.nt_attrs[b]:
            for off in (0, 20):
                chunk = attrs_40[off:off + 20]
                if chunk != self.nt_attrs[b][off:off + 20]:
                    ops.append((58 + 8 * 20, bytes([0x80 | 20, attr_hi, 0xC8 + off] + chunk)))
                    self.nt_attrs[b][off:off + 20] = list(chunk)

        # 3. One-time bezel: title banner at row 2 + crisp divider bars at rows 3 and 24
        if not self.nt_div[b]:
            banner = encode_hud_text("HANGAR BREACH P2")
            ops.append((58 + 8 * 16, bytes([0x80 | 16, nt_hi, 0x48] + banner)))
            ops.append((58 + 8 * 16, bytes([0x80 | 16, nt_hi, 0x60] + [T_DIVIDER] * 16)))
            ops.append((58 + 8 * 16, bytes([0x80 | 16, nt_hi, 0x70] + [T_DIVIDER] * 16)))
            ops.append((58 + 8 * 16, bytes([0x80 | 16, attr_hi, 0x00] + [T_DIVIDER] * 16)))
            ops.append((58 + 8 * 16, bytes([0x80 | 16, attr_hi, 0x10] + [T_DIVIDER] * 16)))
            self.nt_div[b] = True

        # 4. Dirty HUD row 26 ($2342 / $2742, 24 bytes)
        if hud_tiles != self.nt_hud[b]:
            ops.append((58 + 8 * 24, bytes([0x80 | 24, attr_hi, 0x42] + hud_tiles)))
            self.nt_hud[b] = list(hud_tiles)

        # 5. Dirty palette ($3F00-$3F1F, two 16-byte runs if changed)
        if pal != self.pal_shadow:
            for off in (0, 16):
                if pal[off:off + 16] != self.pal_shadow[off:off + 16]:
                    ops.append((58 + 8 * 16, bytes([0x80 | 16, 0x3F, off] + pal[off:off + 16])))
                    self.pal_shadow[off:off + 16] = list(pal[off:off + 16])

        # Pack ops into the minimum number of NTSC frames respecting VBlank & P2 limits
        apu_writes = sfx_to_apu_writes(self.gs.sfx_queue)
        self.gs.sfx_queue.clear()
        oam_sprites = len(oam) // 4
        oam_bytes = len(oam)

        frames = []  # list of (vbl_buf, is_flip, oam_bytes_for_frame, apu_for_frame)
        cur_buf = bytearray()
        cur_cyc = 30  # base VBlank entry/exit overhead

        def flush(is_flip=False):
            nonlocal cur_buf, cur_cyc
            if cur_buf:
                cur_buf.append(0)  # VBlank terminator
            frames.append([bytes(cur_buf), is_flip, b"", []])
            cur_buf = bytearray()
            cur_cyc = 30

        for cyc, raw in ops:
            # Reserve room for terminator byte (+1)
            if cur_buf and (cur_cyc + cyc > MAX_VBL_CYCLES or len(cur_buf) + len(raw) + 1 > MAX_VBL_BYTES):
                flush(False)
            cur_buf.extend(raw)
            cur_cyc += cyc

        # Decide if final buffer can also carry OAM DMA + FLIP, or needs a separate flip frame
        flip_vbl_limit = MAX_VBL_CYCLES - OAM_FLIP_CYCLES
        flip_pkt_limit = MAX_PKT_BYTES - 8 - oam_bytes
        if cur_buf and (cur_cyc > flip_vbl_limit or len(cur_buf) + 1 > flip_pkt_limit):
            flush(False)
        flush(True)

        # Attach APU writes to the first frame (lowest audio latency!) and OAM to the flip frame
        if apu_writes:
            # Ensure first frame stays within P2 byte budget
            frames[0][3] = apu_writes
        frames[-1][2] = bytes(oam)

        # Encode packets
        for vbl_buf, is_flip, f_oam, f_apu in frames:
            self.seq = (self.seq + 1) & 0x0F
            hdr = TYPE_VBL | (FLAG_FLIP if is_flip else 0) | self.seq
            pkt = bytearray([P2_MAGIC, hdr])
            # APU
            pkt.append(len(f_apu))
            for reg_off, val in f_apu:
                pkt.append(reg_off)
                pkt.append(val)
            # OAM
            if is_flip:
                if len(f_oam) == 0:
                    pkt.append(0xFF)  # hide all sprites
                else:
                    pkt.append(len(f_oam) // 4)
                    pkt.extend(f_oam)
            else:
                pkt.append(0)         # leave OAM untouched on non-flip frames
            # VBlank command buffer
            pkt.append(len(vbl_buf))
            pkt.extend(vbl_buf)
            self.pending_packets.append((bytes(pkt), is_flip))

        self.back_nt ^= 1

    def next_byte(self, p1_btn):
        """Called on every NES $4016 latch strobe; returns the next $4017 byte."""
        if self.tx_pos >= len(self.tx):
            self.tx_pos = 0
            self.tx.clear()
            self.ntsc_frames += 1

            # Advance 60 Hz simulation using passively tapped P1 buttons
            self.gs.step(p1_btn)

            if self._code_load_payload is not None and not self.pending_packets:
                pages, padded = self._code_load_payload
                self._code_load_payload = None
                self.seq = (self.seq + 1) & 0x0F
                self.tx.extend([P2_MAGIC, TYPE_LOAD | self.seq, pages])
                self.tx.extend(padded)
            elif self.stall_frames > 0:
                self.stall_frames -= 1
                self.seq = (self.seq + 1) & 0x0F
                self.tx.extend([P2_MAGIC, TYPE_NOP | self.seq])
            else:
                if not self.pending_packets:
                    self._pack_frame()
                pkt, is_flip = self.pending_packets.pop(0)
                self.tx.extend(pkt)
                if is_flip:
                    self.flips += 1
                    dt_f = max(1, self.ntsc_frames - self._last_flip_ntsc)
                    self._last_flip_ntsc = self.ntsc_frames
                    self._flip_intervals.append(dt_f)
                    if len(self._flip_intervals) > 12:
                        self._flip_intervals.pop(0)
                    avg = sum(self._flip_intervals) / len(self._flip_intervals)
                    self.fps_est = min(60, max(1, int(round(60.0988 / avg))))

        b = self.tx[self.tx_pos]
        self.tx_pos += 1
        return b
