# 知识索引：五位置完整方案

> 2026-11-14。交付由三部分组成：这份方案、可运行的采集工具 `tools/knowledge-index/`、以及五位置样本
> `tools/knowledge-index/sample/`。
>
> 结论沿用 10-28 与 11-14 两份治理文档：**不合并存储，合并索引。** 索引只是一层只读元数据，
> 不复制正文、不搬文件、不改变任何一个位置的权威性。

---

## 一、问题：五个位置各自能答一半

| 位置 | 本机入口 | 现在装什么 | 本索引读什么 | 本次样本 |
|---|---|---|---|---|
| 技能库 | `~/.agents/skills` | 222 个 skill（目录 + SKILL.md + scripts） | frontmatter 的 name/description、脚本有无、mtime、既有域分类 | 8 / 222 |
| 仓库 | `<code-root>`、`<workspace>\repos` | 6 个 git 仓库（代码、设计文档、快照） | 远端、分支、最后提交、README 首段 | 6 / 6 |
| 飞书 | 6 个 wiki 空间 + 资产台账多维表格 | 文档、文章、决策记录、220 条资产台账 | 空间/节点标题、类型、链接；多维表格名称与表数 | 8 / 37 |
| 极空间 | `/public`（桌面客户端） | 公共分组、项目、家庭影像、备份 | 目录树元数据（名称/大小/时间），文档文件 | 8 / 54 |
| 本地文件 | `<workspace>\docs`、`$DSH_HOME` | 方案文档、AGENTS、rules | 文件名、H1、大小、mtime | 8 / 10 |

五个位置真正的缺口不是“东西分散”，而是**没有任何一处能回答：这东西还在吗、哪份是权威、多久没改过**。
技能库有 `registry` 的域分类，但只覆盖 skills；仓库有 git 但只覆盖代码；飞书能搜但只覆盖飞书；
极空间能存但搜索弱；本地文件连索引都没有。

---

## 二、设计原则

1. **只读。** 采集器不写源、不移动文件、不下载正文。飞书只列节点，NAS 只列目录，本地只读文件头。
2. **元数据优先。** 索引保存“是什么、在哪、多大、什么时候变的”，正文永远留在原位，需要时按 locator 去取。
3. **一源一 adapter。** 五个来源各自独立，一个源超时或缺少凭据，只把该源标成 `errors`，其余照常产出。
4. **样本可复现。** 同一份输入与同一个 `--limit`，抽样结果固定（均匀抽样，不是“取前 N 条”）。
5. **默认排除敏感项。** 凭据文件、账号/密码目录、备份目录、会话记录、媒体文件不进入索引。

---

## 三、统一条目模型

每条记录是 `index.json.entries[]` 的一个对象：

| 字段 | 说明 |
|---|---|
| `id` | `source:sha1(locator)[:12]`；locator 是稳定标识，标题变了 id 不变 |
| `source` | `skills` / `repos` / `feishu` / `zspace` / `local` |
| `kind` | `skill` / `repo` / `wiki_doc` / `bitable` / `nas_dir` / `nas_file` / `local_doc` / `rule` |
| `title` | 人读标题；skill 取 frontmatter name，仓库取目录名，wiki 取节点标题 |
| `summary` | 一句话；来源没有摘要时为空，不编造 |
| `locator` | 绝对路径 / NAS 路径 / `https://my.feishu.cn/wiki/<node_token>` |
| `url` | 可点开的远程链接（仓库的 https 远端、飞书节点） |
| `tags` | 域、空间名、扩展名、远端主机等 |
| `updated_at` | 源侧的修改时间；飞书节点暂无该字段 |
| `size` | 字节数；目录与飞书节点为空 |
| `content_hash` | `title|locator|size|updated_at` 的短哈希，用于后续判断“变没变” |
| `first_seen` / `last_seen` | 首次/最近一次被索引的时间；刷新时保留 `first_seen` |
| `extra` | 来源特有字段：`dir`、`domain`、`remote`、`space_id`、`node_token`、`is_dir` 等 |

