# Controller Port 2 (`$4017`) Streaming Protocol

The optional P2 Graphics & Feature Upgrade (`src/p2_stream.s` -> `build/p2_stream.bin`)
boots through the exact same Super Mario Bros. World 1-2 ACE loader as the standalone
1,280-byte RAM edition (`build/doom_ram.bin`). Without a P2 streamer, the standalone
game runs purely on the NES 6502; with a P2 streamer attached, the console boots the
streaming kernel for 15-60 fps double-buffered visuals and leaves the door open for
online multiplayer.

## Transport & Input Model

- **NES -> P2:** Standard `$4016` strobe (`1 -> 0`) followed by 8 MSB-first reads of
  `$4017` bit 0 (1 byte per strobe). Works on unmodified NES hardware and `tas/nes.c`.
- **P1 input (passive tap):** On real hardware (pass-through Y-cable) and in `tas/play.py`,
  the external host/adapter reads Controller 1 passively. Zero NES CPU cycles are spent
  sending local buttons back out, and the same transport handles both local single-player
  streaming and remote multiplayer relays.

## Packet Frame

Every NTSC frame during active display, the 6502 reads one byte from `$4017`:

- Anything other than `$A5` (e.g. `$00` while waiting for a remote peer): idle frame;
  the console waits for VBlank and keeps the current screen steady at 60 Hz.
- `$A5` (`P2_MAGIC`): start of a framed packet:

| Byte | Field | Meaning |
|---|---|---|
| 0 | `MAGIC` | `$A5` |
| 1 | `HEADER` | `[type:3 \| flip:1 \| seq:4]` |
| 2.. | `PAYLOAD` | Depends on `type` |

### Packet Types (`HEADER & $E0`)

- **`$00` (`NOP`)**: Heartbeat / stall frame (no payload). Used when waiting for a
  remote multiplayer peer without dropping video sync.
- **`$20` (`VBL_STREAM`)**: Graphics, OAM, and real 2A03 APU update:
  1. `apu_cnt` (1 byte), followed by `apu_cnt` pairs of `(reg_offset, value)` written
     immediately to `$4000 + reg_offset` during active display.
  2. `oam_cnt` (1 byte):
     - `0`: leave OAM shadow (`$0200-$02FF`) untouched (used on non-flip build frames).
     - `$FF`: hide all 64 sprites (`Y = $FF`).
     - `1..64`: read `oam_cnt * 4` bytes into OAM starting at sprite 0, then hide
       the remaining sprites (`oam_cnt..63`).
  3. `vbl_len` (1 byte, `0..220`), followed by `vbl_len` VBlank command bytes staged
     into `$0101..$01DF` (terminated by `$00`) and blitted via a stack-pop `PLA / STA $2007`
     sled (8.0 CPU cycles/byte) during VBlank:
     - `$00`: end of VBlank stream.
     - `$01..$20`: 20-row vertical viewport column (`col = cmd - 1`, rows 4-23 of the
       hidden back nametable `$2080+col` or `$2480+col`), followed by 20 tile bytes.
     - `$81..$98`: horizontal VRAM run (`len = cmd & $3F`, `1..24` bytes, `+1` increment),
       followed by `addr_hi`, `addr_lo`, and `len` data bytes (attributes, HUD, palettes).
  4. If `FLAG_FLIP` (`HEADER & $10`) is set: after blitting, run `OAMDMA` (`$4014`)
     and atomically swap the displayed and hidden nametables (`$2000` <-> `$2400`).
- **`$40` (`NET_INPUT`, reserved)**: `[len] [payload...]` reserved for lockstep 2P
  controller packets. (Host-rendered online multiplayer can also run directly over
  `VBL_STREAM` by rendering remote players in the host's entity pass.)
- **`$60` (`CODE_LOAD`)**: `[pages] [pages * 256 bytes]` turns rendering off, copies a
  relocatable 29-byte loader to `$0080`, loads `pages` (1..5) pages into `$0300..`, and
  jumps to `$0300`. Enables live kernel swaps (e.g. P2 upgrade <-> standalone `doom_ram.bin`
  or a future lockstep netplay kernel) without rebooting SMB.

## Cycle & Bandwidth Budgets (NTSC)

- **Active display:** ~27,500 CPU cycles. Bulk P2 reads run at ~115 cycles/byte; keeping
  total packet payload <= 210 bytes/frame leaves >3,300 cycles slack before VBlank.
- **VBlank:** 2,273 CPU cycles. One 20-row vertical column takes ~189 cycles; a 24-byte
  horizontal run takes ~240 cycles; `OAMDMA` takes 514 cycles. Staying <= 1,920 VBlank
  cycles/frame guarantees zero non-VBlank PPU writes even with `$2002` polling jitter.
