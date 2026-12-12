# knowledge-index

对五个位置做**只读元数据采集**，生成一份 JSON 索引，并提供一个本地检索服务
（标准库 + 可选 jieba，无服务端依赖）。

五个来源：技能库、Git 仓库、飞书、极空间 NAS、本地文档。索引只回答「是什么、在哪、什么时候改的」，
不复制正文、不搬运文件；需要正文时按 `locator` 回源。

设计全文：[docs/design.md](docs/design.md)。英文版：[README.en.md](README.en.md)。

> **本仓库只含代码与脱敏样本，不存数据**：真实索引数据（`index.json`、`manual.json`、
> `hub.machine.json` 等）不进 git，只存本机与极空间备份（见文末「数据与备份」）。

## 仓库结构

| 路径 | 作用 |
|---|---|
| `ki.py` | 采集 CLI：`collect` / `render` / `search` / `stats` / `sample` |
| `adapters/` | 五个来源的采集器（skills / repos / feishu / zspace / local） |
| `search_engine.py` | 检索后端：jieba 分词 + SQLite FTS5 + BM25（无 jieba 时退化为 bigram） |
| `serve-index.py` | 检索服务：JSON API + 静态文件托管（界面与索引分离） |
| `web/` | 独立前端：`index.html` + `assets/style.css` + `assets/app.js`，只依赖 HTTP API |
| `zspace_dump.py` | NAS 元数据采集子进程（通过 `zspace-cli`） |
| `config.example.json` | 配置样例（默认值在 `ki.py` 内） |
| `requirements.txt` | 可选依赖：`jieba` |
| `sample/` | 可复现样本：每源最多 8 条，含 `manifest.json` 与生成时配置 |
| `tests/` | 31 个离线单测，不访问真实来源 |

## 快速开始

```powershell
# 0. 可选：装 jieba 提升中文分词质量（不装也能用）
python -m pip install -r requirements.txt

# 1. 生成可复现样本（每源最多 8 条）
python ki.py sample --limit 8 --out-dir sample

# 2. 全量采集
python ki.py collect --out index.json

# 3. 命令行查询 / 统计（默认 FTS5；--engine substring 回到旧逻辑）
python ki.py search 检索 --index index.json
python ki.py stats --index index.json

# 4. 起检索服务（网页 + API）
python serve-index.py --index index.json --manual manual.json
#    http://127.0.0.1:8787/
#    前端目录默认 web/，可用 --web-dir 换成任何静态页
```

## 界面与索引分离

- **索引能力**：`search_engine.py`（分词 + FTS5 + BM25）只做检索；`serve-index.py` 只做
  `HTTP JSON API + 静态文件托管`，不含任何页面 HTML。
- **可视化界面**：`web/` 是独立前端，只通过 `/api/*` 与后端交互；换界面不用碰索引代码，
  换索引实现也不用碰前端。`--web-dir <dir>` 可指向任意静态目录（甚至一个纯静态导出的页面）。
- 前端功能：即时搜索（180ms 防抖）、来源筛选、含隐藏项、手工条目增删改、路径复制、
  URL 深链（`/?q=索引&source=skills`）、`/` 聚焦、`Esc` 清空、跟随系统深浅色、移动端适配。
- 静态文件只允许 `web/` 目录内的 `.html/.css/.js/.svg/.png/.ico`，越界路径返回 404。

## 总览区块（2026-11-29）

索引页同时是本地 AI 总览，不改索引能力，只加聚合（`dashboard.py`）：

| 区块 | 来源 |
|---|---|
| 本地模型服务 | `MANIFEST.md` §3 端口表 + TCP 探活（运行中高亮，附实测 tok/s） |
| 技能域 / 仓库 | 索引里的 `skills` / `repos` 条目 |
| 最近会话 | `sessions/*` 按 mtime |
| 局域网设备 | `lan_devices`（一个或多个扫描缓存，按网段切分）；在线/离线、类型、延迟 |
| 视频 · 剧本 · 素材 | `media_roots` 目录扫描：视频/剧本/图片/音频计数 + 最近文件 |
| 磁盘 / 快捷入口 | 配置里的 `disk_roots` / `bookmarks` |

- 接口：`/api/overview`、`/api/skills`、`/api/repos`
- 本机路径与入口写 `hub.machine.json`（gitignore，样例见 `hub.example.json`）；
  不配置时用通用默认值（`~/models/MANIFEST.md`、`$DSH_HOME/sessions`、无磁盘、无书签、无设备、无素材）。
- 局域网设备读的是扫描缓存（`devices.json`），**不做实时扫描**；`lan_devices` 可给多个文件，
  页面按 `subnet` 切分，并标出本机当前网段；当前网段没扫过时显示「当前网络尚未扫描」。
  换网络后需要重新扫描缓存（`skill lan-device-center` 的扫描脚本）。
