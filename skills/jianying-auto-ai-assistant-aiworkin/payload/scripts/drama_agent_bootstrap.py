#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIPDD Drama Agent 下载引导与环境探测工具 (drama_agent_bootstrap.py)
===================================================================
剪映自动化 AI 助手 (AIworkin) 的「短剧工厂」联动入口。
零外部依赖（仅 Python 标准库），**只读**工具：
  - detect    : 探测当前系统 / CPU 架构（完全本地，不联网）
  - latest    : 只读 GitHub Releases API，列出最新版安装包直链（不下载任何文件）
  - guide     : detect + latest 组合，输出适配本机的下载与安装引导
  - mcp-config: 生成 WorkBuddy / Claude Code 等 MCP 客户端接入用的配置骨架
                （纯本地打印，凭证一律留空占位，绝不写入真实 Key/token）

设计红线：
  1. 本脚本绝不自动下载、绝不自动执行安装程序，只输出官方直链由用户在浏览器自行点击下载。
  2. GitHub API 调用均为只读 GET（releases 列表），不触发任何计费端点；
     模型网关/生成类测试调用在本技能包中一律禁止。
  3. mcp-config 输出的 env 里 token 字段永远留空，真实 `st-…` Key 只允许用户
     填进本机客户端配置，不得写回本技能包任何文件。

用法示例：
  python drama_agent_bootstrap.py detect
  python drama_agent_bootstrap.py latest
  python drama_agent_bootstrap.py latest --history      # 列出最近若干版本的安装包
  python drama_agent_bootstrap.py guide
  python drama_agent_bootstrap.py mcp-config --client workbuddy --mode ce-owner
  python drama_agent_bootstrap.py mcp-config --client claude --mode token --api-url http://localhost:8780
