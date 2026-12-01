#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIPDD 模型网关客户端 (aipdd_client.py)
======================================
剪映自动化 AI 助手 (AIworkin) 的基础模型供给层。
零外部依赖（仅标准库），为剪辑工作流提供：
  - 文本生成 / 脚本策划  (/v1/chat/completions)
  - 图片生成 / 图生图     (/v1/images/generations, /v1/images/edits)
  - 视频生成（异步任务）  (/v1/videos)
  - AI 配音 TTS           (/v1/audio/speech)
  - 语音识别 / 字幕转写   (/v1/audio/transcriptions)
  - 向量嵌入（语义找素材）(/v1/embeddings)
  - 决策模型              (/v1/systemone)

配置读取优先级：
  1. 环境变量 AIPDD_API_KEY / AIPDD_BASE_URL
  2. Skill 根目录 config.json -> {"aipdd": {"baseUrl", "apiKey"}}

用法示例：
  python aipdd_client.py check                          # 连通性自检
  python aipdd_client.py chat -p "写一段60秒影视解说开场白"
  python aipdd_client.py tts -t "大家好，欢迎来到我的频道" -o voiceover.mp3
  python aipdd_client.py asr -f narration.mp3
  python aipdd_client.py image -p "赛博朋克城市夜景海报" -o cover.png
  python aipdd_client.py image-edit -f input.png -p "把背景换成雪山" -o out.png
  python aipdd_client.py video -p "镜头缓慢推进的森林晨雾" -o intro.mp4 --timeout 900
  python aipdd_client.py embed -t "复古打字机"
  python aipdd_client.py models                         # 拉取可用模型列表