- 媒体目录扫描限深度 4，统计视频/剧本/图片/音频并列出最近 8 个文件；点击行复制完整路径。
- 只读：不启动/停止任何服务。

增量刷新（只重扫本次动过的来源，其余沿用上一份索引）：

```powershell
python ki.py collect --sources skills,repos --previous index.json --out index.json
python ki.py render --index index.json --out INDEX.md
```

`--sources` 取 `skills` / `repos` / `feishu` / `zspace` / `local`。首次运行不要带
`--previous`，先完整跑一次。

## 条目模型

```json
{
  "id": "skills:696a8f83b76d",
  "source": "skills",
  "kind": "skill",
  "title": "knowledge-index-service",
  "summary": "一句话说明",
  "locator": "C:\\Users\\...\\.agents\\skills\\knowledge-index-service",
  "url": null,
  "tags": ["基础与收尾"],
  "updated_at": "2026-11-15T19:07:19+08:00",
  "size": null,
  "content_hash": "5f7f9b38292fcc14",
  "extra": { "dir": "knowledge-index-service", "has_scripts": true },
  "first_seen": "...",
  "last_seen": "..."
}
```

`source` 固定五选一；`id` 由 `source + 定位信息` 哈希得到，刷新时用它做增量对账。

## 检索能力

- **采集**：只读元数据（标题、摘要、路径、标签、时间、大小、散列），不读正文。
- **检索**：`search_engine.py` 把 `title / summary / tags / locator` 用 jieba 分词后写入
  内存 SQLite FTS5；查询走同一套分词，按 BM25 排序（标题 10、标签 6、摘要 4、路径 1）。
  没有 jieba 时退化为中文「单字 + bigram」，仍然可检索。
- **细节**：英文按词并支持前缀（`skill` 命中 `skills-registry`）；中文单字（`索`）也可命中；
  空查询按「手工条目优先 + 标题」列出。
- **规模**：272 条时内存构建约 150ms（jieba 首次加载另计），单次查询 0.1–0.5ms。
- **对比**：旧子串匹配无排序，top 与查询无关；新引擎 top 明显更贴题：

| 查询 | 旧子串 top1 | 新引擎 top1 |
|---|---|---|
| 索引 | comfy-arm64-install | comfy-arm64-install |
| 飞书 | app-dev-flow | feishu-apps |
| 发布 | aigc-contest-submission | kuaishou-upload |
| 晚安故事 | goodnight-story-pipeline | goodnight-story-pipeline |
| dsh | dingtalk-tag | dsh-internals |

- **回退**：`python ki.py search <词> --engine substring` 保留旧逻辑，用于对照或排障。

## 服务 API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 搜索/管理页面 |
| GET | `/api/health` | 存活、索引条数、手工条数 |
| GET | `/api/stats` | 各来源数量、隐藏数、生成时间 |
| GET | `/api/search?q=&source=&limit=&include_hidden=1` | 搜索标题/摘要/路径/标签 |
| GET | `/api/entries?source=&offset=&limit=` | 分页 |
| POST | `/api/manual` | 新增手工条目 `{title,locator,summary?,tags?,url?}` |
| PATCH | `/api/manual/{id}` | 修改手工条目 |
| DELETE | `/api/manual/{id}` | 删除手工条目 |
| POST | `/api/hidden` | 隐藏生成条目 |

服务无鉴权，**只监听 127.0.0.1**；不要直接暴露到公网。

## 配置

默认值在 `ki.py` 的 `DEFAULT_CONFIG`；JSON 文件可覆盖任意分支：

```powershell
python ki.py sample --config config.example.json
```

常改项：

- `sources.feishu.lark_config_dir`：用哪个 lark-cli profile（样本用个人只读用户身份）。
- `sources.feishu.spaces`：空 = 所有可见空间；填空间 ID 可限定范围。
- `sources.zspace.python`：装了 `zspace-cli` 的解释器；主程序只需要标准库。
- `sources.local.roots`：本地文档根，支持 `~` 与环境变量。

`config.machine.json` 是本机工作副本，已被 gitignore。

## 安全边界

- 不读文档正文、不下载 NAS 文件、不读凭据文件。
- NAS 侧排除账号、密码、凭据、密钥、备份目录与图片/视频/音频等媒体扩展名。
- 本地侧排除 `keys.env`、`.env`、`id_rsa`、`secret`、`credential`、`password`、`cookie` 等文件名。
- 远端 URL 入索引前会剥掉账号/token。
- **`sample/` 含真实本机路径、飞书标题与 NAS 目录名**：仓库必须保持 private；对外发布前需脱敏
  （见 AGENTS.md「对外材料必须脱敏」）。

## 测试

```powershell
python -m unittest discover -s tests -v
```

## 恢复记录（2026-11-26）

