; art_render.s - wall renderer of the art edition (included by doom_ram.s).
;
; Same rays and rules as the RAM edition, but with room to do more per column:
; - the wall distance is refined to 1/128 cell and heights are in pixels
; - wall edges use sloped tiles that follow the wall's perspective
; - panel joints sit at fixed places on the wall (every half cell)
; - columns are composed in RAM, so every tile can differ, then copied to
;   VRAM by unrolled code

buf     := $0300                 ; 4 columns x 28 rows
colw    := $0370                 ; plane a column's wall lies in: $10 = y-facing
colu    := $0390                 ; position along the wall, 1/256 cells
colj    := $03B0                 ; joint in this column: 0 none, 1-4 = x 0,2,4,6
KSHADE  = NDOORS + 1            ; first wall kind (brightest shade)

.macro CELL                     ; A = cell id of the probe (see rcid)
        lda rxh
        lsr
        lsr
        lsr
        lsr
        eor ryh
        and #$0F
        eor ryh
.endmacro
.macro ADD16 dst, src
        clc
        lda dst
        adc src
        sta dst
        lda dst+1
        adc src+1
        sta dst+1
.endmacro
.macro SUB16 dst, src
        sec
        lda dst
        sbc src
        sta dst
        lda dst+1
        sbc src+1
        sta dst+1
.endmacro
.macro HALF v                   ; signed 16-bit / 2
        lda v+1
        cmp #$80
        ror v+1
        ror v
.endmacro
.macro SIXTEENTH dst, src       ; signed 16-bit / 16
        lda src
        sta dst
        lda src+1
        .repeat 4
        cmp #$80
        ror
        ror dst
        .endrepeat
        sta dst+1
.endmacro

; cast4: cast the next 4 columns and compose them in buf. Slopes and joints
; need the right-hand neighbour, so rays run one column ahead.
cast4:  lda col
        sta cbase
        clc
        adc #4
        sta col
@c:     lda ccol
        cmp #32
        bcs @b
        cmp col
        bcc @do
        bne @b
@do:    jsr cast
        jmp @c
@b:     jmp build

; cast: one ray for column ccol
cast:   .repeat 4, I
        lda pxl+I
        sta rxl+I
        .endrepeat
        SIXTEENTH rdxl, raxl
        SIXTEENTH rdyl, rayl
        ADD16 raxl, vxl
        ADD16 rayl, vyl
        lda #0
        sta t
        sta seen
        sta tent
        sta lastc               ; (cell 0 is a border wall)
@st:    inc t
        ADD16 rxl, rdxl
        ADD16 ryl, rdyl
        CELL
        cmp lastc
        beq @st                 ; still in the same cell
        ldx lastc
        stx prevc
        sta lastc
        jsr rcell
        bcc :+
        jmp @hit
:       lda prevc               ; moved diagonally? The ray may have cut
        beq @enemy              ; through the corner of a solid cell: bisect
        eor lastc               ; this step as well (0 = first step)
        sta tmp
        and #$0F
        beq @enemy
        lda tmp
        and #$F0
        beq @enemy
        .repeat 4, I
        lda rxl+I
        sta save+I
        lda rdxl+I
        sta save+4+I
        .endrepeat
        lda lastc
        sta tent
        jmp @bisect
@resume:                        ; no corner: carry on from where we were
        sta lastc
        .repeat 4, I
        lda save+I
        sta rxl+I
        lda save+4+I
        sta rdxl+I
        .endrepeat
        lda #0
        sta tent
@enemy: lda seen                ; open cell: is a live enemy standing here?
        bne @stj
        lda lastc
        ldx #NENEMY-1
@el:    cmp epos,x
        bne @en
        ldy ehp,x
        beq @en
        inc seen
        lda ccol
        sta emax,x
        cmp #16
        bne :+
        stx target
:       ldy emin,x
        iny
        bne @stj
        sta emin,x
        lda t
        sta edist,x
@stj:   jmp @st
@en:    dex
        bpl @el
        bmi @stj

@hit:   bpl :+                  ; door / exit: kind = Y
        ldy #$FF
:       sty hkind
@bisect:
        lda #16                 ; bisect the last step: 1/16, 4 rounds
        sta fine
        lda #8
        sta fstep
@back:  HALF rdxl               ; probe is inside the wall: back up
        HALF rdyl
        SUB16 rxl, rdxl
        SUB16 ryl, rdyl
        sec
        lda fine
        sbc fstep
        sta fine
@chk:   CELL
        cmp lastc
        bne @out
@in:    lsr fstep
        beq @done
        jmp @back
@out:   cmp prevc
        beq @fwd
        sta cand                ; a cell the coarse step jumped over:
        jsr rcell
        bcc @open
        bpl :+
        ldy #$FF
:       sty hkind
        lda cand
        sta lastc               ; solid, so this is the wall really hit
        lda #0
        sta tent
        jmp @in
@open:  lda cand
        sta prevc               ; open: it is the cell in front of the wall
@fwd:   lsr fstep
        beq @done
        HALF rdxl               ; probe is in front of it: go on
        HALF rdyl
        ADD16 rxl, rdxl
        ADD16 ryl, rdyl
        clc
        lda fine
        adc fstep
        sta fine
        jmp @chk

@done:  lda tent
        beq :+
        jmp @resume
:
        ldy t                   ; distance d = 16 * (t - 1) + fine
        dey
        tya
        lsr
        lsr
        lsr
        lsr
        sta tmp3
        tya
        asl
        asl
        asl
        asl
        ora fine
        ldx #0                  ; normalise to 128-255
        ldy tmp3
        beq @nd
