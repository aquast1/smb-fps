; doom_ram.s - "Hangar Breach": a RAM-resident first-person raycaster.
;
; Assembled to a flat binary that runs from $0300-$07FF (<= 1,280 bytes).
; Once started it touches only internal RAM ($0000-$07FF), the PPU
; ($2000-$2007, $4014), the APU noise channel ($400C-$400F, $4015) and
; controller 1 ($4016). NMI stays off; frames are paced by polling the
; $2002 VBlank flag.
;
; One "sweep" = game logic, then 32 raycast columns streamed to nametable 0
; four columns per VBlank (8 frames), then the sprite buffer is rebuilt.

.include "tiles.inc"
.include "map.inc"

; -D ART=1 builds the art edition instead: the same game run from cartridge
; ROM (src/art_cart.s), with PNG art and an animated weapon. Without it the
; output is the RAM payload.
.ifdef ART
.include "art.inc"
.include "walls.inc"
.export start
WEAPONX   = 104                 ; weapon frame position: centred, on the HUD
WEAPONY   = 159
ENEMYOAM  = 46 * 4              ; weapon sprites first (in front), then enemies
.macro COPY_COLUMNS             ; copy buf to VRAM (in VBlank, +32 increment set)
        .repeat 4, C
        lda #$20
        sta PPUADDR
        lda cbase
        .if C
        ora #C
        .endif
        sta PPUADDR
        .repeat 28, R
        lda buf + C * 28 + R
        sta PPUDATA
        .endrepeat
        .endrepeat
.endmacro
.endif

PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
OAMADDR   = $2003
PPUSCROLL = $2005
PPUADDR   = $2006
PPUDATA   = $2007
OAMDMA    = $4014
JOY1      = $4016
OAM       = $0200

NENEMY = 3
EHP0   = 2              ; shots to kill an enemy
HP0    = 99
AMMO0  = 40
DMG    = 7              ; damage per attack (every 4th sweep, from the next cell)

; =========================================================================
.segment "ZEROPAGE"
; --- block copied from initdata on (re)start: order must match ---
map:     .res 32        ; wall bits (doors are not walls): byte = row + 16*(x>=8), bit7 = (x&7)==0
doors:   .res NDOORS+1  ; closed door cells (yyyyxxxx), $FF once opened; exit
epos:    .res NENEMY    ; enemy cells
ehp:     .res NENEMY    ; 0 = dead
pxl:     .res 1         ; player x, 4.12 fixed (high nibble of pxh = cell)
pxh:     .res 1
pyl:     .res 1
pyh:     .res 1
ang:     .res 1         ; low 6 bits: 0 = east, +1 = 5.6 deg clockwise
hp:      .res 1
ammo:    .res 1
copyend:
; --- cleared on (re)start ---
state:   .res 1         ; 0 play, 1 dead, 2 won
emin:    .res NENEMY    ; first column the enemy was seen in ($FF = unseen)
target:  .res 1         ; enemy hit by the centre ray ($FF = none); after emin!
emax:    .res NENEMY    ; last column it was seen in
edist:   .res NENEMY    ; ray distance where first seen
rxl:     .res 1         ; ray / probe position (same layout as pxl..pyh)
rxh:     .res 1
ryl:     .res 1
ryh:     .res 1
rdxl:    .res 1         ; ray step per t (1/8 cell along the view axis)
rdxh:    .res 1
rdyl:    .res 1
rdyh:    .res 1
raxl:    .res 1         ; ray direction accumulator, 16x scale
raxh:    .res 1
rayl:    .res 1
rayh:    .res 1
vxl:     .res 1         ; dirvec output / per-column plane increment
vxh:     .res 1
vyl:     .res 1
vyh:     .res 1
t:       .res 1         ; ray steps = perpendicular distance in 1/8 cells
col:     .res 1         ; next column to cast
cbase:   .res 1         ; first column of the pending 4
colh:    .res 32        ; wall half-height (tiles) per column
colt:    .res 32        ; wall tile per column
seen:    .res 1         ; enemy already recorded in this column
lastc:   .res 1         ; cell the ray is in (looked up once per cell)
tmp:     .res 1
tmp3:    .res 1
tmp4:    .res 1
shcnt:   .res 1
dang:    .res 1
joy:     .res 1         ; buttons seen during this sweep (ORed per frame)
joyprev: .res 1
joynew:  .res 1
flash:   .res 1
sweepc:  .res 1
xsav:    .res 1
ysav:    .res 1
esav:    .res 1
pcel:    .res 1         ; player's cell
cand:    .res 1         ; cell an enemy wants to enter
mask:    .res 1         ; axis being tried: $0F = x, $F0 = y
pattr:   .res 1         ; sprite palette for meta
.ifdef ART
moving:  .res 1         ; Up/Down held: the weapon bobs
wstep:   .res 1         ; step in wseq, 0 = idle
wtick:   .res 1         ; frames left in this step
wbob:    .res 1         ; bob phase, 1/4 steps
wkey:    .res 1         ; pose now in OAM: $80 | bob * 8 | frame
wx:      .res 1
wy:      .res 1
wptr:    .res 2
ccol:    .res 1         ; next column to cast (runs one ahead of col)
prevc:   .res 1         ; cell in front of the wall that was hit
hkind:   .res 1         ; door / exit kind, $FF = wall
fine:    .res 1         ; 1/16 steps within the last ray step
fstep:   .res 1
pal16:   .res 1         ; palette of the current column pair * 16
ofs:     .res 1         ; column's offset in buf
capi:    .res 1         ; edge shape: slope * 8 + pixel row
crow:    .res 1         ; rows above the wall
ccnt:    .res 1
btile:   .res 1
top:     .res 1
bot:     .res 1
tent:    .res 1         ; cell being checked for a skipped corner, or 0
save:    .res 8         ; probe and step meanwhile
.endif

