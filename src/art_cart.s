; art_cart.s - NROM-128 cartridge for the art edition. The game is the same
; doom_ram.s, assembled with -D ART=1 and run straight from PRG-ROM.

.import start

.segment "HEADER"
        .byte "NES", $1A
        .byte 1, 1              ; 16 KB PRG, 8 KB CHR
        .byte 0, 0              ; mapper 0, horizontal mirroring
        .byte 0, 0, 0, 0, 0, 0, 0, 0

.segment "BOOT"
reset:  sei
        cld
        ldx #$40
        stx $4017
        ldx #0
        stx $2000               ; NMI off
        stx $2001               ; rendering off
        stx $4010
        bit $2002               ; let the PPU warm up
@v1:    bit $2002
        bpl @v1
@v2:    bit $2002
        bpl @v2
        jmp start
irq:    rti

.segment "VECTORS"
        .word irq, reset, irq

.segment "CHARS"
        .incbin "art.chr"
