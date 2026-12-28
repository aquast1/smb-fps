# Video standard

`make video` renders `build/<date>_smb-edition_<commit>.mp4` from the current game.

| | |
|---|---|
| Format | 1920x1080 (16:9, for X), 60 fps, H.264 + AAC, MP4 |
| Picture | real emulator output at exactly 4x, no smoothing |
| Overlay | TAS style: both controllers live, speed, frame number, one caption |
| Start | SMB title screen, held for 1.2 s (the run leaves it after 3 frames) |
| 8x | title screen to the last room before Bowser |
| 4x | ACE part: Bowser, the jump to RAM, loading the FPS through both controllers |
| 1x | from the FPS's first frame, 20-35 s showing its features |
| Speed-ups | made in the video, never in the emulator |
| Sound | the emulator's own, sped up with the picture; no added music |
| On screen | tool-assisted, emulator, preset RAM, and credit for the SMB run |

## How the run works

The SMB part is OnehundredthCoin's run, <https://tasvideos.org/8991S>: world N
makes a defeated Bowser jump to uninitialised RAM. That needs RAM left by another
cartridge, so the emulator starts with it preset (`tas/lib.py`). `setup.py`
downloads the inputs; they are not in this repo.

From the jump on it is ours. The preset loader reads controller 1 and stores a
64-byte second loader (`stage2.s`) at `$0200`. That one reads both controllers
once per frame, two bytes at a time, and fills `$0300-$07FF` with
`build/doom_ram.bin` in 640 frames. Then it jumps to the game.

`run.py` stops if the game in RAM is not the built one, if a replay differs, or if
the scripted player does not reach the exit. After changing the level or the
rules, check its route (`WP`).

Needs `gcc`, your own SMB ROM (`SMB_ROM=...`) and `ffmpeg` (`FFMPEG=...`).