COPYLEN = copyend - map

; =========================================================================
.segment "CODE"
start:
        sei                     ; (2A03 has no decimal mode: no CLD needed)
        ldx #$FF
        txs
        inx
        stx PPUCTRL             ; NMI off
        stx PPUMASK             ; rendering off (safe to write VRAM)
        lda #$08
        sta $4015               ; noise channel on; envelope decay 8 and
        sta $400C               ; period 8 stay set, so a shot only has
        sta $400E               ; to write $400F
@clr:   lda #0
        sta $00,x
        lda #$FF
        sta OAM,x               ; hide all sprites
        inx
        bne @clr
        ldx #COPYLEN-1
@cp:    lda initdata,x
        sta map,x
        dex
        bpl @cp
        bit PPUSTATUS
        lda #$3F
        sta PPUADDR
        inx                     ; X = 0
        stx PPUADDR
        ldx #31
@pal:   lda palette,x           ; $3F00-$3F1F, stored backwards
        sta PPUDATA
        dex
        bpl @pal
        lda #$23                ; X = $FF: 128 x T_BLANK at $2380-$23FF =
        sta PPUADDR             ; rows 28-29 blank; the attribute table gets
        lda #$80                ; $24 too (HUD row: palettes 0/1, which share
        sta PPUADDR             ; colour 1); sweeps rewrite rows 0-27
        lda #T_BLANK
@nt:    sta PPUDATA
        dex
        bmi @nt

; =========================================================================
; Game logic, once per sweep
sweep:
        lda joy
        ldx #0
        stx joy
        tay
        eor joyprev
        sty joyprev
        and joyprev
        sta joynew              ; newly pressed this sweep
        lsr flash               ; muzzle flash lasts one sweep
        lda state
        beq @play
        bit joynew              ; dead / won: A restarts
        bmi start
        jmp setup
@play:  tya                     ; bits: A B Sel St U D L R
        lsr
        bcc :+
        inc ang
        inc ang
:       lsr
        bcc :+
        dec ang
        dec ang
:       tya
        and #$0C
.ifdef ART
        sta moving
.endif
        beq @nomove
        cmp #8                  ; C = 1: Up (wins if both)
        lda ang
        bcs :+
        eor #32                 ; backwards = forwards at angle + 180 deg
:       ldy #3                  ; step 1/4 cell per axis if 1/2 cell ahead is free
        jsr dirvec
        ldx #pxl
        ldy #vxl
@try:   jsr add1                ; per axis: probe two steps ahead, keep one
        jsr add1                ; if that cell is open, else none
        stx xsav
        sty ysav
        jsr pcell
        jsr rcell
        ldx xsav
        ldy ysav
        bcc :+
        jsr sub1
