; Loader, typed into zero page at $80 one instruction per frame (see run.py). It
; runs inside SMB's NMI handler, so NMI is off and stays off. Once per frame, timed
; by sprite 0, it stores controller 1's byte and then controller 2's, from $0300 up
; to $07FF, and then starts the game.
;
; Based on stage1_loader.asm from github.com/paapa-kusi/smb-ace-ff3,
; Copyright (c) 2026 paapa-kusi, MIT License.
.org $80
bits = $C9
ptr  = $CA
        ldy #0
        sty ptr
        lda #$03
        sta ptr+1
        sty $4015               ; silence the music
        sty $2005               ; show the status bar, so sprite 0 keeps hitting
        lda #$10
        sta $2000
pair:   bit $2002               ; wait for the sprite-0 flag to clear and set
        bvs pair
@hit:   bit $2002
        bvc @hit
        ldx #1
        stx $4016
        dex
        stx $4016
pad:    lda #1
        sta bits
@bit:   lda $4016,x
        lsr
        rol bits
        bcc @bit
        lda bits
        sta (ptr),y
        iny
        bne @next
        inc ptr+1
@next:  inx
        cpx #2
        bcc pad
        lda ptr+1
        cmp #$08
        bne pair
        jmp $0300
