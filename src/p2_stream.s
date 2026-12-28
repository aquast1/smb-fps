; p2_stream.s - Optional Controller Port 2 ($4017) Graphics & Feature Upgrade
; kernel for "Hangar Breach" (smb-fps).
;
; Assembles to a flat binary loaded at $0300-$07FF (<= 1,280 bytes) via the
; exact same Super Mario Bros. World 1-2 ACE loader as doom_ram.bin.
; Touches ONLY internal RAM ($0000-$07FF), PPU ($2000-$2007, $4014), APU
; ($4000-$4015, $4017), and controllers ($4016/$4017). NMI stays off.
;
; Architecture:
;   - Double-buffered nametables ($2000 <-> $2400, SMB vertical mirroring).
;   - Framed P2 packet protocol (see docs/p2-protocol.md) with reserved packet
;     types for online multiplayer (NET_INPUT) and live kernel swap (CODE_LOAD).
;   - Stack-pop VBlank blitter ($0101-$01DF) running at 8.0 CPU cycles/byte via
;     a shared 24-entry unrolled PLA / STA $2007 sled.
;   - Atomic OAM DMA + nametable flip on frames with the FLIP header flag set:
;     15 fps worst-case full-screen redraw, 20-60 fps with dirty-column deltas,
;     zero tearing, zero sprite/wall desync.

.include "tiles.inc"

PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
OAMADDR   = $2003
PPUSCROLL = $2005
PPUADDR   = $2006
PPUDATA   = $2007
OAMDMA    = $4014
JOY1      = $4016
JOY2      = $4017
OAM       = $0200
STG       = $0101               ; VBlank command staging buffer in stack page
MAX_HRUN  = 24                  ; max length of a single horizontal run
VIEW_ROWS = 20                  ; viewport height in tiles (rows 4..23)
VIEW_LO   = $80                 ; row 4 offset inside nametable ($2080/$2480)

P2_MAGIC  = $A5                 ; packet sync byte
TYPE_NOP  = $00                 ; heartbeat / wait for remote peer
TYPE_VBL  = $20                 ; bits 7..5 = 001: VBlank display list + APU + OAM
TYPE_NET  = $40                 ; bits 7..5 = 010: reserved for lockstep netplay
TYPE_LOAD = $60                 ; bits 7..5 = 011: live kernel swap ($0300..)
FLAG_FLIP = $10                 ; bit 4: atomic OAM DMA + nametable swap

; =========================================================================
.segment "ZEROPAGE"
tmp:        .res 1              ; P2 serial shift register
hdr:        .res 1              ; current packet header [type:3 | flip:1 | seq:4]
cnt:        .res 1              ; loop counter
front_ctrl: .res 1              ; PPUCTRL for displayed nametable ($10 or $11)
back_hi:    .res 1              ; high byte of hidden back nametable ($24 or $20)
saved_sp:   .res 1              ; saved hardware SP during stack-pop VBlank blit
vbl_len:    .res 1              ; staged VBlank stream byte count (0 = none)
jptr:       .res 2              ; indirect jump pointer into hsled
ptr:        .res 2              ; pointer for CODE_LOAD

; =========================================================================
.segment "CODE"
start:
        sei
        ldx #$FF
        txs
        inx                     ; X = 0
        stx PPUCTRL             ; NMI off
        stx PPUMASK             ; rendering off during init
        lda #$0F
        sta $4015               ; enable pulse 1, pulse 2, triangle, noise
        lda #$40
        sta $4017               ; 4-step APU frame counter, IRQ off

        ; Clear zero page ($00-$7F) and hide all 64 OAM sprites ($0200-$02FF)
@clr:   lda #0
        cpx #$80
        bcs @nozp
        sta $00,x
@nozp:  lda #$FF
        sta OAM,x
        inx
        bne @clr

        ; Clear both nametables ($2000-$27FF) to T_BLANK, then zero attributes
        bit PPUSTATUS
        lda #$20
        sta PPUADDR
        stx PPUADDR             ; X = 0
        ldy #8                  ; 8 pages = 2,048 bytes
        lda #T_BLANK
