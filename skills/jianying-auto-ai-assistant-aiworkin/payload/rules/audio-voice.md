---
name: audio-voice-generative
description: Rules for generating TTS voiceover, ASR subtitle transcription, and sourcing background music.
metadata:
  tags: tts, voiceover, bgm, audio, download, edge-tts, aipdd, indextts, funasr, asr
---

# Audio & Voice Generative Rules

Use these rules to provide a rich auditory experience, including AI narration and appropriate background music.

## 1. Text-to-Speech (TTS)
**优先级：AIPDD 网关 IndexTTS2（首选）→ edge-tts（降级备份）。**

### 1a. AIPDD IndexTTS2（首选）
需 `config.json` 中存在 `aipdd.apiKey`（引导流程见 [rules/aipdd-gateway.md](aipdd-gateway.md)）。

```bash
python <SKILL_ROOT>/scripts/aipdd_client.py tts -t "口播文本" -o voiceover.mp3
```
- 产出 `.mp3` 后同样走 `project.add_audio_safe()` 入轨，用 `ffprobe` 校准时长。
- 网关不可用/无 Key 时，降级到下方 edge-tts 方案，并在回复中说明原因。

### 1b. edge-tts（降级）
1.  **Generate Audio**: Create a temporary Python script or use the `edge-tts` CLI.
    *   Synthesizer: `edge-tts`
    *   Voice: `zh-CN-XiaoxiaoNeural` (standard) or `zh-CN-YunxiNeural` (energetic).
2.  **Import to Project**: Use `project.add_audio_safe()`.
3.  **Syncing**: Use `ffprobe` to get the exact duration of the generated `.mp3` to ensure perfect timing with visual clips.

```python
# Implementation Example
import asyncio
import edge_tts
async def generate_voice(text, output_path):
    communicate = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural")
    await communicate.save(output_path)
```

## 2. JianYing Internal BGM (Native Integration)
This is the **preferred** way to use BGM.
- **Workflow**: 
    1. AI tells User: "Please search and play [Music Name] in JianYing once."
    2. AI/User runs: `python scripts/sync_jy_assets.py` to index the cache.
    3. AI uses `asset_search.py` (checks `jy_cached_audio.csv`) to get local path.

## 3. Web Sourcing (Fallback)
If native assets are missing after sync, source royalty-free music from the web.

### Sourcing Strategy:
1.  **Search**: Use `search_web` to find direct MP3 links from royalty-free sites.
2.  **Download**: Use `curl.exe -L -o bgm.mp3 "{URL}"`.
3.  **Looping**: Specified in `add_audio_safe(duration=...)`.

## 3. Subtitle Syncing (TTS to Text)
When adding TTS, you MUST add corresponding subtitles.
- **Track**: Place subtitles on a track named "Subtitles".
- **Position**: Set `transform_y=-0.8`.
- **Timing**: The start time and duration of the text clip MUST match the TTS audio segment exactly.

## 4. ASR 自动字幕（语音转写，New）
当用户只有口播音频/视频、没有现成文案时，用 AIPDD FunASR 自动转写生成字幕：

```bash
python <SKILL_ROOT>/scripts/aipdd_client.py asr -f narration.mp3
```
- 将转写结果按句切分，逐段 `add_text_simple()` 上字幕，时间轴与音频严格对齐（遵循第 3 节约束）。
- FunASR 冷启动可能排队，默认 600s 超时；失败时提示用户稍后重试，或改用 edge-tts 前置文本方案。
