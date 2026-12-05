#!/usr/bin/env python3
"""Convert a normal video (mp4/mkv/avi/...) into a .gvm file that
VideoPlayer can play on the Game & Watch.

Why a custom container instead of plain AVI
-------------------------------------------
The STM32H7B0 in the Game & Watch has a hardware JPEG decoder but no H.264
decoder, so the frame stream has to be baseline JPEG. It also plays exactly
one PCM stream out of a ring buffer. A tiny purpose-built container is easier
to seek and to keep A/V in sync than AVI, so we use GVM1.

GVM1 layout
-----------
  0  'G','V','M','1'
  4  u16 width          (must be 320 - the decoder writes rows of 320 px)
  6  u16 height         (must be 240)
  8  u16 fps
 10  u16 reserved
 12  u16 channels       (1 - firmware ring buffer is mono)
 14  u16 reserved
 16  u32 sample_rate
 20  u32 frame_count
 24  u32 duration_ms
 28  u32 video_off      (byte offset of the first JPEG frame)
 32  u32 audio_off      (byte offset of the PCM block)
 36  u32 audio_bytes
 40  u32 jpeg_quality
 44..64 reserved

  64: frame table, 8 bytes per frame
      u32 jpeg_size, u32 audio_bytes (PCM belonging to this frame)

  video_off: concatenated JPEG frames
  audio_off: s16le mono PCM

Usage
-----
  python tools/convert_video.py input.mp4
  python tools/convert_video.py input.mp4 -o /video/clip.gvm
  python tools/convert_video.py *.mp4 --fps 20 --quality 6 --crf 23

ffmpeg is required. The script looks for it on PATH, in tools/ffmpeg/ and in
the usual install folders; --get-ffmpeg downloads a static build.
"""

import argparse
import glob
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

GVM_MAGIC = b"GVM1"
HEADER_SIZE = 64
FRAME_ENTRY_SIZE = 8
WIDTH = 320
HEIGHT = 240
CHANNELS = 1
SAMPLE_RATE = 44100

HERE = os.path.dirname(os.path.abspath(__file__))
FFMPEG_DIR = os.path.join(HERE, "ffmpeg")
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"


def log(msg):
    print(msg, flush=True)


def find_ffmpeg():
    """Return a path to ffmpeg(.exe) or None."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    local = os.path.join(FFMPEG_DIR, name)
    if os.path.isfile(local):
        return local
    # unpacked builds sit one directory deeper
    for root, _dirs, files in os.walk(FFMPEG_DIR):
        if name in files:
            return os.path.join(root, name)
    found = shutil.which("ffmpeg")
    if found:
        return found
    for cand in (
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"D:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        "/usr/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ):
        if os.path.isfile(cand):
            return cand
    return None


def fetch_ffmpeg():
    os.makedirs(FFMPEG_DIR, exist_ok=True)
    zip_path = os.path.join(FFMPEG_DIR, "ffmpeg.zip")
    log("downloading ffmpeg ~90 MB ...")
    with urllib.request.urlopen(FFMPEG_URL) as r, open(zip_path, "wb") as f:
        shutil.copyfileobj(r, f)
    log("extracting ...")
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(FFMPEG_DIR)
    os.remove(zip_path)
    ff = find_ffmpeg()
    if not ff:
        raise SystemExit("ffmpeg download finished but no ffmpeg binary was found")
    return ff


def run(ffmpeg, args):
    proc = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error"] + args,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed:\n" + proc.stderr.decode("utf-8", "replace"))


def probe_duration(ffmpeg, src):
    out = subprocess.run([ffmpeg, "-hide_banner", "-i", src],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE
                         ).stderr.decode("utf-8", "replace")
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            hh, mm, ss = line.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(hh) * 3600 + int(mm) * 60 + float(ss)
    return 0.0


def extract_audio(ffmpeg, src, wav_path):
    """Mono 44.1k s16le. If the source has no audio, write an empty wav."""
    run(ffmpeg, ["-y", "-i", src, "-vn",
                 "-ac", str(CHANNELS), "-ar", str(SAMPLE_RATE),
                 "-acodec", "pcm_s16le", wav_path])
    if not os.path.isfile(wav_path):
        with open(wav_path, "wb"):
            pass


def read_wav_pcm(path):
    """Return (pcm_bytes, sample_count) from a canonical wav file."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return b"", 0
    pos = 12
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"data":
            return body, len(body) // 2
        pos += 8 + size + (size & 1)
    return b"", 0