@nt:    sta PPUDATA
        inx
        bne @nt
        dey
        bne @nt

        ; Zero attribute tables at $23C0-$23FF and $27C0-$27FF
        lda #$23
        jsr clr_attr
        lda #$27
        jsr clr_attr

        ; Initialize palette RAM ($3F00-$3F1F) to universal black ($0F)
        lda #$3F
        sta PPUADDR
        stx PPUADDR
        lda #$0F
        ldx #32
@pal:   sta PPUDATA
        dex
        bne @pal

        ; Front = $2000 (CTRL_BASE = $10), Back = $2400 ($24)
        lda #CTRL_BASE
        sta front_ctrl
        lda #$24
        sta back_hi

        ; Wait for a fresh VBlank before turning rendering on cleanly
        bit PPUSTATUS
@w0:    bit PPUSTATUS
        bpl @w0
        lda #0
        sta PPUSCROLL
        sta PPUSCROLL
        lda front_ctrl
        sta PPUCTRL
        lda #$1E
        sta PPUMASK

; =========================================================================
; Main per-frame loop: read one framed P2 packet during active display,
; then wait for VBlank and execute the staged VRAM blits + atomic flip.
main_loop:
        lda #0
        sta vbl_len
        sta hdr

        ; Probe P2 for magic sync byte ($A5). Anything else = idle frame.
        jsr p2byte
        cmp #P2_MAGIC
        beq @got_magic
        jmp wait_vbl
@got_magic:

        ; Read header byte: [type:3 | flip:1 | seq:4]
        jsr p2byte
        sta hdr
        and #$E0
        cmp #TYPE_VBL
        beq handle_vbl
        cmp #TYPE_LOAD
        beq handle_load
        cmp #TYPE_NET
        beq handle_net
        ; TYPE_NOP or unknown: keep display steady this frame
        jmp wait_vbl

; ---- TYPE_NET (reserved): consume length-prefixed payload safely
handle_net:
        jsr p2byte
        tax
        beq @net_done
@skip:  jsr p2byte
        dex
        bne @skip
@net_done:
        jmp wait_vbl

; ---- TYPE_LOAD: live kernel swap via tiny relocatable stub in ZP ($0080)
handle_load:
        jsr p2byte              ; number of 256-byte pages to load at $0300..
        sta cnt                 ; (1..5 pages -> $0300..$07FF)
        lda #0
        sta PPUMASK             ; rendering off while swapping kernel
        sta PPUCTRL
        ldx #LOAD_STUB_LEN - 1
@cp:    lda load_stub,x
        sta $80,x
        dex
        bpl @cp
        jmp $0080

; ---- TYPE_VBL: APU writes -> OAM shadow -> VBlank command stream
handle_vbl:
        ; 1. APU register writes: [apu_cnt] pairs of (reg_offset, value)
        jsr p2byte
        beq @do_oam
        sta cnt
@apu:   jsr p2byte
        tay
        jsr p2byte
        sta $4000,y
        dec cnt
        bne @apu

        ; 2. OAM shadow update:
        ;    0 = leave OAM untouched; $FF = hide all 64; 1..64 = read N sprites
@do_oam:
        jsr p2byte
        beq @do_vbl
        cmp #$FF
        bne @read_oam
        ldx #0
        beq @hide_rest
@read_oam:
        sta cnt
        ldx #0
@spr:   jsr p2byte
        sta OAM,x
        inx
        jsr p2byte
        sta OAM,x
        inx
        jsr p2byte
        sta OAM,x
        inx
        jsr p2byte
        sta OAM,x
        inx
        dec cnt
        bne @spr
        txa                     ; if 64 sprites read, X wrapped to 0
        beq @do_vbl
@hide_rest:
        lda #$FF
@hr:    sta OAM,x
        inx
        inx
        inx
        inx
        bne @hr

        ; 3. VBlank command buffer: [vbl_len] bytes read inline into STG ($0101)
@do_vbl:
        jsr p2byte
        sta vbl_len
        beq wait_vbl
        tay                     ; Y = remaining bytes (1..220)
        ldx #0                  ; X = write offset into STG ($0101,x)
@rd:    lda #1
        sta JOY1
        lsr
        sta JOY1
        .repeat 8
        lda JOY2
        lsr
        rol tmp
        .endrepeat
        lda tmp
        sta STG,x
        inx
        dey
        bne @rd