`id` 的规范化只做三件事：反斜杠转正斜杠、去首尾空白、转小写。Windows 路径大小写不敏感，
标题可以随便改，locator 不应该改。

生命周期（M2 落地）：连续 N 次刷新没出现的条目标 `stale`，不立刻删除；`verified` 与
`canonical/mirror` 由人工或 `assets.yaml` 提供，**索引不猜权威性**。

---

## 四、架构与文件

```
config.json
   │
   ├─ skills.collect()   ─┐
   ├─ repos.collect()     │  每个 adapter 返回 (entries, errors, meta)
   ├─ feishu.collect()    ├─→ collect_entries() ─→ even_sample(limit)
   ├─ zspace.collect()    │                          │
   └─ local.collect()    ─┘                          ├─→ index.json
                                                     ├─→ INDEX.md（人读）
                                                     └─→ manifest.json（每源数量/耗时/错误）
```

| 文件 | 作用 |
|---|---|
| `ki.py` | CLI：`collect` / `render` / `sample` / `search` / `stats` |
| `adapters/base.py` | 条目构造、frontmatter 解析、均匀抽样、时间格式化 |
| `adapters/skills.py` | 技能库 |
| `adapters/repos.py` | git 仓库 |
| `adapters/feishu.py` | wiki 节点 + 多维表格（通过 lark-cli） |
| `adapters/zspace.py` | 极空间（通过 `ZSPACE_PYTHON` 调用 `zspace_dump.py`） |
| `adapters/local.py` | 本地文档 |
| `zspace_dump.py` | 在装有 `zspace-cli` 的解释器里跑，输出目录树 JSON |
| `sample/` | 本次样本：`index.json`、`INDEX.md`、`manifest.json`、`config.used.json` |
| `tests/test_core.py` | 离线单测，不需要真实来源 |

主工具只用标准库；`zspace-cli` 只出现在 `zspace_dump.py` 子进程里，因此没装 NAS SDK 时也能采集其余四源。

---

## 五、五个采集器

### 5.1 技能库

- **读**：`~/.agents/skills/*/SKILL.md` 的 YAML frontmatter（name、description），目录内是否有脚本，SKILL.md 的 mtime。
- **复用**：`<workspace>\registry\domains.json` 的 `map`/`domainDefs`，把已有九域分类带进 `tags`/`extra.domain`，不另起一套。
- **边界**：不读 scripts 内容；`description` 支持折行与 `>` 块；不把 222 条全塞进 agent 上下文。
- **失败**：单个 SKILL.md 读失败记一条 error，继续扫。

### 5.2 仓库

- **读**：在配置的根目录下按深度找 `.git`；`git remote get-url origin`、`rev-parse --abbrev-ref HEAD`、`log -1 --format=%cI%x09%s`；README 的首个 H1 与首段。
- **边界**：远端 URL 里的账号/token 一律剥掉，只保留 `https://host/owner/repo`；不读代码、不算语言统计。
- **失败**：某个仓库 git 命令超时/失败记 error，条目仍保留（没有远端就是 `local` 标签）。

### 5.3 飞书

- **身份**：`LARKSUITE_CLI_CONFIG_DIR=~/.lark-cli-main`（本人用户身份，只读）。superagent 的 bot 身份缺
  `wiki:*` scope，不能用于读用户知识库。
- **读**：`wiki +space-list` 列空间；`wiki +node-list` 按空间/父节点分页（每页 50），`node_depth=2`；
  每个空间最多 `max_nodes_per_space` 个节点；`bitable_tokens` 列多维表格名称与表数。
- **边界**：**不读文档正文**，只取标题、类型、node_token；URL 是文档链接，不是 API 凭据。
- **稳定性**：单次调用 25 秒超时，超时杀进程树并重试一次；仍失败就跳过该空间并在 `errors` 里留痕。
  （实测遇到过飞书接口偶发停顿，这正是加超时+重试的原因。）
