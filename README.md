# BIOS-Parametrorum-Praedefinitorum

本仓为九款 ASUS 主板建立 BIOS 参数配方。每条可审查的设置都绑定具体型号、原厂版本、CAP 摘要和解压模块中的原始表单证据。开发者可以从 ASUS 取回同一份原件，重做提取，核对选项、默认值及依赖，再用只读规划器审查本板 Profile。

**2026-12-08 交付的是静态取证与工程计划。** 九板共有 10,192 个主映射问题，W890E 另有 5 个独立 FSP 问题。九个原版 CAP 的 18 项嵌入公钥签名均已离线核验。实物主板测试次数为 0，硬件状态为 `UNVERIFIED_ON_HW`，定制镜像发布状态为 `HOLD`。本阶段只交付源码与静态证据，修改版 CAP 产出为 0。核对最新版派发、完成数、模型配置和审计截面请读机读汇总。[编排摘要](docs/ORCHESTRATION_SUMMARY.json) · [红队报告](docs/REDTEAM_REPORT.md)

## 支持的主板

九板在能够进入 Setup 时，原厂常规更新主通道均为 ASUS EZ Flash。选包时核对完整丝印、修订、原版 ZIP 和 CAP。下表可进入单板说明，完整双 SHA-256、官方公告、直链和原件通道可按型号查表。[九板基线及双摘要](docs/BASELINES.md) · [逐板更新与恢复通道](docs/FLASH_CHANNELS.json)

| ASUS 官方型号 | boards/ 下的目录 | 前缀 | 原版 | 静态问题 | FlashBack 短名 |
| --- | --- | --- | --- | ---: | --- |
| [ROG MAXIMUS Z790 HERO](boards/asus-rog-maximus-z790-hero/README.md) | `asus-rog-maximus-z790-hero` | `ASUS-Z790-HERO` | `3301` | 1,091 | `MZ790H.CAP` |
| [ProArt Z790-CREATOR WIFI](boards/asus-proart-z790-creator-wifi/README.md) | `asus-proart-z790-creator-wifi` | `ASUS-Z790-CREATOR` | `3301` | 962 | `PAZ790CW.CAP` |
| [Pro WS W790E-SAGE SE](boards/asus-pro-ws-w790e-sage-se/README.md) | `asus-pro-ws-w790e-sage-se` | `ASUS-W790E-SAGE-SE` | `2003` | 515 | `PWW790SG.CAP` |
| [Pro WS W790-ACE](boards/asus-pro-ws-w790-ace/README.md) | `asus-pro-ws-w790-ace` | `ASUS-W790-ACE` | `2003` | 601 | `PWW790A.CAP` |
| [Pro WS W890E-SAGE SE](boards/asus-pro-ws-w890e-sage-se/README.md) | `asus-pro-ws-w890e-sage-se` | `ASUS-W890E-SAGE-SE` | `0603` | 1,981 + 5 补录 | `A5709.CAP` |
| [Pro WS W890-SAGE](boards/asus-pro-ws-w890-sage/README.md) | `asus-pro-ws-w890-sage` | `ASUS-W890-SAGE` | `0603` | 868 | `A5710.CAP` |
| [Pro WS WRX90E-SAGE SE](boards/asus-pro-ws-wrx90e-sage-se/README.md) | `asus-pro-ws-wrx90e-sage-se` | `ASUS-WRX90E-SAGE-SE` | `1405` | 1,183 | `A5496.CAP` |
| [Pro WS TRX50-SAGE WIFI](boards/asus-pro-ws-trx50-sage-wifi/README.md) | `asus-pro-ws-trx50-sage-wifi` | `ASUS-TRX50-SAGE-WIFI` | `1405` | 1,413 | `A5497.CAP` |
| [Pro WS TRX50-SAGE WIFI A](boards/asus-pro-ws-trx50-sage-wifi-a/README.md) | `asus-pro-ws-trx50-sage-wifi-a` | `ASUS-TRX50-SAGE-WIFI-A` | `0705` | 1,578 | 暂停，短名冲突 |