"""
import os
import sys
import json
import time
import base64
import argparse
import mimetypes
import urllib.request
import urllib.error
import urllib.parse

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

DEFAULT_BASE_URL = "https://api.aipdd.work"


def load_config():
    """读取 API Key 与 BaseURL（环境变量优先，其次 config.json）"""
    api_key = os.environ.get("AIPDD_API_KEY")
    base_url = os.environ.get("AIPDD_BASE_URL", DEFAULT_BASE_URL)
    defaults = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f).get("aipdd", {})
            api_key = api_key or cfg.get("apiKey")
            base_url = cfg.get("baseUrl", base_url)
            defaults = cfg.get("defaults", {})
        except (json.JSONDecodeError, OSError) as e:
            print(f"⚠️  解析 config.json 失败: {e}", file=sys.stderr)
    return base_url.rstrip("/"), api_key, defaults


def require_key():
    base_url, api_key, defaults = load_config()
    if not api_key:
        print("❌ 未找到 AIPDD API Key。")
        print("   请先在 app.aipdd.work 注册，进入「全局设置 → API Key 管理」生成 Key，")
        print(f"   然后将其写入 {CONFIG_PATH}：")
        print('   {"aipdd": {"baseUrl": "https://api.aipdd.work", "apiKey": "sk-xxx"}}')
        sys.exit(1)
    return base_url, api_key, defaults


def _request(url, api_key, data=None, headers=None, method=None, timeout=120, raw=False):
    """统一 HTTP 层：raw=True 时返回 (bytes, content_type)，否则返回解析后的 JSON"""
    req_headers = {"Authorization": f"Bearer {api_key}"}
    if headers:
        req_headers.update(headers)
    body = data if isinstance(data, bytes) else (
        json.dumps(data).encode("utf-8") if data is not None else None
    )
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
            if raw:
                return payload, resp.headers.get("Content-Type", "")
            return json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        try:
            err = json.loads(err_body)
            msg = err.get("error", {}).get("message") or err.get("message") or err_body
        except json.JSONDecodeError:
            msg = err_body
        print(f"❌ HTTP {e.code} [{url}]\n   {msg}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"❌ 网络错误 [{url}]: {e.reason}", file=sys.stderr)
        sys.exit(1)


def _multipart(fields, files):
    """构造 multipart/form-data（用于 ASR 上传与图生图）"""
    boundary = "----AIPDDBoundary" + str(int(time.time() * 1000))
    lines = []
    for name, value in fields.items():
        lines.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    for name, path in files.items():
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        fname = os.path.basename(path)
        header = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
                  f"filename=\"{fname}\"\r\nContent-Type: {ctype}\r\n\r\n").encode("utf-8")
        with open(path, "rb") as f:
            lines.append(header + f.read() + b"\r\n")
    lines.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(lines), f"multipart/form-data; boundary={boundary}"


def _save_binary(payload, content_type, out_path):
    """TTS/图片/视频响应兼容：二进制流直接落盘；JSON 则解析 b64_json 或 url"""
    if "json" in (content_type or ""):
        data = json.loads(payload.decode("utf-8"))
        items = data.get("data") or []
        if items:
            item = items[0] if isinstance(items, list) else items
            if item.get("b64_json"):
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(item["b64_json"]))
                return out_path
            if item.get("url"):
                _download(item["url"], out_path)
                return out_path
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return out_path
    with open(out_path, "wb") as f:
        f.write(payload)
    return out_path


def _download(url, out_path, timeout=600):
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(out_path, "wb") as f:
        f.write(resp.read())


# ---------------- 能力封装 ----------------

def chat(prompt, model=None, system=None, temperature=0.7):
    base_url, api_key, defaults = require_key()
    messages = ([{"role": "system", "content": system}] if system else []) + \
               [{"role": "user", "content": prompt}]
    data = _request(f"{base_url}/v1/chat/completions", api_key, {
        "model": model or defaults.get("llm", "ap-deepseek-v4-flash"),
        "messages": messages,
        "temperature": temperature,
    })
    return data["choices"][0]["message"]["content"]


def tts(text, out_path, model=None, voice=None, timeout=600):
    """TTS：兼容同步(直接返回音频流/b64)与异步(返回 task_id，轮询 /v1/audio/speech/{task_id})"""
    base_url, api_key, defaults = require_key()
    body = {"model": model or defaults.get("tts", "ap-indextts-2"), "input": text}
    if voice:
        body["voice"] = voice
    payload, ctype = _request(f"{base_url}/v1/audio/speech", api_key, body,
                              headers={"Content-Type": "application/json"},
                              timeout=300, raw=True)
    if "json" in (ctype or ""):
        data = json.loads(payload.decode("utf-8"))
        task_id = data.get("task_id") or data.get("id")
        # 异步任务：轮询直到完成后下载
        if task_id and not data.get("data"):
            print(f"🔊 TTS 任务已创建: {task_id}")
            start = time.time()
            while time.time() - start < timeout:
                st = _request(f"{base_url}/v1/audio/speech/{task_id}", api_key, method="GET", timeout=60)
                state = (st.get("status") or "").lower()
                print(f"   ... {state} ({int(time.time()-start)}s)", end="\r", flush=True)
                if state in ("succeeded", "completed", "success"):
                    print()
                    audio = st.get("data") or st
                    item = (audio.get("data") or [audio])[0] if isinstance(audio.get("data"), list) else audio
                    if item.get("url"):
                        _download(item["url"], out_path)
                    elif item.get("b64_json"):
                        with open(out_path, "wb") as f:
                            f.write(base64.b64decode(item["b64_json"]))
                    else:
                        with open(out_path, "w", encoding="utf-8") as f:
                            json.dump(st, f, ensure_ascii=False, indent=2)
                    print(f"✅ 已保存: {out_path}")
                    return out_path
                if state in ("failed", "error"):
                    print(f"\n❌ TTS 合成失败: {json.dumps(st, ensure_ascii=False)}")
                    sys.exit(1)
                time.sleep(5)
            print(f"\n⏱️ TTS 超时未完成，任务: {task_id}")
            return {"task_id": task_id, "timeout": True}
    return _save_binary(payload, ctype, out_path)


def asr(file_path, model=None, language=None):
    base_url, api_key, defaults = require_key()
    fields = {"model": model or defaults.get("asr", "ap-funasr")}
    if language:
        fields["language"] = language
    body, ctype = _multipart(fields, {"file": file_path})
    data = _request(f"{base_url}/v1/audio/transcriptions", api_key, body,
                    headers={"Content-Type": ctype}, timeout=600)
    return data


def image(prompt, out_path, model=None, size="1024x1024"):
    base_url, api_key, defaults = require_key()
    payload, ctype = _request(f"{base_url}/v1/images/generations", api_key, {
        "model": model or defaults.get("image", "ap-qwen-image-2.1"),
        "prompt": prompt,
        "size": size,
        "n": 1,
    }, headers={"Content-Type": "application/json"}, timeout=600, raw=True)
    return _save_binary(payload, ctype, out_path)


def image_edit(image_path, prompt, out_path, model=None):
    base_url, api_key, defaults = require_key()
    fields = {"model": model or defaults.get("imageEdit", "ap-image-2.0"), "prompt": prompt}
    body, ctype = _multipart(fields, {"image": image_path})
    payload, resp_ctype = _request(f"{base_url}/v1/images/edits", api_key, body,
                                   headers={"Content-Type": ctype}, timeout=600, raw=True)
    return _save_binary(payload, resp_ctype, out_path)


def video(prompt, out_path, model=None, timeout=1800, wait=True):
    """视频生成为异步任务：POST /v1/videos 创建 → GET /v1/videos/{id} 轮询 → 下载 content"""
    base_url, api_key, defaults = require_key()
    data = _request(f"{base_url}/v1/videos", api_key, {
        "model": model or defaults.get("video", "ap-minimax-h3"),
        "prompt": prompt,
    }, timeout=120)
    task_id = data.get("id") or data.get("task_id") or data.get("data", {}).get("id")
    if not task_id:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return data
    print(f"🎬 视频任务已创建: {task_id}")
    if not wait:
        return {"task_id": task_id}
    start = time.time()
    while time.time() - start < timeout:
        status = _request(f"{base_url}/v1/videos/{task_id}", api_key, method="GET", timeout=60)
        state = (status.get("status") or status.get("data", {}).get("status") or "").lower()
        print(f"   ... {state} ({int(time.time()-start)}s)", end="\r", flush=True)
        if state in ("succeeded", "completed", "success"):
            print()
            content_url = (status.get("data", {}).get("video_url") or status.get("video_url")
                           or f"{base_url}/v1/videos/{task_id}/content")
            _download(content_url, out_path)
            print(f"✅ 已保存: {out_path}")
            return out_path
        if state in ("failed", "error"):
            print(f"\n❌ 视频生成失败: {json.dumps(status, ensure_ascii=False)}")
            sys.exit(1)
        time.sleep(10)
    print(f"\n⏱️ 超时未完成，可稍后查询任务: {task_id}")
    return {"task_id": task_id, "timeout": True}


def embed(text, model=None):
    base_url, api_key, defaults = require_key()
    data = _request(f"{base_url}/v1/embeddings", api_key, {
        "model": model or defaults.get("embedding", "ap-qwen3-embedding:0.6b"),
        "input": text,
    })
    return data["data"][0]["embedding"]


def systemone(prompt, model=None):
    base_url, api_key, _ = require_key()
    body = {"prompt": prompt}
    if model:
        body["model"] = model
    return _request(f"{base_url}/v1/systemone", api_key, body, timeout=120)


def models(kind=None):
    base_url, api_key, _ = require_key()
    data = _request(f"{base_url}/v1/models", api_key)
    result = []
    for m in data.get("data", []):
        a = m.get("aipdd", {})
        if kind and a.get("kind") != kind:
            continue
        result.append({
            "id": m["id"],
            "kind": a.get("kind"),
            "display_name": a.get("display_name") or m["id"],
            "endpoint": a.get("endpoint"),
            "available": a.get("available", True),
        })
    return result


def check():
    """连通性自检：仅拉取模型列表，不产生任何生成消费"""
    base_url, api_key, _ = require_key()
    data = _request(f"{base_url}/v1/models", api_key, timeout=30)
    ms = data.get("data", [])
    print(f"✅ AIPDD 网关连通 ({base_url})，共 {len(ms)} 个模型")
    for m in ms:
        a = m.get("aipdd", {})
        flag = "✅" if a.get("available", True) else "⛔"
        print(f"  {flag} [{a.get('kind','?'):<9}] {m['id']}  {a.get('display_name') or ''}")
    return True


# ---------------- CLI ----------------

def main():
    parser = argparse.ArgumentParser(description="AIPDD 模型网关客户端（剪映 AI 助手基础模型层）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="连通性自检（不消耗生成额度）")
    p_models = sub.add_parser("models", help="拉取可用模型列表")
    p_models.add_argument("--kind", help="按类型过滤: llm/image/video/audio/embedding")

    p_chat = sub.add_parser("chat", help="文本生成（脚本/文案/策划）")
    p_chat.add_argument("-p", "--prompt", required=True)
    p_chat.add_argument("--model")
    p_chat.add_argument("--system", help="系统提示词")
    p_chat.set_defaults(func=lambda a: print(chat(a.prompt, a.model, a.system)))

    p_tts = sub.add_parser("tts", help="AI 配音（IndexTTS2）")
    p_tts.add_argument("-t", "--text", required=True)
    p_tts.add_argument("-o", "--output", required=True, help="输出音频路径 .mp3/.wav")
    p_tts.add_argument("--model")
    p_tts.add_argument("--voice")
    p_tts.add_argument("--timeout", type=int, default=600)
    p_tts.set_defaults(func=lambda a: tts(a.text, a.output, a.model, a.voice, a.timeout))

    p_asr = sub.add_parser("asr", help="语音识别/字幕转写（FunASR）")
    p_asr.add_argument("-f", "--file", required=True)
    p_asr.add_argument("--model")
    p_asr.add_argument("--language")
    p_asr.set_defaults(func=lambda a: print(json.dumps(asr(a.file, a.model, a.language), ensure_ascii=False, indent=2)))

    p_img = sub.add_parser("image", help="图片生成（封面/贴纸/分镜）")
    p_img.add_argument("-p", "--prompt", required=True)
    p_img.add_argument("-o", "--output", required=True)
    p_img.add_argument("--model")
    p_img.add_argument("--size", default="1024x1024")
    p_img.set_defaults(func=lambda a: print(f"✅ 已保存: {image(a.prompt, a.output, a.model, a.size)}"))

    p_edit = sub.add_parser("image-edit", help="图生图/图片编辑")
    p_edit.add_argument("-f", "--image", required=True, help="参考图路径")
    p_edit.add_argument("-p", "--prompt", required=True)
    p_edit.add_argument("-o", "--output", required=True)
    p_edit.add_argument("--model")
    p_edit.set_defaults(func=lambda a: print(f"✅ 已保存: {image_edit(a.image, a.prompt, a.output, a.model)}"))

    p_vid = sub.add_parser("video", help="视频生成（异步任务）")
    p_vid.add_argument("-p", "--prompt", required=True)
    p_vid.add_argument("-o", "--output", required=True)
    p_vid.add_argument("--model")
    p_vid.add_argument("--timeout", type=int, default=1800)
    p_vid.add_argument("--no-wait", action="store_true", help="仅创建任务不等待")
    p_vid.set_defaults(func=lambda a: video(a.prompt, a.output, a.model, a.timeout, not a.no_wait))

    p_emb = sub.add_parser("embed", help="向量嵌入（语义素材检索）")
    p_emb.add_argument("-t", "--text", required=True)
    p_emb.add_argument("--model")
    p_emb.set_defaults(func=lambda a: print(json.dumps({"dim": len(embed(a.text, a.model))})))

    p_so = sub.add_parser("systemone", help="决策模型（快决策）")
    p_so.add_argument("-p", "--prompt", required=True)
    p_so.add_argument("--model")
    p_so.set_defaults(func=lambda a: print(json.dumps(systemone(a.prompt, a.model), ensure_ascii=False, indent=2)))

    args = parser.parse_args()
    if args.cmd == "check":
        check()
    elif args.cmd == "models":
        print(json.dumps(models(args.kind), ensure_ascii=False, indent=2))
    else:
        args.func(args)


if __name__ == "__main__":
    main()