:       jsr sub1
        inx
        inx
        iny
        iny
        cpx #pyl+2
        bne @try
@nomove:
        bit joynew
        bvc @nos                ; B: fire
        lda ammo
        beq @nos
        sta $400F               ; gunshot (length index = ammo/8, never 0)
        dec ammo
        inc flash
.ifdef ART
        lda #1                  ; play the firing animation from the top
        sta wstep
        lda wticks+1
        sta wtick
.endif
        ldx target              ; hitscan: whatever the centre ray met first
        bmi @nos
        dec ehp,x
@nos:   bit joynew
        bpl @ai                 ; A: use. Probe 1/2, 1, 3/2 cells ahead for
        jsr pcell               ; a door (open it) or the exit (win)
        lda ang
        ldy #4
        jsr dirvec
@p:     dec shcnt               ; 4 after dirvec: three probes
        beq @ai
        ldx #rxl
        ldy #vxl
        jsr add2
        jsr rcid
        jsr rcell
        bcc @p
        bmi @ai                 ; plain wall
        cpy #NDOORS
        bne @op
        lda #2
        sta state
@op:    lda #$FF                ; out of the table: a door is open, the
        sta doors,y             ; pressed switch turns into plain wall
@ai:    inc sweepc              ; every 4th sweep each live enemy hits the
        lda sweepc              ; player from the next cell, and every 8th
        and #3                  ; it walks one cell closer (x first, then y)
        bne setup
        jsr pcell
        sta pcel
        ldx #NENEMY-1
@e:     lda ehp,x
        beq @n
        lda epos,x
        cmp pcel
        beq @atk                ; player walked into its cell
        lda #$0F
@ax:    sta mask
        and pcel
        sta tmp
        lda epos,x
        and mask
        cmp tmp
        beq @nax                ; already level on this axis
        lda mask
        and #$11                ; one cell: +/-1 or +/-16
        bcc :+
        eor #$FF                ; C = 1 completes the negation
:       adc epos,x
        cmp pcel
        beq @atk
        sta cand
        lda sweepc
        and #4
        bne @n
        stx esav
        lda cand
        jsr rcell
        ldx esav
        bcs @nax                ; wall or closed door: try the other axis
        lda cand
        sta epos,x
        bcc @n
@nax:   lda mask
        eor #$FF
        bmi @ax                 ; $0F -> $F0 -> done
        bpl @n
@atk:   lda hp                  ; C = 1 here
        sbc #DMG
        bcs :+
        lda #1
        sta state
        lsr                     ; A = 0
:       sta hp
@n:     dex
        bpl @e

; -------------------------------------------------------------------------
; Ray setup: racc = 64*dir - 16*2*plane (16x scale), v = 2*plane per column
setup:
        lda ang
        ldy #6
        jsr dirvec
        ldx #3
@s1:    lda vxl,x
        sta raxl,x
        lda #$FF                ; nothing seen yet: emin[0..2] and target
        sta emin,x
        dex
        bpl @s1
        lda ang
        clc
        adc #48
        ldy #5                  ; -16 * v (v = 2 * plane)
        jsr dirvec
        ldx #raxl
        ldy #vxl
        jsr add2
        lda dang                ; = ang + 48
        eor #32
        ldy #1
        jsr dirvec
        sty col                 ; Y = 0 after dirvec
.ifdef ART
        sty ccol
.endif

; -------------------------------------------------------------------------
; Per frame: cast 4 columns, read the pad, wait for VBlank, write them
frame:
.ifdef ART
        jsr cast4
.else
        lda col
        sta cbase
@cast:  jsr cast
        lda col
        and #3
        bne @cast
.endif
        lda #1
        sta JOY1
        sta tmp                 ; ring counter: the 1 falls out after 8 reads
        lsr
        sta JOY1
@j:     lda JOY1
        lsr
        rol tmp
        bcc @j
        lda tmp
        ora joy
        sta joy
.ifdef ART
        jsr weapon
.endif
        ldx cbase               ; attribute byte for these 4 columns:
        ldy colt+2,x            ; palette of columns 2-3 (bits 2-3, 6-7)
        lda kpal,y
        asl
        asl
        ldy colt,x              ; | palette of columns 0-1 (bits 0-1, 4-5)
        ora kpal,y
        tay
        bit PPUSTATUS           ; wait for the start of a fresh VBlank
