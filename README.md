# smb-doom — "Hangar Breach"

An original first-person raycaster for the NES. The whole game is a 6502 payload
that runs entirely from internal RAM at `$0300–$07FF` (**1,277 / 1,280 bytes**).
A tiny NROM test cartridge boots it standalone. Its tile indices point at real
*Super Mario Bros.* CHR tiles (bricks, ground and used blocks, pipes, a ?-block,
a Koopa Troopa, a mushroom, fireballs), so on top of SMB's CHR-ROM it looks like
Doom inside SMB. `make preview` renders it that way from your own ROM.

The name, the 16×16 level (`src/hangar.map`), the pixel art and the sound are all
original. It is a Doom-*style* game and does not copy any id Software level or
music.

## Build, test, play

```sh
make            # build/smb-doom.nes (RAM edition), build/hangar-breach.nes (art edition), build/p2_stream.bin
make test       # build + tools/verify.py + tools/verify_art.py + tools/verify_p2.py
make preview    # render with SMB's real CHR: build/smb_shot_*.png + build/smb_preview.mp4
make play       # boot your SMB ROM, run the World 1-2 ACE, then play the standalone RAM edition (press G for P2 upgrade)
make play-p2    # same SMB World 1-2 ACE, with the optional P2 Graphics Upgrade enabled (15-60 fps, tear-free)
flatpak run ca._0ldsk00l.Nestopia build/smb-doom.nes   # or: make run
```

Toolchain: `ca65`/`ld65` (the Makefile adds `/home/linuxbrew/.linuxbrew/bin`
to `PATH`) and `python3`; `make preview` also needs `ffmpeg`. `make` and
`make test` need no Nintendo files: the test cartridge's CHR
(`tools/gen_chr.py`) is original placeholder art drawn at the SMB tile slots.

### SMB preview (`make preview`)

`tools/preview_smb.py` reads only the 8 KB CHR-ROM of your own *Super Mario
Bros.* (World, NROM) ROM into memory (`SMB_ROM=...`, default
`~/.local/share/smb-doom/smb.nes`), runs the payload in the `verify.py`
emulator, plays a scripted demo (look around, walk to the east door, open it,
shoot the Koopa waiting behind it twice and walk into the hangar) and writes, all in `build/`
(gitignored, so no ROM bytes or SMB-rendered images enter git):

- `smb_shot_start.png`, `smb_shot_door.png` (closed pipe door),
  `smb_shot_enemy.png`, `smb_shot_fire.png` (muzzle flash), 512×480
- `smb_preview.mp4`: the whole demo, 60 fps, 512×480 nearest neighbour,
  H.264 `yuv420p`

### Art edition (`build/hangar-breach.nes`)

`make` also builds a second cartridge from the same source (`-D ART=1`). It
runs from PRG-ROM, so the 1,280-byte limit does not apply, and it has its own
CHR: a pump shotgun with a firing animation (flash, recoil, pump) that bobs
while you walk. The level and rules are the same. `make run-art`
starts it in Nestopia.

Its art comes from PNG files. To change the weapon, edit `art/weapon.png` and
run `make`:

- The sheet is one row of 48×64 frames: idle, big flash, small flash, recoil,
  pump back. The order and timing are in `wseq` / `wticks` in `src/doom_ram.s`.
- `art/art.json` lists the sheets and the sprite and background palettes (NES
  colours).
- Each 8×8 tile can use three colours plus transparent, from one palette.
  `tools/png2chr.py` picks the best palette per tile and the nearest colours,
  and prints how many pixels it had to change.
- The build stops if a frame needs too many tiles or sprites, or has more than
  8 sprites side by side.

It also has its own wall renderer (`src/art_render.s`), which avoids the tile
grid of the RAM edition:

- Ray distances are refined to 1/128 cell and wall heights are in pixels.
- Wall edges are sloped tiles that follow the perspective.
- Wall tiles have no seams. Panel joints sit at fixed places on the walls, so
  they bunch up with distance and slide past as you move.
- Walls fade through six shades, and the floor and ceiling darken towards the
  horizon.

Columns are composed in RAM and copied by unrolled code, so every tile can
differ. The latest PPU write lands at cycle 1,649 of 2,273. `tools/gen_walls.py`
draws the tiles and tables.