- **隐私**：样本默认只选 3 个空间（`config.machine.json`），全量运行时把 `spaces` 留空即可扫全部 6 个。

### 5.4 极空间

- **读**：`ZSPACE_PYTHON`（本机 `<workspace>\tools\venv-zspace\Scripts\python.exe`）跑 `zspace_dump.py`，
  Breadth-First 遍历 `/public`，深度 2，最多 500 条；元数据为名称、路径、是否目录、大小、mtime。
- **边界**：只读公共空间（本机对私有空间返回 `N001411`，不是权限配置能绕过的）；不下载文件。
- **排除**：媒体扩展名（图片/视频/音频/数据库临时文件），以及目录名含“图片/相册/影像/录音/视频/电影/
  电视剧/影视/音乐/听力/相机/素材/账号/密码/凭据/密钥/备份/secret/token/credential”的整棵子树。
  这些是知识索引的噪声或敏感面，不是内容本身。
- **降级**：SDK/桌面客户端不可用时只记一条 error，其余四源照常产出。

### 5.5 本地文件

- **根**：`<workspace>\docs`（深度 2）与 `$DSH_HOME`（深度 1，只取 AGENTS.md 和 rules/）。
- **扩展名**：`.md .pdf .docx .xlsx .pptx .txt .html`；单文件上限 8 MB；0 字节文件跳过。
- **排除**：`.git`、`node_modules`、缓存、`sessions`、`session-handoff`、`profiles` 等目录；
  文件名含 secret/credential/password/cookie/id_rsa 或 `.env`/`keys.env` 的一律不读。
- **读**：只读前 4 KB 找 H1；`AGENTS.md` 或 `rules/` 下的标 `rule`，其余标 `local_doc`。

---

## 六、本次样本

生成命令（本机）：

```powershell
$py = 'D:\Python312-arm64\python.exe'
& $py tools/knowledge-index/ki.py sample `
    --config tools/knowledge-index/sample/config.used.json `
    --limit 8 `
    --out-dir tools/knowledge-index/sample
