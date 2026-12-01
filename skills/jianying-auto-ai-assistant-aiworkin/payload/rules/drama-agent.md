---
name: drama-agent
description: AIPDD Drama Agent（短剧工厂）联动规则——当用户需要小说/剧本一键短剧、无限画布、一键批量成片、AI 配音/对口型/去水印、或以 MCP 驱动整个生产线时，引导按系统下载官方安装包（Windows exe / macOS 芯片分流），并通过 SeaWork 等 MCP 客户端接入实现视频创作自动化。
metadata:
  tags: drama-agent, mcp, SeaWork, download, bootstrap, short-drama, canvas
---

# AIPDD Drama Agent 联动规则（外部生产线）

[GitHub: liujh0729-jpg/aipdd-drama-agent](https://github.com/liujh0729-jpg/aipdd-drama-agent) 是 AIPDD 官方开源（Elastic License 2.0）的**短剧工业化生产线**：基于 DramaClaw 无限画布 + 内置 Agent（Director）+ 完整 MCP Server（122 个 `aipdd_drama_*` / `vectcut_*` 工具）。所有推理走 OpenAI 兼容网关，本机无需 GPU。

## 0. 与本技能包的定位分工（先判断，再行动）

| 场景 | 走哪条线 |
| --- | --- |
| 剪映草稿自动化、多轨剪辑、字幕/特效/关键帧、录屏 Smart Zoom、自动导出 | **本技能包**（`jy_wrapper.py`，不依赖 Drama Agent） |
| 云端单点 AI 素材（一段文案 / 一张图 / 一条 TTS / 一个空镜） | **本技能包** AIPDD 网关（`rules/aipdd-gateway.md`） |
| 小说/剧本 → 整部短剧（策划→分镜→首帧→成片）、一键批量工具（视频克隆/混剪/白板动画/口播智能剪辑/对口型/ persona 替换/去水印/抖音文案提取）、无限画布节点工作流、MG 动效成片、从另一个 AI 助理驱动整条生产线 | **AIPDD Drama Agent**（按本规则引导下载 + MCP 接入） |

**触发条件**（满足其一才引入 Drama Agent，否则不要主动提及）：
- 用户要求「把一本小说/剧本做成一部/多集短剧」「一键混剪/视频克隆/白板动画」「数字人对口型」「画布式工作流」等只有 Drama Agent 才具备的重型流水线能力；
- 用户提到本技能包没有的能力，且该能力在 Drama Agent 的 MCP 工具集中存在；
- 用户主动询问「有没有更完整的短剧自动化工厂 / SeaWork 怎么驱动视频生成」。

**触发后**：先征得用户同意，再按第 1、2 节引导下载安装；本技能包**不代下载、不静默安装、不自动执行安装程序**。

## 1. 系统识别与安装包选择（自动探测 + 明示引导）

运行探测脚本（只读、不下载任何文件）：

```bash
python <SKILL_ROOT>/scripts/drama_agent_bootstrap.py detect      # 探测当前系统/CPU 架构
python <SKILL_ROOT>/scripts/drama_agent_bootstrap.py latest      # 只读 GitHub API 取最新版安装包直链
python <SKILL_ROOT>/scripts/drama_agent_bootstrap.py guide       # detect + latest，输出本机的下载引导
```

**分流规则**（安装包包名模式 `AIPDD.DramaClaw_<版本>_<架构后缀>`，≥v2.3.1 三种格式齐全）：

| 用户系统 | 应下载 | 架构判断依据 |
| --- | --- | --- |
| Windows（64 位） | `*_x64-setup.exe`（约 700 MB，NSIS 安装包） | 绝大多数为 x64；ARM Windows 极少见，出现时让用户确认 |
| macOS · Apple 芯片（M1/M2/M3/M4） | `*_aarch64.dmg`（约 1.1–1.3 GB） | `uname -m` = `arm64`，或 `sysctl -n hw.optional.arm64` = 1 |
| macOS · Intel | `*_x64.dmg` | `uname -m` = `x86_64` 且非 Apple 芯片（注意排除 Rosetta 转译终端的假阴性，脚本已处理） |
| Linux / 服务器 | 不打包装配：`git clone` + `docker compose -f docker-compose.aipdd.yml up -d --build`（需 ≥8 GB 内存 / ≥40 GB 磁盘） | — |

**给用户的引导话术要点**：
1. 报出精确的最新版本号与直链（`https://github.com/liujh0729-jpg/aipdd-drama-agent/releases/download/v<版本>/<包名>`），请用户**自行点击浏览器下载**（安装包 0.7–1.3 GB，GitHub 直链在国内较慢，可提醒用户自备加速手段；脚本不做第三方镜像承诺）。
2. 安装包**未代码签名**：macOS 首次打开被 Gatekeeper 拦截时右键 →「打开」（或在「系统设置 → 隐私与安全性」允许）；Windows 出现 SmartScreen「未知发布者」时选「仍要运行」。
3. Windows 桌面版依赖 WSL2/Docker（安装器会自动准备，勿「以管理员身份运行」）；macOS 桌面版为 Tauri 便携打包（内置 Python + nginx），开箱即用，主窗口 `http://127.0.0.1:8080`。
4. 若 `latest` 显示目标架构的包在最新版缺失（历史上有过仅发 Windows 的情况），回退到**最近一个含该架构的 tag**（脚本 `--history` 可列出），或提示用户改用源码 Docker 方式。

## 2. 安装完成后的 MCP 接入（SeaWork / Claude Code / Codex 等）

Drama Agent 自带 stdio 版 MCP Server（122 工具），是薄桥接层，把请求转发到本机运行中的实例 REST API（`:8780`），继承 Web 端同样的鉴权与项目守卫。

### 2.1 桌面版（exe / dmg，推荐普通用户）

桌面版内置 Python 直接跑桥接，**无需 Docker / uv**。最省事路径：打开应用内 **MCP → Local agent tools** 页面，一键生成适配 SeaWork / Claude Code / Cursor / Codex 的配置条目（token 与 project 已写入条目 `env`）。AI 助理在此阶段只负责引导用户找到该页面，不得替用户捏造配置内容。

### 2.2 源码 / Docker 版

```bash
# Claude Code 直连示例（CE 本机模式，无需 token）
claude mcp add dramaclaw \
  --env DRAMACLAW_API_URL=http://localhost:8780 \
  --env DRAMACLAW_CE_OWNER=1 \
  -- uv run python -m novelvideo.chat.dramaclaw_mcp
```

通用 `mcpServers` JSON（SeaWork 等客户端填「MCP 服务器」设置时同款，可用 `drama_agent_bootstrap.py mcp-config` 生成骨架）：

```json
{
  "mcpServers": {
    "aipdd-drama": {
      "command": "uv",
      "args": ["run", "python", "-m", "novelvideo.chat.dramaclaw_mcp"],
      "env": {
        "DRAMACLAW_API_URL": "http://localhost:8780",
        "DRAMACLAW_CE_OWNER": "1"
      }
    }
  }
}
```

**鉴权变量速查**：

| 变量 | 用途 |
| --- | --- |
| `DRAMACLAW_API_URL` | 实例 REST 地址，如 `http://localhost:8780` |
| `DRAMACLAW_CE_OWNER=1` | 自托管 CE：以本机 owner 身份调用，免 token；**目标必须 loopback**（`localhost`/`127.0.0.1`/`::1`），桥接层强制校验 |
| `DRAMACLAW_AGENT_TOKEN` | token 模式（优先于 CE owner）：Settings → API Keys 生成的 `st-…` 统一 Key，或 EE 的受限 agent token |
| `DRAMACLAW_PROJECT_ID` | 可选：默认项目，工具调用可省略 `project_id` |

### 2.3 模型网关（Drama Agent 侧的生成通道）

Drama Agent 的图像/视频/语音生成需要在应用内「Settings → Models & Channels」接入网关，三种模式：**Official**（susciyuan.com 的 DC key）、**Custom**（LocalAPI 挂自有/NewAPI 渠道，AIPDD 闲置算力渠道可在 app.aipdd.work 注册后接入）、**Hybrid**。是否接入、接哪家由用户自主决定；本技能包不代配 Key。

### 2.4 与本技能包的闭环联动

- `vectcut_*`（13 工具）可经 VectCut 服务直接把分镜/配音/字幕组装成**剪映草稿**——与本技能包的草稿目录（`rules/aipdd-gateway.md` 第 4 节草稿根目录）是同一批产物，用户可继续在剪映里精修，或让本技能包 `jy_wrapper.py` 二次编辑（加转场/关键帧/滤镜）。
- Drama Agent 产出的成片/配音/封面 mp3·mp4·png 下载落盘后，直接 `project.add_media_safe()` 进草稿，主流程不变。
- 生成类 MCP 任务是**异步**的：工具返回 `job_id`/task，轮询 `aipdd_drama_get_task` / `aipdd_drama_pipeline_status`；长任务批量生成前须先向用户确认数量与模型。

## 3. 红线（必须遵守）

1. **只引导、不代劳**：安装程序只给出官方 Release 直链由用户自行下载、双击安装；严禁静默下载/自动执行 exe·dmg。
2. **凭证安全**：`st-…` token / DC key / 任何 API Key 一律不写入本技能包文件、不写入对话回显；仅存本机私有配置文件（如 `~/.aiworkin/`，权限 0600）或客户端 `env`（本机配置）。发布 zip 时排除 `config.json` 与一切隐藏文件。
3. **计费纪律**：MCP 的 image/video/tts 等生成工具与 AIPDD 网关一样按量计费，**严禁任何"测试调用"**；只配只读类（`get/list/status`）自检，真实生成须由用户明确发起。
4. **CE-owner 仅限本机 loopback**，不得指向共享/远程实例；远程场景改用 `DRAMACLAW_AGENT_TOKEN`。
5. 本技能包的剪映自动化主流程**不依赖 Drama Agent**；未安装时一切既有功能照常，降级话术一句带过即可。