def build(src, dst, ffmpeg, fps, quality, crf, scale_filter, keep_wav_dir=None):
    log("source : %s" % src)
    duration = probe_duration(ffmpeg, src)

    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "audio.wav")
        extract_audio(ffmpeg, src, wav)
        pcm, samples = read_wav_pcm(wav)
        log("audio  : %d samples = %.2f s" % (samples, samples / float(SAMPLE_RATE)))

        frame_dir = os.path.join(tmp, "f")
        os.makedirs(frame_dir)
        pattern = os.path.join(frame_dir, "%06d.jpg")
        run(ffmpeg, ["-y", "-i", src, "-an",
                     "-vf", "%s,fps=%d" % (scale_filter, fps),
                     "-q:v", str(quality),
                     "-pix_fmt", "yuvj420p",
                     "-flags", "+bitexact",
                     pattern])
        frames = sorted(glob.glob(os.path.join(frame_dir, "*.jpg")))
        if not frames:
            raise SystemExit("no frames were decoded - is the file a video?")
        log("frames : %d @ %d fps" % (len(frames), fps))

        sizes = [os.path.getsize(p) for p in frames]
        total_pcm = len(pcm)
        pcm_per_frame = [0] * len(frames)
        if total_pcm:
            step = total_pcm / float(len(frames))
            bounds = [int(round(i * step)) // 2 * 2 for i in range(len(frames) + 1)]
            for i in range(len(frames)):
                pcm_per_frame[i] = bounds[i + 1] - bounds[i]

        video_off = HEADER_SIZE + FRAME_ENTRY_SIZE * len(frames)
        audio_off = video_off + sum(sizes)

        with open(dst, "wb") as out:
            hdr = bytearray(HEADER_SIZE)
            hdr[0:4] = GVM_MAGIC
            struct.pack_into("<HHHHHHIIIIII", hdr, 4,
                             WIDTH, HEIGHT, fps, 0, CHANNELS, 0,
                             SAMPLE_RATE, len(frames),
                             int(duration * 1000) or int(len(frames) * 1000 / fps),
                             video_off, audio_off, total_pcm)
            struct.pack_into("<I", hdr, 40, quality)
            out.write(hdr)

            for i, p in enumerate(frames):
                out.write(struct.pack("<II", sizes[i], pcm_per_frame[i]))

            for p in frames:
                with open(p, "rb") as f:
                    out.write(f.read())

            out.write(pcm)

    log("wrote  : %s (%.1f MB)" % (dst, os.path.getsize(dst) / 1048576.0))


def main():
    ap = argparse.ArgumentParser(description="mp4 -> .gvm for Game & Watch VideoPlayer")
    ap.add_argument("inputs", nargs="*", help="input video file(s)")
    ap.add_argument("-o", "--out", help="output file or directory")
    ap.add_argument("--fps", type=int, default=20, help="frame rate, default 20")
    ap.add_argument("--quality", type=int, default=6,
                    help="ffmpeg -q:v for MJPEG, 2 best .. 10 smallest (default 6)")
    ap.add_argument("--crf", type=int, default=23, help="unused, kept for symmetry")
    ap.add_argument("--fit", choices=["pad", "crop"], default="pad",
                    help="pad = letterbox with black bars (default), crop = fill and cut")
    ap.add_argument("--get-ffmpeg", action="store_true", help="download a static ffmpeg")
    args = ap.parse_args()

    ffmpeg = find_ffmpeg()
    if args.get_ffmpeg or not ffmpeg:
        if not args.get_ffmpeg:
            log("ffmpeg not found, trying to download it (use --get-ffmpeg to force)")
        ffmpeg = fetch_ffmpeg()
    log("ffmpeg : %s" % ffmpeg)

    if not args.inputs:
        ap.print_help()
        return 1

    if args.fit == "pad":
        vf = ("scale=%d:%d:force_original_aspect_ratio=decrease:flags=lanczos,"
              "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (WIDTH, HEIGHT, WIDTH, HEIGHT))
    else:
        vf = ("scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,"
              "crop=%d:%d" % (WIDTH, HEIGHT, WIDTH, HEIGHT))

    for src in args.inputs:
        if not os.path.isfile(src):
            log("skip   : %s (missing)" % src)
            continue
        if args.out and len(args.inputs) == 1 and not os.path.isdir(args.out):
            dst = args.out
        else:
            base = os.path.splitext(os.path.basename(src))[0] + ".gvm"
            dst = os.path.join(args.out, base) if args.out else \
                os.path.join(os.path.dirname(os.path.abspath(src)), base)
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        build(src, dst, ffmpeg, args.fps, args.quality, args.crf, vf)
    return 0


if __name__ == "__main__":
    sys.exit(main())