@w:     bit PPUSTATUS
        bpl @w
        txa                     ; --- VBlank. Attribute column: $23C0 +
        lsr                     ; cbase/4 + 8*row, rows 0-6 (C = 0 here)
        lsr
        ora #$C0
@a:     ldx #$23
        stx PPUADDR
        sta PPUADDR
        sty PPUDATA
        adc #8
        cmp #$F8
        bcc @a
        lda col                 ; HUD on the 2nd frame of a sweep:
        cmp #8                  ; row 28 from column 2, template tiles or
        bne @dma                ; $80|zp = 2-digit number, then status word
        lda #$23
        sta PPUADDR
        lda #$82
        sta PPUADDR
        ldy #0
@hl:    lda hudtmpl,y
        bpl @hc
        and #$7F
        tax
        lda 0,x
        ldx #0
@ht:    cmp #10
        bcc @ho
        sbc #10
        inx
        bne @ht
@ho:    stx PPUDATA             ; (digit tiles are $00-$09)
.assert T_DIGIT0 = 0, error, "HUD digits must start at tile 0"
@hc:    sta PPUDATA
        iny
        cpy #HUDLEN
        bne @hl
        lda state
        asl
        asl
        tax
        ldy #4
@hm:    lda msg,x
        sta PPUDATA
        inx
        dey
        bne @hm
        beq @cols               ; (no OAM DMA on the HUD frame)
@dma:   lda #>OAM               ; sprites (OAMADDR is 0 after rendering)
        sta OAMDMA
@cols:  lda #CTRL_INC32         ; --- 4 wall columns, top to bottom
        sta PPUCTRL
.ifdef ART
        COPY_COLUMNS
.else
        ldx cbase
@k:     lda #$20
        sta PPUADDR
        stx PPUADDR
        lda colh,x              ; s = 27 - h4: s/2 = ceiling rows,
        lsr                     ; C = 1 if the height is whole tiles
        sta tmp
        tay
        lda #0
        rol
        sta tmp3                ; 0 = half-tile caps, 1 = none
        lda #T_CEIL
        jsr run
        ldy tmp3                ; top cap (or one more ceiling tile)
        lda capt,y
        sta PPUDATA
        ldy colt,x
        lda ktile,y
        pha
        lda #14                 ; C = 0: wall = 2 * (13 - ceiling rows)
        sbc tmp
        asl
        tay
        pla
        jsr run
        ldy tmp3                ; bottom cap (or one more floor tile)
        lda capb,y
        sta PPUDATA
        ldy tmp
        lda #T_FLOOR
        jsr run
        inx
        cpx col
        bne @k
.endif
        lda #0
        sta PPUSCROLL
        sta PPUSCROLL
        lda #CTRL_BASE
        sta PPUCTRL
        lda #$1E
        sta PPUMASK
        lda col
        cmp #32
        beq sprites
        jmp frame

; -------------------------------------------------------------------------
; Sprites: weapon (+muzzle flash) and enemy metasprites into the OAM buffer
sprites:
.ifdef ART
        ldy #ENEMYOAM           ; (the weapon is drawn by `weapon`)
.else
        lda #199-24             ; (its tiles are rows 3-5 of sprtiles)
        sta tmp3
        lda #120
        sta tmp4
        ldx #11                 ; weapon tiles: sprtiles[6..11]
        ldy #0
        sty pattr
        jsr meta
        ldx flash
        bne @en
        dex                     ; hide the flash row
        stx OAM+16
        stx OAM+20
@en:
.endif
        ldx #NENEMY-1
@e:     stx esav
        lda emin,x
        bmi @hide
        sec
        adc emax,x
        asl
        asl
        sbc #7                  ; C = 0: centre column * 8 - 8
        bcs :+
        lda #0
:       sta tmp4
        lda edist,x
        jsr calch
        asl
        eor #$FF                ; 142 - 2s = 88 + 2 * h4:
        adc #143                ; nearer enemies stand lower (C = 1 after)
        bcs @show
@hide:  lda #$EF                ; rows at $EF/$F7/$FF: all off screen
@show:  sta tmp3
        ldx esav                ; (calch clobbers X)
        lda ehp,x               ; one hit left: palette 1
        and #1
        sta pattr
        ldx #5
        jsr meta
