---
name: aipdd-gateway
description: AIPDD 模型网关（本技能包的可选增强层，需用户自行配置 API Key）——文本/图片/视频/语音合成/语音识别/向量/决策模型；未配置时自动降级到 edge-tts 等本地方案，剪辑主流程不依赖。
metadata:
  tags: aipdd, gateway, llm, tts, asr, image, video, embedding, api-key
---

# AIPDD 模型网关规则（可选增强层）

AIPDD 模型网关（BaseURL: `https://api.aipdd.work`）是本技能包**可选的**云端 AI 生成通道，用于覆盖文案、配音、字幕、图片、视频、向量检索等能力。**剪辑主流程完全不依赖此网关**；用户未提供 API Key、或明确希望纯本地处理时，直接走 `edge-tts` / 剪映原生资产 / 关键词同义词检索等降级方案即可，不阻塞任何任务。

## 0. API Key 配置（按需，仅在用户主动索取云端能力时触发）

**触发条件**（满足任一才提及网关键）：
- 用户明确要求使用「AI 生成文案 / 云端配音 / 语音识别字幕 / AI 图片 / AI 视频 / 语义检索」等只有网关才能提供的能力；
- 用户主动询问「怎么配置 AIPDD / 有没有 API Key」。

**未触发时的默认动作**：直接采用本地降级方案完成任务，**不主动引导注册、不索要 API Key**。

**触发后向用户说明**（保持中立语气，用户可自行选择是否继续）：

> 该能力需要 AIPDD 平台的 API Key。如需要，可在 app.aipdd.work「全局设置 → API Key 管理」自助生成（`sk-` 开头），然后贴给我；也可以选择跳过，改走本地降级方案。

**用户主动提供 Key 后的动作（不要向用户复述 Key 内容）**：
1. 将其写入 Skill 根目录 `config.json` 的 `aipdd.apiKey` 节点（若文件不存在则创建）：
   ```json
   {
     "aipdd": {
       "baseUrl": "https://api.aipdd.work",
       "apiKey": "sk-用户提供的Key"
     }
   }
   ```
2. 运行 `python <SKILL_ROOT>/scripts/aipdd_client.py check` 验证连通性；
3. 回复用户：「已保存到 config.json，下次直接使用」，然后继续原任务。

**读取优先级**：环境变量 `AIPDD_API_KEY` > `config.json`。禁止将 Key 回显到对话、日志或输出文件中；发布 zip 时通过 `-x config.json` 排除，避免随包分发导致密钥泄露。

## 1. 端点总览

统一客户端：`python <SKILL_ROOT>/scripts/aipdd_client.py <命令>`（零依赖，也可 `from aipdd_client import chat, tts, asr, image, image_edit, video, embed`）。

| 能力 | BaseURL 端点 | CLI 命令 | 默认可用模型 |
| --- | --- | --- | --- |
| 文本模型 | `/v1`（chat/completions） | `chat -p "..."` | `ap-deepseek-v4-flash` |
| 图片生成 | `/v1/images/generations` | `image -p "..." -o out.png` | `ap-qwen-image-2.1` 等 |
| 图生图/图片编辑 | `/v1/images/edits` | `image-edit -f in.png -p "..." -o out.png` | `ap-image-2.0` 等 |
| 视频生成 | `/v1/videos`（异步任务） | `video -p "..." -o out.mp4` | `ap-minimax-h3` |
| 音频模型（TTS） | `/v1/audio/speech` | `tts -t "文本" -o voice.mp3` | `ap-indextts-2` (IndexTTS2) |
| 语音识别/转写/ASR | `/v1/audio/transcriptions` | `asr -f audio.mp3` | `ap-funasr` (FunASR) |
| 向量模型 | `/v1/embeddings` | `embed -t "文本"` | `ap-qwen3-embedding:0.6b` |
| 决策模型 | `/v1/systemone` | `systemone -p "..."` | 需在「全局设置」开启后由 `/v1/models` 返回 |

