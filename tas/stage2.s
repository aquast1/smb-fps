; Second-stage loader, written to $0200 by the first one. Once per frame it
; reads controllers 1 and 2 together: two bytes of the game per frame.
.org $0200
        lda #0
        sta $4015               ; silence the music
        tay
        sta $C2
        lda #$03
        sta $C3
        ldx #5                  ; 5 pages: $0300-$07FF
@l:     bit $2002
        bpl @l
        lda #1
        sta $4016
        sta $C0
        lsr
        sta $4016
@b:     lda $4016
        lsr
        rol $C1
        lda $4017
        lsr
        rol $C0
        bcc @b
        lda $C1
        sta ($C2),y
        iny
        lda $C0
        sta ($C2),y
        iny
        bne @l
        inc $C3
        dex
        bne @l
        jmp $0300