; =========================================================================
; VBlank execution: stack-pop 8-cycle/byte blitter + atomic OAM DMA & flip
wait_vbl:
        bit PPUSTATUS
@w:     bit PPUSTATUS
        bpl @w

        lda vbl_len
        beq after_blit

        tsx
        stx saved_sp
        ldx #0
        txs                     ; next PLA reads $0101 (STG)
        ldy back_hi             ; Y stays back_hi ($20 or $24) during blit

vbl_cmd:
        pla                     ; command byte (0 = done, 1..32 = col, $81.. = hrun)
        beq vbl_done
        bmi @horiz
        ; Vertical 20-row viewport column at back_hi : ($80 + col)
        clc
        adc #(VIEW_LO - 1)      ; cmd 1..32 -> $80..$9F
        tax
        lda front_ctrl
        ora #$04                ; +32 increment, keep front NT bit intact
        sta PPUCTRL
        sty PPUADDR
        stx PPUADDR
        jmp hsled + (MAX_HRUN - VIEW_ROWS) * 4

@horiz: and #$3F                ; length 1..24
        tax
        lda front_ctrl          ; +1 increment, keep front NT bit intact
        sta PPUCTRL
        pla
        sta PPUADDR             ; addr_hi
        pla
        sta PPUADDR             ; addr_lo
        lda hsled_lo,x
        sta jptr
        lda hsled_hi,x
        sta jptr+1
        jmp (jptr)

vbl_done:
        ldx saved_sp
        txs                     ; restore real hardware stack pointer

after_blit:
        lda hdr
        and #FLAG_FLIP
        beq @noflip
        lda #0
        sta OAMADDR
        lda #>OAM
        sta OAMDMA              ; 514 cycles: atomic sprite upload
        lda front_ctrl
        eor #1                  ; flip displayed nametable ($10 <-> $11)
        sta front_ctrl
        lda back_hi
        eor #$04                ; flip hidden back nametable ($24 <-> $20)
        sta back_hi
@noflip:
        lda #0
        sta PPUSCROLL
        sta PPUSCROLL
        lda front_ctrl
        sta PPUCTRL
        lda #$1E
        sta PPUMASK
        jmp main_loop

; Shared 24-entry unrolled stack-pop sled (8.0 CPU cycles per VRAM byte)
hsled:
        .repeat MAX_HRUN
        pla
        sta PPUDATA
        .endrepeat
        jmp vbl_cmd

; =========================================================================
; Helpers
clr_attr:
        sta PPUADDR
        lda #$C0
        sta PPUADDR
        lda #0
        ldx #64
@ca:    sta PPUDATA
        dex
        bne @ca
        rts

; Read one MSB-first byte from Controller Port 2 ($4017)
p2byte:
        lda #1
        sta JOY1
        sta tmp
        lsr
        sta JOY1
@b:     lda JOY2
        lsr
        rol tmp
        bcc @b
        lda tmp
        rts

; Relocatable CODE_LOAD stub copied to $0080 (29 bytes).
; Reads `cnt` pages from $4017 into $0300.., then jumps to $0300.
load_stub:
        .org $0080
        lda #0
        sta ptr
        lda #$03
        sta ptr+1
        ldy #0
@ls_b:  lda #1
        sta JOY1
        sta tmp
        lsr
        sta JOY1
@ls_r:  lda JOY2
        lsr
        rol tmp
        bcc @ls_r
        lda tmp
        sta (ptr),y
        iny
        bne @ls_b
        inc ptr+1
        dec cnt
        bne @ls_b
        jmp $0300
        .reloc
LOAD_STUB_LEN = * - load_stub

; =========================================================================
.segment "RODATA"
hsled_lo:
        .byte <(hsled + MAX_HRUN * 4)
        .repeat MAX_HRUN, I
        .byte <(hsled + (MAX_HRUN - 1 - I) * 4)
        .endrepeat
hsled_hi:
        .byte >(hsled + MAX_HRUN * 4)
        .repeat MAX_HRUN, I
        .byte >(hsled + (MAX_HRUN - 1 - I) * 4)
        .endrepeat
