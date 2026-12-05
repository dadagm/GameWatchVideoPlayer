# G&W Video Player — v1.0.1

Standalone Retro-Go SD homebrew video player for the Game & Watch.
Author: **dadagm**

![screenshot](./cover-preview.png)


- Version: `v1.0.1` (single source of truth: `CORE_VERSION` in the Makefile)
- 320×240 playback, light-green and light-red skins, EN / 简体中文 UI
- Plays `.gvm` files: hardware-decoded MJPEG video + mono PCM audio
- `/video` folder on the SD card
- every video remembers its own playback position in `/video/.resume`
- position saved every 10 s, on pause, on B (back to list) and on standby
- an empty `/video` shows a "no video found" modal; B returns to the launcher
- Left / Right tap = seek ∓10 s, hold = continuous seek
- A = play / pause, GAME = menu, SELECT = pin OSD, B = back to list, PAUSE/SET = Retro-Go menu
- top and bottom bars auto-hide 1.5 s after the last key press
- progress bar with elapsed / remaining time, battery gauge and wall clock in the header
- the settings menu switches language and skin; both are stored in app settings

## Why not just put an MP4 on the card

The Game & Watch runs an **STM32H7B0**. That chip has a **hardware JPEG decoder** and
no H.264/H.265 decoder at all. There is no software H.264 path either: a 320×240
software decode cannot keep up with real-time playback while audio is streaming.

So the video has to be re-encoded into something the hardware can actually decode:

| What an MP4 gives you | What the player needs |
| --- | --- |
| H.264 / HEVC, inter-frame, needs a real codec | **MJPEG**, every frame a standalone baseline JPEG |
| AAC / MP3 audio | **44.1 kHz mono s16le PCM** |
| MP4 boxes, moov atom, variable frame timing | a flat **`.gvm`** container with a frame table |

`tools/convert_video.py` does all of that in one step, so you never touch ffmpeg flags
by hand. Re-encoding is not a workaround for a missing feature — it is the only format
this hardware can play, and MJPEG is the only codec the silicon decodes.

## Recommendations for transcoding

Get the source as close to the target as possible; the player does no scaling.

| Setting | Recommended | Notes |
| --- | --- | --- |
| Resolution | **320×240 fixed** | the HW decoder always outputs 320 px rows; any other width skews the picture |
| Frame rate | **20 fps** | 25 fps and up starts dropping frames; the audio clock drops frames to catch up |
| MJPEG quality | **`-q:v 6`** | 2 = best/largest, 10 = smallest; 5–7 is the sweet spot at this size |
| Audio | **44.1 kHz mono** | the firmware ring buffer is mono; stereo is downmixed anyway |
| Aspect | letterbox (default) or `--fit crop` | letterbox keeps the whole frame, crop fills the screen |
| Length | up to ~14 h per file | the frame table is indexed in memory; 1,048,576 frames at 20 fps |

Rule of thumb: one minute of 20 fps / q6 video is roughly 9–12 MB. A slow card shows up
as stutter during playback, not as an error message.

## SD layout

```
SD:/video/movie.gvm
SD:/video/movie2.gvm
SD:/video/.resume (written automatically)
SD:/roms/homebrew/VideoPlayer.bin
```

The packed `.bin` already contains the cover; the external `.img` is only needed if you
want to replace it.

## Controls

Library list:

| Button | Action |
| --- | --- |
| Up / Down (or Left / Right) | Move the selection one row |
| A | Play the selected video, resuming from its saved position |
| GAME | Open/close the settings menu |
| B | Confirm exit (`A: yes  B: no`), then back to the launcher |

Playback:

| Button | Action |
| --- | --- |
| A | Play / pause (a PAUSED badge is drawn over the picture) |
| Left / Right | Tap: seek ∓10 s; hold 550 ms: repeat every 400 ms |
| Up / Down | Volume + / −, with an on-screen level |
| SELECT | Pin the OSD bars on screen (otherwise they hide after 1.5 s) |
| GAME | Open/close the settings menu — it does **not** pause playback |
| B | Back to the list; the position is saved first |
| PAUSE/SET | Retro-Go system menu (firmware level) |

Settings menu: `Language: English/中文`, `SKIN: GREEN / LIGHT RED`, `Close`.
Picking a value writes it to app settings and applies immediately.
Footer: `by dadagm  v1.0.1` / `作者:达达gm  版本:1.0.1`.

## Standby

The power key puts the device into standby; the current frame and the pause state are
remembered. On wake the SD card is remounted, the container is reopened and playback
continues from the recorded frame (the audio ring buffer is refilled first).


## Transcoding

An ffmpeg build is expected under `tools/ffmpeg/…/bin/ffmpeg.exe`; the script finds it
automatically and offers to download one (~110 MB) if it is missing.

```
python tools/convert_video.py input.mp4 -o output.gvm

# smaller files: 20 fps and a lower MJPEG quality
python tools/convert_video.py input.mp4 --fps 20 --quality 6

# fill the screen instead of letterboxing
python tools/convert_video.py input.mp4 --fit crop
```

Put the resulting `.gvm` into **`/video/`**.

A sample is included for checking the decode chain: `tools/sample-testsrc.gvm`
(6 s, 320×240, 20 fps, test pattern + a **440 Hz sine**, which is why it beeps —
that is intentional, not a fault).