```

本次实际配置随样本提交（`sample/config.used.json`），可直接作为 `--config` 复现；仓库里另有一个
`config.machine.json` 工作副本，已被 gitignore。

结果（以 `sample/manifest.json` 为准）：

| 来源 | 本次 | 可用 | 耗时 | 错误 | 说明 |
|---|---:|---:|---:|---:|---|
| 技能库 | 8 | 222 | 0.11s | 0 | 按名称排序后均匀抽样 |
| 仓库 | 6 | 6 | 1.23s | 0 | 本机全部仓库 |
| 飞书 | 8 | 37 | 11.74s | 0 | 3 个空间 36 个节点 + 1 个多维表格 |
| 极空间 | 8 | 54 | 4.96s | 0 | `/public` 扫描 500 条，过滤后 54 条 |
| 本地文件 | 8 | 10 | 0.01s | 0 | 两个本地根 |
| **合计** | **38** | — | **≈18s** | **0** | — |

**抽样规则**：先把每个源的条目按标题排序，再按 `--limit` 取等距下标（`even_sample`）。
输入和上限不变时结果固定，所以“每个位置只取一部分”是可复核的，不是随便抓几条。
仓库只有 6 个，所以是 6 而不是 8。

产物：

- `sample/index.json`：机器可读，38 条，包含完整字段。
- `sample/INDEX.md`：人读，按来源分组；由 `render` 生成，不手工维护。
- `sample/manifest.json`：每源 collected/available/errors/耗时/limit_hit，以及平台与 Python 版本。
- `sample/config.used.json`：本次实际配置（不含任何密钥值）。

---

## 七、刷新与运维

- **样本**：`sample` 适合评审与演示，每次重新均匀抽样；不要拿它当全量索引。
- **全量**：`collect` 不带 `--limit`，写 `index.json`；加 `--previous` 可保留 `first_seen`。
- **推荐节奏（M2）**：每天一次全量（飞书/NAS 只在有变化时慢，17 秒的量级完全可接受）；
  设置计划任务后，人只看 `INDEX.md` 的 diff 与 manifest 的错误数。
- **doctor（M2）**：在现有五条红灯（漂移/孤儿/过期/泄漏/断链）之上，这份索引能直接提供三条：
  - 过期：`updated_at` 早于 `verified` 或超过阈值；
  - 断链：`locator` 不存在（本地路径、仓库路径、NAS 路径）；
  - 泄漏：本地/技能路径里出现疑似凭据的文件名。
  仍按“红灯要么修、要么显式接受”的原则，不追求清零。
- **存储位置**：样本随工具在仓库里；全量 `index.json` 建议放 `<workspace>\registry\`，与
  `APP-MAP.md`、`INDEX.skill.md` 并列，由计划任务刷新，避免把机器状态写进 git。

---

## 八、查询与消费

当前（M1）：

```powershell
python tools/knowledge-index/ki.py search 方案 --index tools/knowledge-index/sample/index.json
python tools/knowledge-index/ki.py stats  --index tools/knowledge-index/sample/index.json
```

后续：

- **人**：`INDEX.md` 直接看；稳定后把全量生成物同步到飞书 wiki 一页（链接不变，覆盖更新）。
- **agent**：把 `search` 包成 DSH 只读工具；或生成 ≤8 KB 的分类索引注入 system prompt，
  需要细节时按 locator 回源，不把 222 条描述塞进上下文。
- **台账**：`index.json` 与飞书「我的资产台账」互补——台账存人工维护的 canonical/状态，索引存机器可采集的事实；
  两边用 `id` 对齐，M2 再做双向核对。

---

## 九、安全与权限

1. **永不确定凭据值。** 采集器只记录“文件在哪”，不读 keys.env、`.env`、id_rsa、cookie 等；
   NAS 侧对账号/密码/凭据目录整棵跳过。
2. **不复制正文。** 飞书只列节点，本地只读 H1，NAS 不下载；索引泄漏的后果是“知道有什么”，不是“拿到内容”。
3. **身份最小化。** 飞书用本人用户身份的只读 scope；不用 bot 身份读用户知识库；不用 superagent 的 token 写任何东西。
4. **私有仓库边界。** 本样本含真实路径、飞书标题与 NAS 目录名，仓库必须保持 private；
   `config.machine.json` 不进 git（已 gitignore）；对外演示时只发 `INDEX.md` 的脱敏版本。
5. **失败不阻塞。** 任一源缺凭据/超时，其余源仍产出；错误进 manifest，不伪装成“没有条目”。

---

## 十、验收（本次实际跑过的）

| 判据 | 结果 |
|---|---|
| 五个位置都有条目 | 5/5，38 条 |
| 每条字段完整（id/source/kind/title/locator/tags/content_hash/first_seen/last_seen） | 38/38 |
| id 唯一 | 38/38 |
| 抽样可复现（同输入同上限） | `even_sample` 单测通过 |
| 只读（未改任何源） | 只写 `sample/` 四个文件 |
| 无凭据模式（keys.env/password/secret/PRIVATE KEY） | 扫描 0 命中 |
| 搜索可用 | `search 方案` 返回 2 条（两份本地方案文档） |
| 离线单测 | 15 个通过 |
| 语法检查 | 全部模块 `py_compile` 通过 |
| 采集错误 | 最终样本 0 条（过程中遇到过飞书接口停顿，已由超时+重试兜住） |

样本本身不是“全量索引已上线”，它只证明：**五源可采、模型自洽、抽样可控、失败可降级**。

---

## 十一、路线图

| 阶段 | 内容 | 状态 |
|---|---|---|
| **M1（本次）** | 方案 + 五源采集器 + 38 条样本 + 离线单测 | ✅ 完成 |
| **M2（下一步）** | 全量刷新（6 个飞书空间、全部本地根）、计划任务、`stale`/doctor、飞书台账对账 | 待做 |
| **M3** | DSH 只读查询工具、跨源重复识别、agent 视图（≤8 KB）、可选全文/向量检索 | 待做 |

M2 开始前需要确认两件事：全量飞书空间是否都允许本人身份读；极空间是否要把私有空间纳入（当前只有 `/public` 可读）。
这两条不是代码问题，是权限边界。

---

## 十二、已知限制（不藏的）

- 样本只覆盖 3 个飞书空间，不是 6 个；`available=37` 也是这 3 个空间的结果。
- 飞书节点没有 `updated_at`；M1 不抓文档正文，所以 wiki 条目的“摘要”只有空间名与类型。
- 极空间只读 `/public`，深度 2、最多 500 条；BFS 保证先拿到浅层，但大树仍会被上限截断。
- 本地文件只索引两个根；`D:\Documents` 以微信/照片为主，未纳入。
- 没有 stale/prune、没有跨源去重、没有权限模型；`index.json` 的读者能看到全部 locator。
- 继续沿用 Windows 路径与两个本机 CLI（lark-cli、zspace-cli）；跨平台是后续工作。
- 机器可读字段依赖各源 API 的稳定性；飞书接口偶发停顿，已加 25s 超时 + 一次重试，仍失败会进 `errors`。

---

## 十三、与既有方案的关系

- `<workspace>\docs\资产统一治理方案.md`（10-28）提出“注册表 + 三视图 + 五红灯”；
  `知识存储归拢方案.md`（11-14）比较四方案后推荐“注册表 + 四库各司其职”。
- 本文把其中“**索引**”这一层做成了可运行的东西：五源采集、统一模型、样本、manifest。
- 已有的 `<workspace>\registry` 继续负责技能域分类与 `APP-MAP.md`；本工具读取它的
  `domains.json`，不替换它。`canonical/mirror` 的权威判定仍留给未来的 `assets.yaml` 或人工登记，
  索引只陈述“看到什么”，不替人决定“哪份算数”。

---

## 附录 A：配置项

```json
{
  "schema": 1,
  "sources": {
    "skills": { "root": "~/.agents/skills", "registry_dir": "<workspace>\\registry" },
    "repos": { "roots": ["<code-root>", "<workspace>\\repos"], "max_depth": 1 },
    "feishu": {
      "lark_config_dir": "~/.lark-cli-main",
      "spaces": [],
      "node_depth": 2,
      "max_nodes_per_space": 200,
      "bitable_tokens": [],
      "delay_s": 0.12
    },
    "zspace": {
      "python": "<装有 zspace-cli 的 python>",
      "root": "/public",
      "depth": 2,
      "max_entries": 500
    },
    "local": {
      "roots": [
        { "path": "<workspace>\\docs", "depth": 2, "label": "工作文档" },
        { "path": "$DSH_HOME", "depth": 1, "label": "规则与配置" }
      ],
      "include_ext": [".md", ".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".html"],
      "max_size_mb": 8
    }
  }
}
```

`spaces` 为空 = 所有可见空间；`bitable_tokens` 为空 = 不列多维表格。路径均支持 `~` 与环境变量。

## 附录 B：命令

```powershell
# 样本（每源 8 条，固定抽样）
python tools/knowledge-index/ki.py sample --limit 8 --out-dir tools/knowledge-index/sample

# 全量（不带上限）
python tools/knowledge-index/ki.py collect --out index.json --previous index.json

# 渲染与查询
python tools/knowledge-index/ki.py render --index index.json --out INDEX.md
python tools/knowledge-index/ki.py search 出门禁 --index index.json
python tools/knowledge-index/ki.py stats --index index.json

# 离线单测（不访问任何真实来源）
python -m unittest discover -s tools/knowledge-index/tests
```