@nx:    ldx esav
        dex
        bpl @e
        jmp sweep

; meta: 2x3 metasprite at (tmp4, tmp3), palette pattr, tiles sprtiles[X-5..X]
; -> OAM[Y]. X = 5 or 11; column = X & 1, row = X / 2
meta:
@t:     txa
        and #$FE
        asl
        asl
        adc tmp3
        sta OAM,y
        lda sprtiles,x
        sta OAM+1,y
        lda pattr
        sta OAM+2,y
        txa
        and #1
        asl
        asl
        asl
        adc tmp4
        sta OAM+3,y
        iny
        iny
        iny
        iny
        dex
        bmi @r
        cpx #5
        bne @t
@r:     rts

run:    sta PPUDATA             ; Y >= 1
        dey
        bne run
        rts

.ifdef ART
.include "art_render.s"
.else
; -------------------------------------------------------------------------
; cast: march one ray in 1/8-cell steps along (dir + plane*camX). The step
; count t is the perpendicular distance, so there is no fisheye correction.
cast:
        ldx #3
@c1:    lda raxl,x
        sta rdxl,x
        lda pxl,x
        sta rxl,x
        dex
        bpl @c1
        ldy #4                  ; ray step = racc / 16 (arithmetic shift)
@sh:    ldx #2
@sx:    lda rdxh,x
        cmp #$80
        ror rdxh,x
        ror rdxl,x
        dex
        dex
        bpl @sx
        dey
        bne @sh
        sty t                   ; Y = 0
        sty seen
        sty lastc               ; (cell 0 is a border wall)
        ldx #raxl
        ldy #vxl
        jsr add2
@st:    inc t
        ldx #rxl
        ldy #rdxl
        jsr add2
        jsr rcid
        cmp lastc
        beq @st                 ; still in the same cell
        sta lastc
        jsr rcell
        bcs @hit
        lda seen                ; open cell: is a live enemy standing here?
        bne @st
        lda lastc
        ldx #NENEMY-1
@el:    cmp epos,x
        bne @en
        ldy ehp,x
        beq @en
        inc seen
        lda col
        sta emax,x
        cmp #16
        bne :+
        stx target
:       ldy emin,x
        iny
        bne @st
        sta emin,x
        lda t
        sta edist,x
        bne @st                 ; (t is never 0)
@en:    dex
        bpl @el
        bmi @st
@hit:   bpl @tile               ; door / exit: kind = Y (0..NDOORS)
        ldx #rxl                ; undo the x step: still inside the wall
        ldy #rdxl               ; means a y-facing side -> one shade darker
        jsr sub1
        jsr rcid
        jsr rcell               ; C = 1 if still solid
        lda t
        and #$F0
        adc #$0F                ; shade = (t + side*16) / 16, max 2
        ror
        lsr
        lsr
        lsr
        cmp #2
        bcc :+
        lda #2
:       ora #4                  ; walls: kind 4..6
        tay
@tile:  lda t
        jsr calch
        ldx col
        sta colh,x
        sty colt,x
        inc col
        rts
.endif

; calch: A = t -> A = s = 27 - h4, where h4 = wall half-height in half
; tiles = 1 + min(24, 224/t), 2..25 (t <= 181 in a 16x16 map). Keeps Y.
calch:
.ifdef ART
        tax
        lda calctab,x
        rts
.else
        sta tmp
        lda #224
        ldx #26
@d:     sec
        sbc tmp
        bcc @e
        dex
        cpx #2
        bne @d
@e:     txa
        rts
.endif

.ifdef ART
; weapon: once per frame, step the animation and bob; rebuild the weapon's
; OAM entries only when the pose changed.
weapon: ldx wstep
        beq @bob
        dec wtick
        bne @bob
        inx
        lda wticks,x
        bne :+
        tax                     ; end of the sequence: idle
:       stx wstep
        sta wtick
@bob:   lda moving
        beq :+                  ; standing still: back to the centre
        inc wbob
        lda wbob