TRX50 WIFI A 是独立 BIOS 分支。0705 公告写 `A5492.CAP`，本版 CAP 和 A 型号手册为 `A5692.CAP`。该板自动改名关闭，FlashBack 暂停。常规 EZ Flash 选 A 型号原件。非 A 版的 `A5497.CAP` 只用于自己的 1405 包。[A 版板档](boards/asus-pro-ws-trx50-sage-wifi-a/board.yaml)

## 从一份干净源码复现

以下命令供所有者公开源码之后的干净克隆，以及已经具备公开源码的本地目录使用。在非系统盘进入仓库根目录，使用 Windows x64、Windows PowerShell 5.1、Git 和可执行的 Python 3.10 或更高版本。本批实际工具为 Python 3.12.14、UEFIExtract NE A77 和 IFRExtractor-RS v1.6.1。Python 仅用标准库，工具锁给出上游软件包与可执行成员的 SHA-256。首次取件需能访问 ASUS 和工具的 GitHub Releases。[工具锁](scripts/toolchain.lock.json)

以下代码块在同一个 PowerShell 会话运行。已有 Python 环境可把 `$python` 指向该解释器的绝对路径。公开复核脚本会校验 `main`、目标仓库的 `origin` 收发地址以及本地缓存排除规则。

```powershell
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath '.').Path
$cache = Join-Path $root '.tmp-codex'
$dirs = @{
    TEMP = 'tmp'
    TMP = 'tmp'
    TMPDIR = 'tmp'
    CARGO_TARGET_DIR = 'cargo-target'
    CARGO_HOME = 'cargo-home'
    GOCACHE = 'go-build'
    GOMODCACHE = 'go-mod'
    GARBLE_CACHE = 'garble-cache'
    UV_CACHE_DIR = 'uv-cache'
    PIP_CACHE_DIR = 'pip-cache'
    npm_config_cache = 'npm-cache'
}
foreach ($key in $dirs.Keys) {
    [Environment]::SetEnvironmentVariable($key, (Join-Path $cache $dirs[$key]), 'Process')
}
[void][IO.Directory]::CreateDirectory($env:TEMP)
$env:PYTHONDONTWRITEBYTECODE = '1'
$python = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
function Invoke-ProjectPython {
    & $python -B @args
    if ($LASTEXITCODE -ne 0) { throw "Python failed with exit code $LASTEXITCODE" }
}
Invoke-ProjectPython -c 'import sys; assert sys.version_info >= (3,10), sys.version'
& .\scripts\Review-Repository.ps1 -Python $python
Invoke-ProjectPython scripts/prepare_tools.py --install
```

以下函数按 `board.yaml` 固定的 HTTPS 下载地址和双摘要恢复本板，成功才继续提取、回放和只读规划。未带 `--pinned` 的下载器查询官方目录并选择当时的正式版，适合发现新版本。新版本需另建取证基线。

```powershell
function Test-BoardBaseline([string]$BoardSlug) {
    $metaPath = "boards/$BoardSlug/board.yaml"
    $meta = Get-Content -LiteralPath $metaPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($meta.board_slug -cne $BoardSlug) { throw 'Board identity mismatch' }
    Invoke-ProjectPython scripts/fetch_asus.py --board $BoardSlug --pinned
    Invoke-ProjectPython scripts/verify_baselines.py --board $BoardSlug
    Invoke-ProjectPython scripts/extract_ifr.py --board $BoardSlug --cap $meta.baseline.cap_path --expected-sha256 $meta.baseline.cap_sha256
    Invoke-ProjectPython scripts/replay_maps.py --board $BoardSlug
    Invoke-ProjectPython scripts/replay_runtime_bindings.py --board $BoardSlug
    Invoke-ProjectPython scripts/verify_capsule_signatures.py --board $BoardSlug
    Invoke-ProjectPython scripts/inspect_labels.py --board $BoardSlug
    Invoke-ProjectPython scripts/plan_profile.py "boards/$BoardSlug/profiles/template.json" --cap $meta.baseline.cap_path
}
Test-BoardBaseline 'asus-pro-ws-w890e-sage-se'
```

