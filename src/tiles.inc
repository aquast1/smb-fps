; tiles.inc - every tile index, palette entry and PPUCTRL pattern-table bit
; the payload uses.
;
; The indices point at real Super Mario Bros. (NROM) CHR tiles, so the same
; payload looks right on top of SMB's CHR-ROM. The standalone test cartridge
; uses tools/gen_chr.py, which draws original placeholder art at exactly
; these indices (no Nintendo data in this repo).
;
; SMB layout: sprites in pattern table $0000, background in $1000, digits at
; $00-$09, letters A-Z at $0A-$23, blank at $24.
;
; Colour roles in every background palette: 0 = universal black, 1 = light
; highlight, 2 = wall body, 3 = black (mortar/outlines). Because colour 3 is
; black like the ceiling, SMB's half-filled tiles work as sub-tile wall caps.

; ---- PPUCTRL bits --------------------------------------------------------
BG_TABLE    = $10           ; bit4: background tiles from $1000
SPR_TABLE   = $00           ; bit3: sprite tiles from $0000
CTRL_BASE   = BG_TABLE | SPR_TABLE          ; NMI off, +1 increment
CTRL_INC32  = CTRL_BASE | $04               ; NMI off, +32 increment

; ---- Background tiles ($1000) --------------------------------------------
T_DIGIT0    = $00           ; '0'..'9' = T_DIGIT0+n
T_A         = $0A           ; 'A'..'Z' = T_A+n
T_D         = T_A + 3
T_E         = T_A + 4
T_H         = T_A + 7
T_I         = T_A + 8
T_M         = T_A + 12
T_N         = T_A + 13
T_P         = T_A + 15
T_W         = T_A + 22
T_BLANK     = $24           ; SMB blank (all colour 0)
T_CEIL      = T_BLANK       ; ceiling: black (must equal T_BLANK, see capt)
T_FLOOR     = $AF           ; floor: SMB tile with one small dot
T_WALL0     = $47           ; nearest: SMB brick
T_WALL1     = $B4           ; SMB ground block
T_WALL2     = $57           ; SMB used (riveted) block
T_WALL3     = $57           ; farthest
T_DOOR      = $68           ; SMB vertical pipe shaft
T_EXIT      = $53           ; SMB ?-block (exit switch)
T_CAPT      = $DD           ; top cap: upper half colour 3, lower half colour 2
T_CAPB      = $66           ; bottom cap: 6 rows colour 2, 2 rows colour 3

; ---- Palette per column kind (attribute value 0-3) -----------------------
KPAL_W0     = 0             ; near walls: warm brick
KPAL_W1     = 1             ; mid: earthy brown (SMB ground colours)
KPAL_W2     = 2             ; far: slate
KPAL_W3     = 2
KPAL_DOOR   = 3             ; doors: pipe green
KPAL_EXIT   = 1             ; exit ?-block: SMB's own ?-block/ground colours

; ---- Sprite tiles ($0000) ------------------------------------------------
S_EN0       = $FC           ; enemy 2x3 metasprite, row-major: SMB Koopa
S_EN1       = $A0           ; Troopa ($FC = SMB's blank sprite tile)
S_EN2       = $A1
S_EN3       = $A2
S_EN4       = $A3
S_EN5       = $A4
S_FLASH0    = $64           ; muzzle flash: two SMB fireball frames
S_FLASH1    = $65
S_GUN0      = $76           ; weapon 2x2, row-major: SMB mushroom
S_GUN1      = $77
S_GUN2      = $78
S_GUN3      = $79

; ---- Palette (NES colour indices) ----------------------------------------
; Palettes 0 and 1 must share colour 1: the HUD row's attribute is $24.
PAL_BG0     = $0F           ; universal background (black)
PAL_P0C1    = $36           ; 0: near walls (red brick) + HUD text
PAL_P0C2    = $16
PAL_P0C3    = $0F
PAL_P1C1    = PAL_P0C1      ; 1: mid walls + exit
PAL_P1C2    = $17
PAL_P1C3    = $0F
PAL_P2C1    = $10           ; 2: far walls, slate
PAL_P2C2    = $0C
PAL_P2C3    = $0F
PAL_P3C1    = $29           ; 3: doors, SMB pipe greens
PAL_P3C2    = $1A
PAL_P3C3    = $0F
PAL_SPR1    = $1A           ; sprites: SMB Koopa green / white / orange
PAL_SPR2    = $30
PAL_SPR3    = $27