:       sta wbob
        asl                     ; phase / 4 in bits 3-5
        and #$38
        ora wseq,x
        ora #$80
        cmp wkey
        beq @r
        sta wkey
        and #7
        tax
        lda weapon_lo,x
        sta wptr
        lda weapon_hi,x
        sta wptr+1
        lda wkey
        lsr
        lsr
        lsr
        and #7
        tax
        clc
        lda bobx,x
        adc #WEAPONX
        sta wx
        clc
        lda boby,x
        adc #WEAPONY
        sta wy
        ldx #0
        ldy #0
@s:     lda (wptr),y
        cmp #$FF
        beq @hide
        clc
        adc wy
        sta OAM,x
        iny
        lda (wptr),y
        sta OAM+1,x
        iny
        lda (wptr),y
        sta OAM+2,x
        iny
        lda (wptr),y
        clc
        adc wx
        sta OAM+3,x
        iny
        inx
        inx
        inx
        inx
        bne @s
@hide:  cpx #ENEMYOAM           ; A = $FF: park the unused entries
        beq @r
        sta OAM,x
        inx
        inx
        inx
        inx
        bne @hide
@r:     rts
.endif

; rcell: A = cell id -> C = 1 if solid. Then N = 0: door or exit, Y = its kind
; (0..NDOORS-1 door, NDOORS exit); N = 1: wall. Clobbers A, X, Y.
rcell:  ldy #NDOORS
@d:     cmp doors,y
        beq @r                  ; C = 1; N = 0
        dey
        bpl @d
        tay
        and #7
        tax
        tya
        lsr
        lsr
        lsr
        lsr                     ; C = x >= 8
        bcc :+
        adc #15
:       tay                     ; row + 16 * (x >= 8)
        lda map,y
@s:     asl
        dex
        bpl @s                  ; leaves N = 1
@r:     rts

; pcell: copy the player's position to the probe, then rcid
pcell:  lda pxh
        sta rxh
        lda pyh
        sta ryh
; rcid: A = cell id (yyyyxxxx) of (rxh, ryh); keeps X and Y
rcid:   lda rxh
        lsr
        lsr
        lsr
        lsr
        eor ryh
        and #$0F
        eor ryh
        rts

; dirvec: A = angle, Y = shift (1..6) -> vx = cos<<Y, vy = sin<<Y (16-bit)
dirvec: sty shcnt
        sta dang
        ldx #2
        jsr sinc
        lda dang
        clc
        adc #16
        ldx #0
sinc:   and #63                 ; quarter-wave sine lookup, 127 = 1.0
        sta tmp
        and #31
        cmp #16
        bcc :+
        eor #$1F
        adc #0                  ; 32 - (a & 31)
:       tay
        lda qsin,y
        ldy tmp
        cpy #32
        bcc :+
        eor #$FF
        adc #0                  ; negate (C = 1)
:       sta vxl,x
        ora #$7F                ; sign extend
        bmi :+
        lda #0
:       sta vxh,x
        ldy shcnt
@l:     asl vxl,x
        rol vxh,x
        dey
        bne @l
        rts

; add2: 16-bit vector at zp Y added to zp X; add1 / sub1: one coordinate
add2:   jsr add1
        inx
        inx
        iny
        iny
add1:   clc
        lda 0,x
        adc a:0,y
        sta 0,x
        lda 1,x
        adc a:1,y
        sta 1,x
        rts
sub1:   sec
        lda 0,x
        sbc a:0,y
        sta 0,x
        lda 1,x
        sbc a:1,y
        sta 1,x
        rts

; =========================================================================
.segment "RODATA"
initdata:
        MAP_BYTES
        DOOR_BYTES
        .byte EXITCELL          ; doors[NDOORS] = exit switch
        ENEMY_BYTES
        .byte EHP0, EHP0, EHP0
        .byte 0, PSTART_X, 0, PSTART_Y, 0, HP0, AMMO0
; per column kind: 0..NDOORS-1 door, NDOORS exit, 4..6 wall shade
ktile:  .repeat NDOORS
        .byte T_DOOR
        .endrepeat
        .byte T_EXIT, T_WALL0, T_WALL1, T_WALL2
.ifdef ART
kpal:   .repeat NDOORS
        .byte 3 * $11
        .endrepeat
        .byte 0, 0, 0, 1 * $11, 1 * $11, 2 * $11, 2 * $11
