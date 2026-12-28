# Video standard

`make video` renders `build/<date>_smb-edition_<commit>.mp4` from the current game.

| | |
|---|---|
| Format | 1080x1080 (1:1, for X), 60 fps, H.264 + AAC, MP4 |
| Picture | real emulator output at exactly 4x, no smoothing |
| Overlay | only two small live controllers, bottom left: player 1, player 2 |
| Fast forward | double arrow with 8X or 4X on the picture while sped up, nothing at 1x |
| Text | none; credits go in the post |
| Start | SMB title screen from power-on, held for 1.2 s |
| 8x | World 1-1 and most of 1-2 |
| 4x | ACE part: the glitch in 1-2, typing the loader, loading the FPS |
| 1x | from the FPS's first frame, 20-35 s showing its features |
| Speed-ups | made in the video, never in the emulator |
| Sound | the emulator's own, sped up with the picture; no added music |

`make video-p2` renders `build/<date>_smb-edition-p2_<commit>.mp4` in the same
format, with `p2_stream.bin` as the game and the pictures streamed over controller
port 2. The P2 controller stays mostly dark during play: it shows the last byte
of each frame, not the whole stream.

## How the run works

1. **Exploit, 3,450 frames.** Mikola Lysenko's World 1-2 run
   (<https://github.com/mikolalysenko/ratnes>, MIT), unchanged. It starts from
   power-on with an unmodified cartridge and leaves SMB running the two controller
   bytes as an instruction, once per frame.
2. **Typing the loader, about 450 frames.** Those instructions write `loader.s` to
   zero page. Method and loader design: <https://github.com/paapa-kusi/smb-ace-ff3>
   (MIT).
3. **Loading, 640 frames.** The loader reads one byte per frame from each controller
   and fills `$0300-$07FF` with `build/doom_ram.bin`, then jumps to it.
4. **The game.** A scripted player finishes the level on controller 1.

It needs one input per controller per frame, so `build/tas/hangar-breach.fm2` is an
ordinary FCEUX movie of the whole thing.

`run.py` stops if the game in RAM is not the built one, if the saved movie does not
replay, or if the player does not reach the exit. After changing the level or the
rules, check its route (`WP`).

Needs `gcc`, your own SMB ROM (`SMB_ROM=...`) and `ffmpeg` (`FFMPEG=...`).