### Running inside SMB (`make play`, `make play-p2`, `make video`)

`tas/` plays SMB from power-on into Mikola Lysenko's World 1-2 code execution
exploit, loads a 1,280-byte RAM payload through both controllers and either:

- hands you controller 1 in standalone 6502 mode (`make play`, needs SDL2 and a
  C compiler; press `G` in-game to toggle the P2 Graphics Upgrade),
- boots the optional **P2 Graphics & Feature Upgrade** (`make play-p2`,
  `src/p2_stream.s` + `tas/p2_host.py`), which streams double-buffered 15-60 fps
  upgraded SMB-CHR visuals, animated sprites, and 4-channel APU SFX over
  Controller Port 2 (`$4017`) using a framed, multiplayer-ready packet protocol
  (see `docs/p2-protocol.md`), or
- records a scripted run (`make video`, which also writes the FCEUX movie
  `build/tas/hangar-breach.fm2`). See `tas/VIDEO.md`.

## Controls (controller 1)

| Button | Action |
|---|---|
| Up / Down | move forward / back (wall collision with sliding) |
| Left / Right | turn |
| B | fire: muzzle flash, noise-channel gunshot, hitscan along the centre column (nearest enemy only) |
| A | open the door ahead / press the exit switch; after winning or dying, A restarts |

## The level

```
################   start bay with pillars (NW), door east to the hangar,
#......#.......#   door south to the service corridor
#.#..#.#.#.#.#.#
#.P....D.......#   east hangar: rows of columns, one sentry
#.#..#.#.#.#.#.#
#......#.....E.#
###D############
#..............#   service corridor
#.############.#
#.#....#.....#.#   twisting coolant ducts (a loop), one sentry
#.#.##.#.###.#.#
#...#..E.#.....#
###########D####   door to the control room
X.....#........#   control room, one sentry; X = exit switch (west wall)
#.......E......#
################
```

## What's in the payload

- **Raycaster.** 32 one-tile columns. Each ray marches in 1/8-cell steps
  along `dir + plane·camX`, so the step count is the perpendicular distance and
  needs no fisheye correction. Map and enemy lookups happen once
  per cell entered, not once per step. Walls have three distance tiers, and y-facing
  sides are one tier further. Doors and the exit switch have their own tiles.
  The ceiling is black and the floor dotted. The view is rows 0–27 of
  nametable 0.
- **Sub-tile walls.** Wall height is kept in half tiles (`1 + 224/t`, 2–25).
  When it is odd, the column gets a top cap (SMB `$DD`: upper half black,
  lower half wall colour) and a bottom cap (SMB `$66`: 6 rows wall, 2 black),
  so wall tops and bottoms step by 4 pixels instead of 8.
- **4-palette depth.** Every column records a kind (door, exit or wall tier).
  Each frame, with its 4 columns, writes one attribute-table column
  (`$23C0+g`, rows 0–6): each 2-column pair takes its kind's palette.
- **Frame pacing.** No NMI (`$2000` bit 7 is never set). The payload polls
  `$2002` and waits for the start of a fresh VBlank. One sweep is the game
  logic plus 32 columns, streamed 4 columns per VBlank (8 frames, about 7.5 fps
  on NTSC at best; the longest views take 12 frames, about 5 fps). Each VBlank writes the attribute column, then the HUD (2nd frame
  of a sweep) or OAM DMA (other frames), then the 4 tile columns. The latest
  PPU write measured in the test lands at cycle 2,104 of the 2,273-cycle
  VBlank.
- **Enemies.** 3 sentries (SMB Koopa Troopa tiles). The rays find them (a ray entering a live enemy's
  cell records its column span and distance). Each is drawn as a 2×3 OAM
  metasprite centred on that span, and stands lower the nearer it is. Walls
  hide them automatically. Two hits kill one (dead or unseen enemies are
  parked at Y `$EF`/`$F7`/`$FF`), and a wounded one is drawn in sprite palette 1.
  Live enemies walk one cell towards the player every 8th sweep (x first, then
  y; walls and closed doors stop them). From the next cell they hit for 7 HP
  every 4th sweep, whether or not the player is looking.
