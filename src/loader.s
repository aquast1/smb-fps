; loader.s - tiny NROM (mapper 0) test cartridge for the RAM payload.
; Disables NMI/IRQs, waits for the PPU to warm up, copies doom_ram.bin to
; $0300 and jumps there. After the jump nothing in PRG-ROM is used again.

.segment "HEADER"
        .byte "NES", $1A
        .byte 1                 ; 1 x 16 KB PRG
        .byte 1                 ; 1 x 8 KB CHR
        .byte $00               ; mapper 0, horizontal mirroring
        .byte $00
        .byte 0, 0, 0, 0, 0, 0, 0, 0

.segment "CODE"
reset:  sei
        cld
        ldx #$40
        stx $4017
        ldx #$FF
        txs
        inx
        stx $2000               ; NMI off
        stx $2001               ; rendering off
        stx $4010
        bit $2002
@v1:    bit $2002
        bpl @v1
@v2:    bit $2002
        bpl @v2
@copy:  lda payload,x           ; copy 5 pages: $0300-$07FF
        sta $0300,x
        lda payload+$100,x
        sta $0400,x
        lda payload+$200,x
        sta $0500,x
        lda payload+$300,x
        sta $0600,x
        lda payload+$400,x
        sta $0700,x
        inx
        bne @copy
        jmp $0300
irq:    rti

payload:
        .incbin "doom_ram.bin"
        .res $500 - (* - payload), $00  ; pad so the copy reads defined bytes

.segment "VECTORS"
        .word irq, reset, irq

.segment "CHARS"
        .incbin "chr.bin"