"""
import os
import sys
import json
import platform
import argparse
import subprocess
import urllib.request
import urllib.error

REPO = "liujh0729-jpg/aipdd-drama-agent"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
MCP_MODULE = "novelvideo.chat.dramaclaw_mcp"
DEFAULT_API_URL = "http://localhost:8780"

# 各安装包类型的官方提示（未签名 / 依赖等），guide 输出时随包一起展示
INSTALL_NOTES = {
    "exe": [
        "Windows 安装包未代码签名：SmartScreen 提示「未知发布者」时选择「仍要运行」。",
        "请勿「以管理员身份运行」：WSL2/Docker 按当前用户安装，提权窗口会导致安装器找不到。",
        "双击安装后按桌面快捷方式启动；主窗口地址为 http://127.0.0.1:8080 。",
    ],
    "dmg": [
        "macOS 安装包未公证：首次打开被 Gatekeeper 拦截时，右键 →「打开」，"
        "或在「系统设置 → 隐私与安全性」中点允许。",
        "桌面版为 Tauri 便携打包（内置 Python 后端 + nginx），开箱即用，无需 Docker/uv。",
        "主窗口地址为 http://127.0.0.1:8080 ；REST API 为 http://localhost:8780 。",
    ],
}


def _run_local(cmd):
    """本地只读命令执行（sysctl/uname 级别），失败返回空串"""
    try:
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=10).decode().strip()
    except Exception:
        return ""


def detect_platform():
    """探测当前系统与 CPU 架构；处理 Apple 芯片 + Rosetta 转译 Python 的假阴性。"""
    system = platform.system()  # Windows / Darwin / Linux
    machine = platform.machine().lower()  # amd64|x86_64 / arm64
    info = {"system": system, "machine": machine, "python": platform.python_version()}

    if system == "Darwin":
        # Rosetta 下 arm64 Mac 的 Python 会报告 x86_64，用 sysctl 还原真实架构
        arm64 = _run_local(["sysctl", "-n", "hw.optional.arm64"])
        info["is_apple_silicon"] = (machine == "arm64") or (arm64 == "1")
        info["apple_silicon_via_rosetta"] = info["is_apple_silicon"] and machine == "x86_64"
        info["friendly"] = "macOS · Apple 芯片" if info["is_apple_silicon"] else "macOS · Intel"
        info["package_flavor"] = "aarch64.dmg" if info["is_apple_silicon"] else "x64.dmg"
    elif system == "Windows":
        info["is_apple_silicon"] = False
        info["friendly"] = "Windows (64 位)" if machine in ("amd64", "x86_64") else f"Windows ({machine})"
        info["package_flavor"] = "x64-setup.exe"
    else:
        info["is_apple_silicon"] = False
        info["friendly"] = f"{system} ({machine})"
        info["package_flavor"] = None  # Linux 走源码 / Docker，无桌面安装包
    return info


def fetch_releases(per_page=10, timeout=30):
    """只读 GET GitHub Releases API（不产生任何计费，不下载资产文件）。"""
    url = f"{RELEASES_API}?per_page={per_page}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "aiworkin-jianying-skill-bootstrap",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _asset_kind(name):
    lower = name.lower()
    if lower.endswith(".exe"):
        return "exe"
    if lower.endswith(".dmg"):
        return "dmg"
    return None


def pick_assets(release, flavor):
    """从某 release 的资产里挑出目标安装包；返回 (asset 或 None, 全部可用包名列表)"""
    all_names = []
    match = None
    for a in release.get("assets", []):
        name = a["name"]
        if _asset_kind(name):
            all_names.append(name)
            if flavor and name.endswith(flavor):
                match = a
    return match, all_names


def cmd_detect(_args):
    info = detect_platform()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_latest(args):
    try:
        releases = fetch_releases(per_page=15 if args.history else 5)
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        print(f"❌ 获取 GitHub Releases 失败（仅只读 API 调用，无计费）：{e}", file=sys.stderr)
        print(f"   可稍后重试，或直接访问: {RELEASES_PAGE}", file=sys.stderr)
        return 1
    if not releases:
        print("⚠️  未获取到任何 release。", file=sys.stderr)
        return 1

    for r in releases:
        tag = r.get("tag_name", "?")
        if not args.history and r is not releases[0]:
            break
        print(f"TAG {tag}  ({r.get('published_at', '')[:10]})")
        for a in r.get("assets", []):
            if _asset_kind(a["name"]):
                size_mb = (a.get("size") or 0) / 1024 / 1024
                print(f"  - {a['name']}  [{size_mb:.0f} MB]")
                print(f"    {a.get('browser_download_url', '')}")
    print(f"\n（完整历史: {RELEASES_PAGE} ）")
    return 0


def cmd_guide(args):
    info = detect_platform()
    print("=" * 62)
    print("AIPDD Drama Agent（短剧工厂）安装引导")
    print("=" * 62)
    print(f"当前系统: {info['friendly']}  (machine={info['machine']}, Python {info['python']})")

    flavor = info["package_flavor"]
    if flavor is None:
        print("\n本平台无桌面安装包，请走源码 / Docker 部署：")
        print(f"  git clone https://github.com/{REPO}.git")
        print(f"  cd {REPO.split('/')[-1]} && cp .env.example .env")
        print("  docker compose -f docker-compose.aipdd.yml up -d --build")
        print("  构建机建议 ≥8 GB 内存 / ≥40 GB 磁盘；启动后访问 http://localhost:8080")
        return 0
    if info.get("apple_silicon_via_rosetta"):
        print("ℹ️  检测到当前终端运行在 Rosetta 转译下，已按 Apple 芯片真实架构选择安装包。")

    print(f"应下载安装包类型: *{flavor}")
    try:
        releases = fetch_releases(per_page=15)
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        print(f"\n⚠️  GitHub API 暂不可达（{e}），请稍后重试或访问: {RELEASES_PAGE}")
        return 1

    chosen = None
    for r in releases:
        asset, _ = pick_assets(r, flavor)
        if asset:
            chosen = (r["tag_name"], asset)
            break
    if not chosen:
        print(f"\n⚠️  最近 {len(releases)} 个版本均未发布 {flavor} 包。")
        print(f"   请到 Releases 页确认，或改走源码 / Docker 部署方式: {RELEASES_PAGE}")
        return 1

    tag, asset = chosen
    print(f"\n最新版本匹配: {tag}")
    print(f"  文件名  : {asset['name']}")
    print(f"  大小    : {(asset.get('size') or 0) / 1024 / 1024:.0f} MB（请在网络充裕时下载）")
    print(f"  直链    : {asset['browser_download_url']}")
    print("\n安装注意事项：")
    for note in INSTALL_NOTES.get(_asset_kind(asset["name"]) or "", []):
        print(f"  · {note}")
    print("\n操作方式：请【自行复制上方直链到浏览器】点击下载，双击安装；本工具不会代您下载或执行安装程序。")
    print("装好并启动后，如需从 WorkBuddy / Claude Code 等 MCP 客户端驱动生产线：")
    print(f"  python {os.path.basename(__file__)} mcp-config --client workbuddy")
    print("  （桌面版也可在应用内「MCP → Local agent tools」页面一键生成配置）")
    return 0


def cmd_mcp_config(args):
    """打印 MCP 配置骨架；token 永远留空占位，绝不写入真实凭证。"""
    api_url = args.api_url or DEFAULT_API_URL
    env = {"DRAMACLAW_API_URL": api_url}
    if args.mode == "token":
        env["DRAMACLAW_AGENT_TOKEN"] = "<在此填入你自己的 st-… Key（仅存本机客户端配置，切勿外发/入库）>"
    else:
        env["DRAMACLAW_CE_OWNER"] = "1"
    host = api_url.split("//")[-1].split(":")[0].split("/")[0]
    if args.mode == "ce-owner" and host not in ("localhost", "127.0.0.1", "::1", "[::1]"):
        print(f"❌ CE-owner 模式仅允许 loopback 目标（官方桥接层会拒绝 host={host}）。",
              file=sys.stderr)
        print("   本机实例请用 --api-url http://localhost:8780；远程实例请改用 --mode token。", file=sys.stderr)
        return 1
    entry = {
        "command": "uv",
        "args": ["run", "python", "-m", MCP_MODULE],
        "env": env,
    }
    if args.client == "claude":
        cli = ["claude", "mcp", "add", "aipdd-drama"]
        for k, v in env.items():
            cli += ["--env", f"{k}={v}"]
        cli += ["--", "uv", "run", "python", "-m", MCP_MODULE]
        print("# Claude Code 一键命令（token 占位符替换后再执行）：")
        print(" ".join(f"'{c}'" if " " in c or "<" in c else c for c in cli))
        return 0
    cfg = {"mcpServers": {args.name: entry}}
    print(f"# {args.client} 等 MCP 客户端的 mcpServers 配置骨架（凭证留空，本机填写）：")
    print(json.dumps(cfg, ensure_ascii=False, indent=2))
    if args.client == "workbuddy":
        print("\n# 桌面版（exe/dmg）用户更推荐：打开 Drama Agent →「MCP → Local agent tools」页面，")
        print("# 一键生成 WorkBuddy/Claude Code/Cursor/Codex 适配条目（内置 Python 直跑桥接，无需 uv）。")
    return 0


def main():
    parser = argparse.ArgumentParser(description="AIPDD Drama Agent 下载引导 / MCP 配置探测（只读）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("detect", help="探测当前系统/CPU 架构（纯本地）")

    p_latest = sub.add_parser("latest", help="只读 GitHub API 列出安装包直链（不下载）")
    p_latest.add_argument("--history", action="store_true", help="列出最近多个版本而非仅最新")

    sub.add_parser("guide", help="输出适配本机的完整下载与安装引导")

    p_cfg = sub.add_parser("mcp-config", help="生成 MCP 客户端配置骨架（凭证留空）")
    p_cfg.add_argument("--client", default="workbuddy", choices=["workbuddy", "claude", "generic"])
    p_cfg.add_argument("--mode", default="ce-owner", choices=["ce-owner", "token"])
    p_cfg.add_argument("--api-url", default=None, help=f"REST 地址，默认 {DEFAULT_API_URL}")
    p_cfg.add_argument("--name", default="aipdd-drama", help="mcpServers 条目名")

    args = parser.parse_args()
    handlers = {"detect": cmd_detect, "latest": cmd_latest, "guide": cmd_guide,
                "mcp-config": cmd_mcp_config}
    sys.exit(handlers[args.command](args) or 0)


if __name__ == "__main__":
    main()