这份代码原本散落在 `<workspace>\tools\knowledge-index`，2026-11-23 随工作树清理进入
回收站，主目录已丢失、`knowledge-index-service` skill 仍指向旧路径。当前版本从
`<code-root>\_trash-20261123\wrapup-index-step-7104e189e62a\tools\knowledge-index` 恢复
（14:42 版，含 `--sources` 增量刷新；另一副本 14:07 版缺这部分，未采用），并补入
`serve-index.py` 与 `docs/design.md`。恢复后 19 个单测全过。

## 数据与备份（2026-11-30）

- **仓库只放代码**：`index.json`、`manual.json`、`hub.machine.json` 等本机数据不进 git（.gitignore）。
- **数据备份点**：极空间 `public:/公共分组/AI项目/knowledge-index-data`，包含
  `index.json`、`INDEX.knowledge.md`、`manual.json`、`config.machine.json`、
  `hub.machine.json`、`devices.json`、`known.json` 与该目录的 `README.md`（含恢复路径）。
- 原则：公开仓库 = 代码；本机 + 极空间 = 数据。含本机路径/设备信息的文件不要推到公开仓库。

## 人物关系索引（2026-12-13）

在知识索引基础上增加人物与关系的本地索引，页面 `/persons.html`（顶部「人物」tab）。

- **数据文件**：`persons.json`（默认同目录；本机用 `--persons D:\dsh-workspace\registry\persons.json`），结构：

  ```json
  {"generated_at": "...",
   "persons": [{"id":"p-...","name":"张一","aliases":[],"tags":[],"note":"","created_at":"..."}],
   "relations": [{"id":"r-...","from":"p-1","to":"p-2","type":"兄弟","note":"","created_at":"..."}]}
  ```

- **API**：
  - `GET /api/persons?q=` 按名字/别名/标签/备注过滤
  - `GET /api/persons/graph` 节点 + 边（供可视化）
  - `POST /api/persons`、`PATCH /api/persons/<id>`、`DELETE /api/persons/<id>`（删除人物会连带删除相关关系）
  - `POST /api/relations`、`PATCH /api/relations/<id>`、`DELETE /api/relations/<id>`
- **页面能力**：人物卡片（别名 / 标签 / 备注 / 关系列表）、搜索过滤、新建/编辑/删除人物、添加/删除关系、右侧 SVG 圆形关系图。
- **数据边界**：`persons.json` 只在本机与极空间，不进公开仓库（`.gitignore` 排除）；每日 12:30 备份任务已纳入该文件。
- **启动**：`python serve-index.py --index <index.json> --manual <manual.json> --persons D:\dsh-workspace\registry\persons.json --web-dir web`

## AI 画布（2026-12-01）

索引页顶部的「画布」tab 是一个节点式无限画布，基于 **React + React Flow**，用于 AI 生图/生视频：

- 源码：`canvas-app/`（React 18 + `@xyflow/react` + Vite + TypeScript）
- 构建产物：`web/canvas-app/`（`npm run build` 输出，已提交，静态托管即可用）
- 访问：`/canvas-app/index.html`（索引页顶部 tab 直达）
- 节点：
  - **提示词**：文本，输出到下游
  - **生成**（图片）：SDXL，调 8188
  - **生成视频**：MiniMax H3，调 8190（尺寸 / 帧数 / 步数 / 种子；帧数按 `17k+5` 且 ≤158）
  - **图片/素材**：URL、本地文件（≤2MB）、拖拽进节点
- 多项目：顶部画布下拉可切换 / 新建 / 重命名 / 删除，全部存 localStorage
- 交互：拖节点、连线、滚轮缩放、底部 Controls、自动保存
- 后端代理（绕开 ComfyUI 的 Origin 403）：`/api/comfy/8188/*`、`/api/comfy/8190/*`
  （`models` / `prompt` / `history/<id>` / `view`）；端口表见 `COMFY_PORTS`

开发：

```bash
cd canvas-app
npm install
npm run dev      # Vite 开发服务器，/api 代理到 8787
npm run build    # 输出到 ../web/canvas-app
```

选型说明：对比 tldraw（React + 水印）、React Flow（MIT、35.5k★，Dify/Langflow 在用）、LiteGraph（Canvas2D）、ComfyArt（完整产品，可 iframe 嵌入）后选 React Flow——节点是普通 React 组件，接本地 ComfyUI 与后续扩展视频/素材节点成本最低。

## 已知限制

- 关键词子串匹配，中文无分词/拼音，长文档摘要不参与语义召回。
- 飞书与 NAS 采集依赖 `lark-cli` / `zspace-cli` 的登录态；未登录时该来源报错并记入
  `manifest.json`，不影响其余来源。
- `sample/` 的飞书部分只跑 3 个空间、NAS 扫描上限 500 条，是样本不是全量。