.else
kpal:   .repeat NDOORS          ; attribute bits for a 2-column pair
        .byte KPAL_DOOR * $11
        .endrepeat
        .byte KPAL_EXIT * $11, KPAL_W0 * $11, KPAL_W1 * $11
        .byte KPAL_W2 * $11
.endif
capb:   .byte T_CAPB, T_FLOOR   ; [half-tile caps, none]
sprtiles:
        .byte S_EN0, S_EN1, S_EN2, S_EN3, S_EN4, S_EN5
        .byte S_FLASH0, S_FLASH1, S_GUN0, S_GUN1, S_GUN2, S_GUN3
hudtmpl:
        .byte T_H, T_P, T_BLANK, $80|hp, T_BLANK, T_BLANK
        .byte T_A, T_M, T_BLANK, $80|ammo, T_BLANK
HUDLEN = * - hudtmpl
qsin:   QSIN_BYTES
; Palette, written backwards to $3F00-$3F1F. The status words sit in the
; unused sprite palettes 1-3 ($3F14-$3F1F; their $3F14/18/1C slots mirror
; the unused $3F04/08/0C). capt's second byte is msg's first ($24).
capt:   .byte T_CAPT            ; [half-tile cap, none = T_CEIL = T_BLANK]

.ifndef ART
palette:                        ; palette+31 -> $3F00 ... palette+0 -> $3F1F
msg:    .byte T_BLANK, T_BLANK, T_BLANK, T_BLANK
        .byte T_D, T_E, T_A, T_D
        .byte T_W, T_I, T_N, T_BLANK
        .byte PAL_SPR3, PAL_SPR2, PAL_SPR1, PAL_BG0     ; $3F13..$3F10
.else
msg:    .byte T_BLANK, T_BLANK, T_BLANK, T_BLANK
        .byte T_D, T_E, T_A, T_D
        .byte T_W, T_I, T_N, T_BLANK
palette:
        SPRITE_PALETTES
.endif
.ifdef ART
        BACKGROUND_PALETTES
.else
        .byte PAL_P3C3, PAL_P3C2, PAL_P3C1, PAL_BG0     ; $3F0F..$3F0C
        .byte PAL_P2C3, PAL_P2C2, PAL_P2C1, PAL_BG0
        .byte PAL_P1C3, PAL_P1C2, PAL_P1C1, PAL_BG0
        .byte PAL_P0C3, PAL_P0C2, PAL_P0C1, PAL_BG0     ; $3F03..$3F00
.endif

.ifdef ART
; Firing animation: weapon.png frame and how many frames to show it.
wseq:   .byte 0, 1, 2, 3, 4, 3, 0
wticks: .byte 0, 3, 3, 4, 7, 3, 0       ; step 0 = idle, final 0 = end
bobx:   .byte 0, 1, 2, 1, 0, <-1, <-2, <-1
boby:   .byte 0, <-1, <-2, <-1, 0, <-1, <-2, <-1
calctab:                        ; calch by table: 26 - min(24, 224 / t)
        .byte 2
        .repeat 255, I
        .if 224 / (I + 1) > 24
        .byte 2
        .else
        .byte 26 - 224 / (I + 1)
        .endif
        .endrepeat
        WEAPON_DATA
        WALL_TABLES
ppal:   .repeat NDOORS          ; palette * 16 by kind
        .byte 3 * 16
        .endrepeat
        .byte 0, 0, 0, 1 * 16, 1 * 16, 2 * 16, 2 * 16
; Wall tile by palette * 16 + kind. Two columns share a palette, so a column
; may have to show its shade with its neighbour's colours.
.macro BODIES s0, s1, s2, s3, s4, s5
        .repeat NDOORS
        .byte B_DOOR
        .endrepeat
        .byte B_EXIT, s0, s1, s2, s3, s4, s5
        .res 16 - NDOORS - 7, B_FLAT
.endmacro
ltile:  BODIES B_FLAT, B_DITH, B_DARK, B_DARK, B_DARK, B_DARK
        BODIES B_FLAT, B_FLAT, B_FLAT, B_DITH, B_DARK, B_DARK
        BODIES B_FLAT, B_FLAT, B_FLAT, B_FLAT, B_FLAT, B_DITH
        BODIES B_DARK, B_DARK, B_DARK, B_DARK, B_DARK, B_DARK
.endif