@n:     inx
        lsr tmp3
        ror
        ldy tmp3
        bne @n
@nd:    tay
        bmi :+
        lda #112                ; closer than one cell: fills the view
        bne @h
:       lda htab-128,y          ; half-height = 14400 / d pixels
@s:     lsr
        dex
        bpl @s
        adc #0
        cmp #113
        bcc @h
        lda #112
@h:     ldx ccol
        sta colh,x

        lda prevc               ; which side was hit?
        eor lastc
        and #$F0
        beq @xs
        lda rxl                 ; y-facing: position along x
        sta tmp
        lda rxh
        ldy lastc
        jsr @along
        tya
        lsr
        lsr
        lsr
        lsr
        ora #$10
        bne @w
@xs:    lda ryl                 ; x-facing: position along y
        sta tmp
        lda ryh
        jsr @along
        lda lastc
        and #$0F
@w:     sta colw,x
        ldy hkind
        bpl @k
        cmp #$10                ; shade by distance, y-facing one darker
        ldy t
        lda shtab,y
        adc #0
        cmp #6
        bcc :+
        lda #5
:       adc #KSHADE             ; (C = 0, or 1 to make up for 6 -> 5)
        cmp #KSHADE + 6
        bcc :+
        lda #KSHADE + 5
:       tay
@k:     sty colt,x

        lda #0                  ; panel joint between this column and the last?
        sta colj,x
        inc ccol
        txa
        beq @r
        lda colw,x
        cmp colw-1,x
        bne @r                  ; different walls
        lda colu,x
        sec
        sbc colu-1,x
        beq @r
        bmi @neg
        sta tmp
        lda colu-1,x            ; distance to the next multiple of 128
        eor #$7F
        jmp @j
@neg:   eor #$FF
        adc #1                  ; (C = 0 or 1: 1/256 cell either way)
        sta tmp
        lda colu-1,x
@j:     and #$7F
        ldy tmp
        cpy #64
        bcs @r                  ; too far away to draw joints
        cmp tmp
        bcs @r                  ; no joint crossed
        asl                     ; which quarter of the way was it?
        cmp tmp
        bcs @right
        asl
        cmp tmp
        lda #3                  ; right half of the previous column
        adc #0
        sta colj-1,x
@r:     rts
@right: sbc tmp
        asl
        cmp tmp
        lda #1                  ; left half of this one
        adc #0
        sta colj,x
        rts

@along: .repeat 4               ; low 12 bits of A:tmp -> colu, 1/256 cells
        asl tmp
        rol
        .endrepeat
        sta colu,x
        rts

; build: compose columns cbase..cbase+3 in buf
build:  ldx cbase
        ldy colt,x
        lda ppal,y              ; both column pairs have their own palette
        sta pal16
        lda #0
        sta ofs
@col:   lda #0                  ; slope: mean height change to the neighbours
        sta tmp                 ; that belong to the same wall
        sta tmp3
        cpx #31
        beq @l
        lda colw,x
        cmp colw+1,x
        bne @l
        lda colh+1,x
        sec
        sbc colh,x
        sta tmp
        inc tmp3
@l:     cpx #0
        beq @d
        lda colw,x
        cmp colw-1,x
        bne @d
        lda colh,x
        sec
        sbc colh-1,x
        clc
        adc tmp
        sta tmp
        lda tmp3
        beq @d
        lda tmp
        cmp #$80
        ror tmp
@d:     ldy tmp
        lda slope,y
        sta tmp
        lda #112                ; top edge: row and pixel within the row
        sec
        sbc colh,x
        tay
        and #7
        ora tmp
        sta capi
        tya
        lsr
        lsr
        lsr
        sta crow
        lda colt,x
        ora pal16
        tay
        lda ltile,y
        cmp #B_DARK
        bcs :+                  ; (these have no joint versions)
        adc colj,x
:       sta btile
        stx xsav

        lda ofs                 ; fill both halves from the outside in
        tax
        clc
        adc #27
        tay
        lda crow
        beq @wall
        sta ccnt
        lda #B_CEIL
@c:     sta buf,x               ; ceiling row n, floor row 27 - n
        clc
        adc #14
        sta buf,y
        sec
        sbc #13
        inx
        dey
        dec ccnt
        bne @c
@wall:  stx top
        sty bot
        lda #14
        sec
        sbc crow
        sta ccnt
        lda btile
@w:     sta buf,x
        sta buf,y
        inx
        dey
        dec ccnt
        bne @w

        ldy capi                ; then the wall's edges on top
        lda capm,y
        beq @1
        ldx top
        sta buf,x
        ldx bot
        clc
        adc #NCAPS
        sta buf,x
@1:     lda capa,y
        beq @2
        ldx crow
        beq @2
        ldx top
        sta buf-1,x
        ldx bot
        clc
        adc #NCAPS
        sta buf+1,x
@2:     lda capz,y
        beq @3
        ldx crow
        cpx #13
        beq @3
        ldx top
        sta buf+1,x
        ldx bot
        clc
        adc #NCAPS
        sta buf-1,x
@3:     ldx xsav
        inx
        cpx col
        beq @r
        lda ofs
        clc
        adc #28
        sta ofs
        cmp #56                 ; third column: second pair
        bne @next
        ldy colt,x
        lda ppal,y
        sta pal16
@next:  jmp @col
@r:     rts
