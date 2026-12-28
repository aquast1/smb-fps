# Hangar Breach (smb-doom) - RAM-resident 6502 raycaster + NROM test cartridge
export PATH := /home/linuxbrew/.linuxbrew/bin:$(PATH)

CA65 ?= ca65
LD65 ?= ld65
PY   ?= python3
B    := build
MAXRAM := 1280
# Your own Super Mario Bros. (World, NROM) ROM, used read-only by `make preview`
SMB_ROM ?= $(HOME)/.local/share/smb-doom/smb.nes

all: $(B)/smb-doom.nes $(B)/hangar-breach.nes $(B)/p2_stream.bin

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

# Art edition: same source, runs from PRG-ROM with the PNG art in art/
$(B)/walls.chr: tools/gen_walls.py $(B)/chr.bin
	$(PY) tools/gen_walls.py $(B)/chr.bin $@ $(B)/walls.inc

$(B)/art.chr: tools/png2chr.py tools/verify.py art/art.json $(wildcard art/*.png) $(B)/walls.chr
	$(PY) tools/png2chr.py art/art.json $(B)/walls.chr $@ $(B)/art.inc

$(B)/art_game.o: src/doom_ram.s src/art_render.s src/tiles.inc $(B)/map.inc $(B)/art.chr
	$(CA65) -g -D ART=1 -I src -I $(B) -l $(B)/art_game.lst -o $@ src/doom_ram.s

$(B)/art_cart.o: src/art_cart.s $(B)/art.chr
	$(CA65) --bin-include-dir $(B) -o $@ src/art_cart.s

$(B)/hangar-breach.nes: $(B)/art_game.o $(B)/art_cart.o ld/art.cfg
	$(LD65) -C ld/art.cfg -m $(B)/art.map -Ln $(B)/art.lbl -o $@ $(B)/art_game.o $(B)/art_cart.o

# Optional P2 streaming graphics-upgrade kernel (<= 1,280 bytes, same ACE boot)
$(B)/p2_stream.o: src/p2_stream.s src/tiles.inc
	@mkdir -p $(B)
	$(CA65) -g -I src -I $(B) -l $(B)/p2_stream.lst -o $@ src/p2_stream.s

$(B)/p2_stream.bin: $(B)/p2_stream.o ld/p2_stream.cfg
	$(LD65) -C ld/p2_stream.cfg -m $(B)/p2_stream.map -Ln $(B)/p2_stream.lbl -o $@ $<
	@size=$$(stat -c %s $@); \
	if [ $$size -gt $(MAXRAM) ]; then echo "ERROR: $@ is $$size bytes (> $(MAXRAM))"; rm -f $@; exit 1; fi; \
	echo "p2_stream.bin: $$size / $(MAXRAM) bytes ($$(( $(MAXRAM) - $$size )) free)"

test: all
	$(PY) tools/verify.py
	$(PY) tools/verify_art.py
	$(PY) tools/verify_p2.py

# Render the payload with SMB's real CHR-ROM: build/smb_shot_*.png and
# build/smb_preview.mp4 (nothing from the ROM is written outside build/)
preview: all
	$(PY) tools/preview_smb.py --rom "$(SMB_ROM)"

run: all
	flatpak run ca._0ldsk00l.Nestopia $(B)/smb-doom.nes

run-art: all
	flatpak run ca._0ldsk00l.Nestopia $(B)/hangar-breach.nes

# The X video and playable ACE launcher: SMB, the exploit, then the RAM edition. See tas/VIDEO.md
FFMPEG ?= ffmpeg
VIDEO ?= $(B)/$(shell date +%F)_smb-edition_$(shell git rev-parse --short HEAD).mp4

$(B)/tas/mario-3416.fm2: tas/setup.py tools/gen_chr.py
	$(PY) tas/setup.py

$(B)/tas/libnes.so: tas/nes.c $(B)/tas/mario-3416.fm2
	$(CC) -O2 -shared -fPIC -o $@ tas/nes.c -lm

$(B)/tas/loader.bin: tas/loader.s ld/loader.cfg $(B)/tas/mario-3416.fm2
	$(CA65) -o $(B)/tas/loader.o tas/loader.s
	$(LD65) -C ld/loader.cfg -o $@ $(B)/tas/loader.o

$(B)/tas/ace.bin: $(B)/doom_ram.bin $(B)/tas/loader.bin $(B)/tas/libnes.so $(B)/tas/mario-3416.fm2 tas/run.py
	$(PY) tas/run.py --ace

play: $(B)/tas/ace.bin $(B)/p2_stream.bin
	$(PY) tas/play.py "$(SMB_ROM)"

play-p2: $(B)/tas/ace.bin $(B)/p2_stream.bin
	$(PY) tas/play.py --p2 "$(SMB_ROM)"

video: export SMB_ROM := $(SMB_ROM)
video: all $(B)/tas/libnes.so $(B)/tas/loader.bin $(B)/tas/mario-3416.fm2
	$(PY) tas/setup.py
	$(CC) -O2 -shared -fPIC -I $(B)/tas -o $(B)/tas/liboverlay.so tas/overlay.c
	$(PY) tas/run.py
	$(PY) tas/video.py $(FFMPEG) $(VIDEO)

# Same video, with the P2 Graphics Upgrade as the game
VIDEO_P2 ?= $(B)/$(shell date +%F)_smb-edition-p2_$(shell git rev-parse --short HEAD).mp4

video-p2: export SMB_ROM := $(SMB_ROM)
video-p2: all $(B)/tas/libnes.so $(B)/tas/loader.bin $(B)/tas/mario-3416.fm2
	$(PY) tas/setup.py
	$(CC) -O2 -shared -fPIC -I $(B)/tas -o $(B)/tas/liboverlay.so tas/overlay.c
	$(PY) tas/video.py --p2 $(FFMPEG) $(VIDEO_P2)

clean:
	rm -rf $(B)

.PHONY: all test preview play play-p2 video video-p2 run run-art clean