W890E 0603 的预期结果是提取状态 `indexed`、主图 1,981 题、补录 5 题、两项嵌入公钥签名成立，空 Profile 返回 `mode=review-only` 和 `cap_bytes_written=0`。其余八板的补录回放均为 0。完整重建需要九份原件以及九板提取树。已按上例完成 W890E 后，可在同一会话顺序运行其余八板，再用无 `--board` 的校验器生成私有清单。

```powershell
Get-ChildItem -LiteralPath boards -Directory |
    Where-Object { $_.Name -ne 'asus-pro-ws-w890e-sage-se' } |
    ForEach-Object { Test-BoardBaseline $_.Name }
Invoke-ProjectPython scripts/verify_baselines.py
& .\scripts\Review-Repository.ps1 -Python $python -LocalEvidence
```

**已有完整取证工作区**可直接从上述第一个代码块设置解释器和缓存，然后运行 `& .\scripts\Review-Repository.ps1 -Python $python -LocalEvidence`。期望 `boards=9`、`verified_oem_pairs=9`、`label_audit_boards=9`、`verified_embedded_signatures=18`、`problems=[]`。仅有干净源码时，公开检查的 `local_evidence_checked=false`。逐板重建能回放公开结论，原始调度回执和各角色独立取证另存于原工作区。所有者亲自暂存、审查及推送的 PowerShell 5.1 清单见发布政策。[PowerShell 检查器](scripts/Review-Repository.ps1) · [所有者复核和推送清单](docs/REPO_RELEASE_POLICY.md)

## 查参数、准备试验与归档

1. 从九大类参数矩阵查具体型号及细项。每个问题区分原件声明、菜单和选项的可达条件、运行效果。`缺证` 和 `不适用` 分别保留。再到 `boards/<slug>/maps/verified.json` 查看英文证据行、模块摘要、FormSet、VarStore、条件和回调。W890E 的 5 个 FSP 问题在其单独清单，只供补充核验。[参数矩阵](docs/PARAMETER_MATRIX.md) · [机读参数目录](schemas/parameter_catalog.yaml)
2. 同板 `profiles/template.json` 默认无设置。规划器只为当前 CAP 定位并检查已核定类型、编码范围、枚举和重叠。每个有值的结果保留 `HOLD_FOR_REVIEW`、证据坐标、选项与条件。首轮实物工作从该板 OEM 保守基线、独立恢复与原生 Setup 的单项验证开始。[Profile Schema](schemas/profile.schema.json) · [开发与实板验收计划](docs/PLAN.md)
3. 将来取得适用签发、公开分发权并验收该板通道后，成品长名用 `<PREFIX>_v<OEM_BIOS_VER>_<PROFILE>_<YYYYMMDD[修订]>.CAP`。日期取构建机本地日期，同日再次构建依次加 `b`、`c`。附同 stem 的 `.sha256` 与 `README.md`。标签用 `<slug>/v<OEM_BIOS_VER>-<PROFILE>-<YYYYMMDD[修订]>`。板索引放 `boards/<slug>/builds/README.md`，经批准的二进制按板和版本进 GitHub Releases。[归档和权利政策](docs/REPO_RELEASE_POLICY.md)

## 刷写前须知

本仓的 `boards/`、`docs/`、`schemas/`、`scripts/` 存放审核后的文本、工具、静态元数据和配方。原厂 ZIP、CAP、完整解包树、完整 IFR、工具二进制和原始运行回执留在本地的 `bios_raw/`、`work/`、`tools/`。下载权、第三方软件许可、厂商签发、公开分发权及板端接受分别核对。目前具备公开审查条件的范围是有权发布的源码和证据索引。[发布政策](docs/REPO_RELEASE_POLICY.md)

原厂流程须按该板手册核对精确型号、适用版本、恢复介质和稳定供电，提前确认启动卷的恢复凭据。活动更新期间保持供电，出现拒绝或进度异常按厂商流程处理。能登录 BMC、能进 Setup、读到菜单项或离线公钥验签成功，各自只支持该项观察。通道依赖、换件、冷启、Clear CMOS、训练及恢复的试验和停止条件见红队报告。[更新与恢复通道](docs/FLASH_CHANNELS.json) · [14 个故障场景与发布门禁](docs/REDTEAM_REPORT.md)
