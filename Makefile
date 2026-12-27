# Hangar Breach (smb-doom) - RAM-resident 6502 raycaster + NROM test cartridge
export PATH := /home/linuxbrew/.linuxbrew/bin:$(PATH)

CA65 ?= ca65
LD65 ?= ld65
PY   ?= python3
B    := build
MAXRAM := 1280
# Your own Super Mario Bros. (World, NROM) ROM, used read-only by `make preview`
SMB_ROM ?= $(HOME)/.local/share/smb-doom/smb.nes

all: $(B)/smb-doom.nes

$(B)/map.inc: src/hangar.map tools/gen_map.py
	@mkdir -p $(B)
	$(PY) tools/gen_map.py src/hangar.map $@

$(B)/doom_ram.o: src/doom_ram.s src/tiles.inc $(B)/map.inc
	$(CA65) -g -I src -I $(B) -l $(B)/doom_ram.lst -o $@ src/doom_ram.s

# ld65 already fails if the RAM area overflows; the size check below makes
# the 1,280-byte budget explicit and deletes an oversized binary.
$(B)/doom_ram.bin: $(B)/doom_ram.o ld/doom_ram.cfg
	$(LD65) -C ld/doom_ram.cfg -m $(B)/doom_ram.map -Ln $(B)/doom_ram.lbl -o $@ $<
	@size=$$(stat -c %s $@); \
	if [ $$size -gt $(MAXRAM) ]; then echo "ERROR: $@ is $$size bytes (> $(MAXRAM))"; rm -f $@; exit 1; fi; \
	echo "doom_ram.bin: $$size / $(MAXRAM) bytes ($$(( $(MAXRAM) - $$size )) free)"

$(B)/chr.bin: tools/gen_chr.py src/tiles.inc
	@mkdir -p $(B)
	$(PY) tools/gen_chr.py src/tiles.inc $@

$(B)/loader.o: src/loader.s $(B)/doom_ram.bin $(B)/chr.bin
	$(CA65) --bin-include-dir $(B) -o $@ src/loader.s

$(B)/smb-doom.nes: $(B)/loader.o ld/nes_test.cfg
	$(LD65) -C ld/nes_test.cfg -o $@ $<

test: all
	$(PY) tools/verify.py

# Render the payload with SMB's real CHR-ROM: build/smb_shot_*.png and
# build/smb_preview.mp4 (nothing from the ROM is written outside build/)
preview: all
	$(PY) tools/preview_smb.py --rom "$(SMB_ROM)"

run: all
	flatpak run ca._0ldsk00l.Nestopia $(B)/smb-doom.nes

clean:
	rm -rf $(B)

.PHONY: all test preview run clean
