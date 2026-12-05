# VideoPlayer (GWHB homebrew for Game & Watch / Retro-Go SD)

视频播放器，参考 MusicPlayer 的界面体系（双皮肤、中英双语、时钟与电池、GAME 菜单），
可以播放 320×240 的 `.gvm` 视频（MJPEG 视频 + 单声道 PCM 音频）。

## 为什么不是直接放 mp4

Game & Watch 用的是 STM32H7B0，芯片里只有**硬件 JPEG 解码器**，没有 H.264 解码器。
所以 mp4/mkv 这些常见文件必须先转码：视频压成 320×240 的 MJPEG，音频压成 44.1 kHz
单声道 PCM，再打成一个小的自定义容器 `.gvm`。转换脚本会把这一步全部做完。

## 编译

```powershell
$env:Path = "C:\Users\Administrator\AppData\Roaming\xPacks\@xpack-dev-tools\arm-none-eabi-gcc\13.3.1-1.1.1\.content\bin;C:\devkitPro\msys2\usr\bin;$env:Path"
cd C:\gnw_build\proj_video      # 指向本项目目录的 junction，避免中文路径报错
make PROJECT_KIND=homebrew PYTHON=python
```

产物：`VideoPlayer.bin`，放到 SD 卡的 `/roms/homebrew/` 下，封面 `cover.jpg` 会打进 bin。

## 转码

本机已装好 ffmpeg 9.1（`tools/ffmpeg/ffmpeg-9.1-essentials_build/bin/ffmpeg.exe`），
脚本会自动找到它；换机器时缺 ffmpeg 会提示下载（约 110 MB）。

```powershell
# 转一个视频
python tools\convert_video.py 输入.mp4 -o 输出.gvm

# 更省空间的参数：20fps + 更低的 MJPEG 质量
python tools\convert_video.py 输入.mp4 --fps 20 --quality 6

# 画面填充（默认是上下/左右加黑边，--fit crop 表示裁切填满）
python tools\convert_video.py 输入.mp4 --fit crop
```

把生成的 `.gvm` 放进 SD 卡的 **`/video/`** 目录（不是 `/music/`）。

用来验证解码链路的样例：`tools/sample-testsrc.gvm`（6 s，320×240，20 fps，
测试图案 + **440 Hz 正弦音**，所以听起来就是一声"嘟"，这是故意放的，不是故障），
直接拷到 SD 的 `/video/` 就能上机试。

## 在电脑上检查一个 .gvm

`.gvm` 在电脑上放不了，用这个脚本拆开看：

```powershell
python tools\inspect_gvm.py 输出.gvm --out dump
# dump\audio.wav     44.1k 单声道，随便播放器都能开
# dump\frame_*.png   前 12 帧
# dump\contact.png   4x3 拼图，一眼看画面对不对
```

参数建议：

| 项目 | 推荐值 | 说明 |
| --- | --- | --- |
| 分辨率 | 320×240 固定 | 硬件 JPEG 输出行宽固定 320，宽度不是 320 会错位 |
| 帧率 | 20 fps | 25fps 以上容易掉帧，音频时钟会自动丢帧追 |
| MJPEG 质量 | `-q:v 6` | 2 最好最大，10 最省空间 |
| 音频 | 44.1 kHz 单声道 | 固件环形缓冲区是单声道 |

## 键位

列表页：

- 上/下：选视频，一按一行；长按 0.4 秒后每 60 ms 一行快速滚动
- 左/右：翻页，一次一屏（7 行），到头自动停
- `A`：弹出操作框（上下选，`A` 确定，`B` 返回）
  - `播放` / `继续播放`：有存档进度时显示"继续播放"，行内右侧显示 `上次播放到 12:34`，进入后从该位置接着放
  - `从头播放`：只有这条视频存在进度时才出现，先清掉它的存档再从头播放
  - `置顶` / `取消置顶`
  - `删除视频`：再确认一次（`A: 删除  B: 取消`）后从 SD 卡删掉文件
- `GAME`：打开设置菜单（列表页和播放中都能开）
- `B`：退出 App

列表行显示：标题（隐去 `.gvm` 后缀，宽度上限为屏幕 4/5，超出以 `...` 截断）+ 右侧**视频时长**（`12:34`，读容器头里的 duration，无需打开视频）。
选中那一行的**文件大小**（`12.3M` / `1.4G`）显示在底部 `A: 播放  B: 退出` 同一行的最右侧。
上/下短按移动一行，长按 0.4 秒后每 60 ms 一行快速滚动。
置顶的视频排在列表最上面，按置顶时间倒序（最后置顶的在最前），标题前有一个五角星。
视频多到一屏放不下时，最右侧出现滚动条：滑块长度表示可见比例，位置表示当前滚动位置。
置顶信息存在 `/video/.pins`，续播进度存在 `/video/.resume`，都是每个文件一行。

播放页：

- `A`：播放 / 暂停；播完显示 END OF VIDEO，按 `A` 重播
- `LEFT` / `RIGHT`：短按 -10s / +10s；**长按 0.55s 后每 0.4s 连续快退/快进**
- `UP` / `DOWN`：音量（长按连发，带提示条）
- `SELECT`：常显 / 隐藏 OSD
- `GAME`：打开设置菜单（列表页与播放中都可打开；播放时自动暂停，关闭后恢复原状态）
- `B`：弹出确认框（`A: 是  B: 否`），确认后回到列表并记住进度；取消则按原来的播放/暂停状态继续
- `PAUSE/SET`：固件自带的菜单（Retro-Go 系统层）

设置菜单：`Language: English/中文`、`SKIN: GREEN/LIGHT RED`、`Close`；
选择即写入并存盘（`odroid_settings_app_int32_set`），下次启动自动沿用。
底部显示 `作者:达达gm  版本:1.0.2` / `by dadagm  v1.0.2`。

## 待机

按电源键进入待机时记录当前帧与暂停状态；唤醒后重新挂载 SD、重开容器，
从记录的帧继续（音频缓冲会重新预填）。

## 代码结构

- `src/main.c` — 全部逻辑：GVM 解析、JPEG 解码出帧、PCM 环形缓冲推流、
  音频时钟 A/V 同步、OSD、列表页、菜单、待机唤醒
- `src/font_zh.h`、`src/font8x8_basic.h` — 中文点阵与 8×8 英文字库
- `src/assets/cover.jpg` — 启动器封面（176×96，4:2:0，≤10 KiB）
- `tools/convert_video.py` — mp4 → gvm 转换
- `tools/gen_cover.py` — 封面生成（两维必须是 16 的倍数，否则解码器会补出马赛克行）
- `sdk/` — 固件 ABI 与桥接层，`host/` 是 PC 上的模拟构建

## GVM1 格式

```
 0  'G','V','M','1'
 4  u16 width(320)   6  u16 height(240)   8  u16 fps
12  u16 channels(1) 16  u32 sample_rate  20  u32 frame_count
24  u32 duration_ms 28  u32 video_off    32  u32 audio_off
36  u32 audio_bytes 40  u32 jpeg_quality
64  帧表，每帧 8 字节：u32 jpeg_size, u32 audio_bytes
video_off  连续的 baseline JPEG 帧
audio_off  s16le 单声道 PCM
```

音视频分开存放，播放器用两个文件指针分别读，避免预读音频时打乱视频读位置。