- **HUD.** Row 28: `HP 99  AM 40` plus a status word (`DEAD` / `WIN`). A 2×2
  weapon sprite (SMB mushroom) sits above it, with a muzzle-flash row (two SMB
  fireball tiles) while firing.
- **Audio.** Noise-channel gunshot (envelope and period set once at start;
  a shot writes `$400F`). The bassline from the brief was dropped to fit the
  budget (see below).

## SMB tiles and palettes (`src/tiles.inc`)

| Use | SMB tile | Palette (colours 1 / 2 / 3) |
|---|---|---|
| Near wall (tier 0) | `$47` brick | 0: `$36` peach / `$16` red / `$0F` black |
| Mid wall (tier 1) | `$B4` ground block | 1: `$36` / `$17` brown (SMB's ground colours) / `$0F` |
| Far walls (tier 2) | `$57` used (riveted) block | 2: `$10` grey / `$0C` slate / `$0F` |
| Door | `$68` vertical pipe shaft | 3: `$29` / `$1A` pipe greens / `$0F` |
| Exit switch | `$53` ?-block | 1 |
| Wall caps | `$DD` top, `$66` bottom | the wall's |
| Ceiling / floor | `$24` blank / `$AF` dot | the column's |
| HUD | digits `$00–$09`, letters `$0A–$23`, blank `$24` | 0/1 (attribute `$24`) |
| Enemy (2×3 sprite) | Koopa Troopa `$FC $A0 / $A1 $A2 / $A3 $A4` | sprite 0: `$1A` / `$30` / `$27` |
| Weapon 2×2 / flash | mushroom `$76–$79` / fireballs `$64 $65` | sprite 0 |

Colour 3 is black in every background palette (SMB's own mortar/outline
colour), which is what lets the half-filled SMB tiles act as caps against the
black ceiling. Palettes 0 and 1 share colour 1 because the HUD row's attribute
byte is `$24` (written by the same loop that blanks rows 28–29).

## Memory map

| Range | Use |
|---|---|
| `$0000–$00A0` | zero page: level state (map bits, doors + exit cell, enemies, player; copied from the payload on (re)start), column buffers (half-tile height code, kind), temporaries |
| `$0100–$01FF` | stack (a few bytes deep) |
| `$0200–$02FF` | OAM shadow (DMA via `$4014`) |
| `$0300–$07FC` | payload: CODE `$0300–$0772`, data `$0773–$07FC` |

At run time the payload touches only `$0000–$07FF`, `$2000–$2007`, `$4014`,
`$4015`, `$400C–$400F` and `$4016`.

## Byte budget (1,277 of 1,280; 3 free)

| Part | Bytes |
|---|---:|
| Init: PPU/APU off, noise setup, clear zero page and OAM, copy level state, 32-byte palette, blank HUD rows + attribute table | 85 |
| Game logic: input edges, turning, movement + collision (`try`), shooting/hitscan, door/exit use (`use`), enemy walking and attacks, death/win/restart | 274 |
| Ray setup per sweep (direction, camera plane) | 48 |
| Frame loop: pad read, attribute byte + attribute column, VBlank wait, OAM DMA, HUD, column streaming with caps (`run`) | 266 |
| Sprites: weapon + muzzle flash, enemy placement, 2×3 metasprite writer | 130 |
| Raycaster: `cast`, wall height (`calch`), map/door/exit lookup (`rcell`) | 233 |
| Math: quarter-wave sine `dirvec`, 16-bit vector add/sub | 103 |
| **Code total** | **1,139** |
| Level state: 32-byte packed map, 3 doors + exit cell, 3 enemy cells + HP, player start/HP/ammo | 49 |
| Tables: kind → tile 7, kind → attribute 7, caps 3, sprite tiles 12, HUD template 11, sine 17 | 57 |
| Palette: 4 background + 1 sprite palette; the status words fill the unused sprite palettes 1–3 | 32 |
| **Data total** | **138** |

Phase 2A paid for the caps, the attribute writes and the 3 extra palettes by
stepping rays with the shared `add2` routine, folding the exit into the door
table, parking hidden enemies off screen through the normal metasprite path,
a shorter map lookup, a ring-counter pad read and a backwards palette table
that runs straight into the blanking loop.

The build fails if `doom_ram.bin` grows past 1,280 bytes. ld65 refuses to
overflow the `RAM` area in `ld/doom_ram.cfg`, and the Makefile checks the size
again.

**Cut to fit:** a triangle-channel bassline (about 58 bytes) and a separate weapon
palette.

## Phase 2 hooks

- `src/tiles.inc` holds every tile index, palette entry and pattern-table bit,
  already mapped to SMB's CHR (sprites at `$0000`, background at `$1000`).
  Wall tiles, palettes, caps, sprite tiles and HUD text all go through small
  tables, so remapping needs no code changes.
- The payload sets up its own stack, PPU, palette and APU, and never relies on
  an NMI/IRQ handler or on anything in PRG-ROM.

## Files

| File | Purpose |
|---|---|
| `src/doom_ram.s` | the RAM payload |
| `src/tiles.inc` | tile/palette/PPUCTRL constants |
| `src/hangar.map` | level source (ASCII) |
| `src/loader.s` | NROM loader: NMI off, PPU warm-up, copy 1,280 bytes to `$0300`, `JMP $0300` |
| `ld/doom_ram.cfg`, `ld/nes_test.cfg` | ld65 configs |
| `tools/gen_map.py` | level → `build/map.inc` (packed map, doors, enemies, start, sine table) |
| `tools/gen_chr.py` | original placeholder 8 KB CHR → `build/chr.bin`, at the SMB tile indices read from `tiles.inc` |
| `src/art_render.s` | art edition: raycaster and wall renderer |
| `tools/gen_walls.py` | art edition: wall, floor and ceiling tiles, edge and distance tables |
| `src/art_cart.s`, `ld/art.cfg` | art edition: cartridge header, reset code, ld65 config |
| `art/art.json`, `art/*.png` | art edition: palettes, sheet settings and sprite sheets |
| `tools/png2chr.py` | PNG sheets → `build/art.chr` + `build/art.inc` (tiles, metasprites, palettes) |
| `tools/verify_art.py` | art edition tests; writes `build/art_shot_*.png` |
| `tools/verify.py` | size, header, static ROM-independence and emulated smoke test; writes `build/shot_*.png` |
| `tools/preview_smb.py` | `make preview`: renders the payload with your SMB ROM's CHR → `build/smb_shot_*.png`, `build/smb_preview.mp4` |

## What `make test` checks

1. `doom_ram.bin` ≤ 1,280 bytes (prints the size and headroom).
2. iNES header: `NES␚`, 1×16 KB PRG, 1×8 KB CHR, mapper 0, exactly 24,592 bytes.
   The PRG holds the payload verbatim and the CHR matches `build/chr.bin`.
3. Static ROM independence. CODE (from the ld65 map) is
   disassembled linearly. Every absolute operand must be internal RAM, a PPU
   register or an APU/pad register. Every JMP, JSR and branch must stay inside
   CODE.
4. Emulated smoke test. A Python 6502 + PPU + controller model loads the
   payload at `$0300`, fills `$8000–$FFFF` with `$02` (KIL), and treats any
   access outside the allowed map, any PC outside CODE, and any VRAM write
   outside VBlank while rendering as a failure. It runs ~2,400 frames and
   checks:
   - rendering: only `tiles.inc` view tiles, ceiling/floor rows, symmetric
     sub-tile caps, attribute rows 0–6 using several palettes, HUD attribute
     `$24`, the 4 background palettes, the HUD values, NMI off
   - a closed door ahead colouring the centre attributes with palette 3
   - turning both ways, moving forward and back
   - collision with walls and closed doors
   - B firing once per press, plus the noise trigger
   - A opening a door and walking through it
   - an enemy seen in the centre columns and drawn as 6 sprites, damaged and
     killed by hitscan, its sprite hidden once dead
   - a shot hitting the nearer of two enemies in line
   - enemies walking to the player, stopping at walls and closed doors, and
     attacking from the next cell; dead ones doing neither
   - the exit switch giving `WIN`, A restarting a fresh level
   - HP 0 giving `DEAD`

## License

[MIT](LICENSE). Borrowed code is credited in [THIRD-PARTY.md](THIRD-PARTY.md).
Super Mario Bros. is Nintendo's; no ROM data is included.