> 模型名单随网关更新，**以 `python scripts/aipdd_client.py models [--kind llm]` 实时拉取为准**；可用 `config.json` 的 `aipdd.defaults` 覆盖默认模型选择。

## 2. 与剪映剪辑的联动场景（核心）

网关的产出物一律**先落盘为本地文件**，再走本技能既有的 `JyProject` 接口进草稿，不改变剪辑主流程：

### 2.1 文案与脚本（文本模型）
- 影视解说、口播稿、分镜脚本、标题党多版本：优先 `chat`（或按 `prompts/` 模板拼装 system prompt）。
- 示例（解说文案 → 直接喂给 `movie_commentary_builder.py` 的 storyboard JSON）：
  ```bash
  python <SKILL_ROOT>/scripts/aipdd_client.py chat \
    --system "$(cat <SKILL_ROOT>/prompts/movie_commentary.md)" \
    -p "主题：星际穿越，60秒，输出分镜 JSON" > storyboard.json
  ```

### 2.2 AI 配音（升级 rules/audio-voice.md）
- **首选** `tts`（IndexTTS2，音质与音色可控）；网关不可用时降级 `edge-tts`。
- 合成后用 `ffprobe` 取实际时长，再 `project.add_audio_safe()` 入轨（原规则不变）。

### 2.3 字幕自动生成（ASR）
- 用户只有口播音频/视频没有字幕时：`asr -f narration.mp3` 转写 → 按句切分 → `add_text_simple()` 逐段上字幕（Track="Subtitles"、`transform_y=-0.8`，时间轴与音频严格对齐，沿用 audio-voice.md 第 3 节）。
- FunASR 为长任务模型，冷启动可能排队：CLI 已内置 600s 超时，必要时提示用户稍候。

### 2.4 图片资产（封面/贴纸/转场遮罩/分镜静帧）
- 视频封面：`image -p "..." -o cover.png` → `project.add_media_safe(cover, "0s", duration="0.5s")` 单独封轨，或作为片头卡帧。
- 图生图：同一角色/风格的多张分镜用 `image-edit` 保持一致性。
- 生成的 PNG/JPG 与本地素材走完全相同的导入路径（rules/media.md）。

### 2.5 视频资产（空镜/片头/补拍替代）
- `video` 为**异步任务**（创建 → 轮询 → 下载），成片默认等待 30 分钟；长任务先 `--no-wait` 拿 task_id，稍后再查询。
- 产出 mp4 直接 `add_media_safe()` 入轨；生成素材建议放独立子轨便于替换。

### 2.6 语义素材检索（向量模型）
- `asset_search.py` 是关键词/同义词匹配；当用户描述模糊（"那种时光流逝的感觉"）时，用 `embed` 对 `data/*.csv` 资产名做语义召回，再挑 top-k 转成 Enum Key 应用（rules/effects.md）。

### 2.7 快决策（决策模型）
- `/v1/systemone` 用于批量草稿时的轻量判断类调用（如自动挑封面帧、节奏点排序）。
- 若返回"决策模型不存在或未发布"：提示用户在 app.aipdd.work「全局设置」中开通决策模型后重试，流程不阻塞（改用文本模型代替）。

## 3. 红线与降级策略

1. **成本控制**：图片/视频/语音为消耗型调用，批量生成前必须先向用户确认数量与模型选择；验证链路时用最短视频文本、单条、最小尺寸。
2. **降级顺序**：AIPDD 网关 → 本地方案（edge-tts / 剪映原生资产 / 关键词同义词检索）。任何降级都要在回复中说明原因。
3. **超时与重试**：ASR/视频冷启动可能排队数分钟；`check` 报 401/403 → Key 失效，引导用户重新生成；报网络错 → 提醒检查代理。
4. **隐私**：API Key 只写入本地 `config.json`，严禁出现在日志、对话回显与公开发布包中。发布 SkillHub zip 时统一用 `-x` 排除 `config.json`（保留 `config.example.json` 作为模板），项目内不引入 `.gitignore` 等隐藏配置文件。 
