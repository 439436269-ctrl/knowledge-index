# knowledge-index

中文说明：[README.zh-CN.md](README.zh-CN.md)

A read-only metadata index across the five places this machine keeps knowledge:

| Source | Adapter | What is read |
|---|---|---|
| Skills (`~/.agents/skills`) | `adapters/skills.py` | `SKILL.md` front matter, scripts presence, mtime, existing domain map |
| Git repos (`<code-root>`, `<workspace>\repos`) | `adapters/repos.py` | remote, branch, last commit, README first paragraph |
| Feishu (wiki + bitable) | `adapters/feishu.py` | space/node titles and links through `lark-cli`; no document bodies |
| ZSpace NAS (`/public`) | `adapters/zspace.py` | directory tree metadata through `zspace-cli`; no downloads |
| Local documents | `adapters/local.py` | file names, first heading, size, mtime |

The full design, boundaries, refresh model and acceptance evidence live in
[`docs/knowledge-index-plan.md`](../../docs/knowledge-index-plan.md).

## Quick start

```powershell
# small, reproducible sample: at most 8 entries per source
python tools/knowledge-index/ki.py sample --limit 8 --out-dir tools/knowledge-index/sample

# full index into the current directory
python tools/knowledge-index/ki.py collect --out index.json

# query and report (works against either the sample or a full index)
python tools/knowledge-index/ki.py search 方案 --index index.json
python tools/knowledge-index/ki.py stats --index index.json
```

`sample` writes `index.json`, `INDEX.md`, `manifest.json` and `config.used.json`.
`manifest.json` is the source of truth for per-source counts, elapsed time and errors.

## Incremental refresh (registering the wrap-up)

Rescan only the sources this session touched; the rest are carried over from the previous
index unchanged (`first_seen`/`last_seen` keep their old values, so a skipped source is never
reported as re-verified):

```powershell
python tools/knowledge-index/ki.py collect --sources skills,repos --previous index.json --out index.json
python tools/knowledge-index/ki.py render --index index.json --out INDEX.md
```

`--sources` accepts `skills`, `repos`, `feishu`, `zspace` and `local`. Do not use it on the very
first run when there is no `--previous` index; run a full `collect` once instead.
The `wrap-up` skill's step 6c uses this path to register the skills, repos, Feishu nodes, NAS
directories and local documents created or changed during a session.

## Configuration

Defaults live in `ki.py`; a JSON file can override any branch (see
[`config.example.json`](config.example.json)):

```powershell
python tools/knowledge-index/ki.py sample --config tools/knowledge-index/config.example.json
```

Important settings:

- `sources.feishu.lark_config_dir` — which lark-cli profile to use. The sample uses the personal
  profile (`~/.lark-cli-main`) with read-only user scopes; the superagent bot profile lacks `wiki:*`.
- `sources.feishu.spaces` — empty means every visible wiki space; list IDs to bound an API run.
- `sources.zspace.python` — interpreter that has `zspace-cli` installed. The main scanner only
  needs the standard library and shells out to `zspace_dump.py`.
- `sources.local.roots` — local document roots; paths support `~` and environment variables.

`config.machine.json` is ignored by git. The committed `sample/config.used.json` shows exactly
which settings produced the sample.

## Sample

`sample/INDEX.md` is the human view (38 entries: 8 skills, 6 repos, 8 Feishu, 8 ZSpace, 8 local).
It is a sample, not a full index: the Feishu run is limited to three spaces and the NAS run stops
at 500 scanned entries. See `sample/manifest.json` for the limits that were hit.

## Security

- Metadata only: no document bodies, no NAS downloads, no credential files.
- Credential-looking names are excluded on the NAS (`账号/密码/凭据/密钥/备份/secret/token/credential`)
  and locally (`keys.env`, `.env`, `id_rsa`, `secret`, `credential`, `password`, `cookie`).
- Remote URLs are stripped of embedded credentials before they reach the index.
- The sample contains real local paths, Feishu titles and NAS directory names: **keep this
  repository private**. Do not reuse `INDEX.md` in public material without redacting it.

## Tests

```powershell
python -m unittest discover -s tools/knowledge-index/tests
```

The tests are offline: front-matter parsing (including folded continuation lines), stable IDs,
uniform sampling, git URL normalisation, Markdown escaping, and the default five-source config.
