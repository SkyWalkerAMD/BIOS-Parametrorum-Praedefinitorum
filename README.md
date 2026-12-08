# BIOS-Parametrorum-Praedefinitorum

本仓为九款 ASUS 主板建立 BIOS 参数配方。每项设置都绑定板型、原版、CAP 摘要和解压模块中的表单证据。可以从 ASUS 取回固定原件，复核选项、默认值和依赖，再用本板的只读配方生成审查报告。

**Wave 2 覆盖九份原版、18 份配方和 18 项功能选择。** 原件的 18 项嵌入公钥签名已复算。九板共有 10,192 个主映射问题，W890E 另有 5 个独立 FSP 问题。Phase C 按源码测试和发布卫生检查验收，公开范围为源码、配方及证据索引。定制 CAP 产出 0、修改后原厂镜像往返 0、实板试验 0。镜像放行仍为 `HOLD`，板端接收与恢复为 `UNVERIFIED_ON_HW`。[Wave 2 逐板结果](docs/WAVE2_RESULTS.json) · [第一轮编排摘要](docs/ORCHESTRATION_SUMMARY.json) · [红队报告](docs/REDTEAM_REPORT.md)

## 支持的主板

九板在能够进入 Setup 时，原厂常规更新通道均为 ASUS EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道。板端对定制 CAP 的接受情况未知。选包时核对完整丝印、修订、原版 ZIP 和 CAP。下表的短名仅对应所列版本的原厂介质。[九板基线及双摘要](docs/BASELINES.md) · [逐板更新与恢复通道](docs/FLASH_CHANNELS.json)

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

九份原件的 EFI `HeaderSize` 实读均为 **4,096 字节**，前 2,048 字节只覆盖一半。`CapsuleImageSize` 与各自的文件总长完全相等。W790 和 W890 的四份 CAP 各为 67,112,960 字节，另外五份各为 33,558,528 字节。核验比较完整头、整件长度、原厂固定摘要、结构及两项签名。[逐份 CAP 的长度与签名](docs/CAPSULE_SIGNATURES.json)

## 从一份干净源码复现

在非系统盘进入仓库根目录，使用 Windows x64、Windows PowerShell 5.1、Git 和 Python 3.10 或更高版本。本批取证使用 Python 3.12.14、UEFIExtract NE A77 与 IFRExtractor-RS v1.6.1。核心和 CLI 仅用 Python 标准库。完整开发测试另需 `pytest` 与 `jsonschema`，重建原件和提取树时才需从 ASUS 与工具的 GitHub Releases 下载。[工具锁](scripts/toolchain.lock.json)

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
if (-not (Get-Variable -Name python -ValueOnly -ErrorAction SilentlyContinue)) {
    $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
function Invoke-ProjectPython {
    & $python -B @args
    if ($LASTEXITCODE -ne 0) { throw "Python failed with exit code $LASTEXITCODE" }
}
Invoke-ProjectPython -c 'import sys; assert sys.version_info >= (3,10), sys.version'
& .\scripts\Review-Repository.ps1 -Python $python
if ($LASTEXITCODE -ne 0) { throw 'Repository review failed' }
Invoke-ProjectPython scripts/review_wave2.py
Invoke-ProjectPython scripts/check_map_links.py
```

源码复核可在没有 OEM 文件的克隆中完成。Wave 2 修复了 126 个 Markdown 参数行链接（113 个越界、13 个指向其他问题），另修复 5 个机读样例锚点。检查器按目标问题身份核对参数矩阵与计划中的 605 个行链接，以及 31 个样例。要运行开发测试，可在同一会话将测试依赖安装至项目缓存，已有依赖时可跳过安装。[参数目录](schemas/parameter_catalog.yaml) · [锚点检查器](scripts/check_map_links.py)

```powershell
$qaLibs = Join-Path $cache 'qa-libs'
Invoke-ProjectPython -m pip install --disable-pip-version-check --target $qaLibs pytest jsonschema
$env:PYTHONPATH = $qaLibs
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
Invoke-ProjectPython -m pytest tests -q --override-ini=cache_dir=.tmp-codex/pytest-cache --junitxml=.tmp-codex/source-tests.xml
```

需要本地 OEM 证据时，以下函数按 `board.yaml` 固定的 HTTPS 下载地址和双摘要恢复原件，再提取、回放和规划。未带 `--pinned` 的下载器选择查询时的正式版，新版本需另建取证基线。

```powershell
Invoke-ProjectPython scripts/prepare_tools.py --install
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
if ($LASTEXITCODE -ne 0) { throw 'Local repository review failed' }
Invoke-ProjectPython scripts/review_wave2.py --local-evidence
$env:BIOS_PATCHER_LOCAL_EVIDENCE = '1'
$env:BIOS_TEST_LOCAL_OEM = '1'
Invoke-ProjectPython -m pytest tests -q --override-ini=cache_dir=.tmp-codex/pytest-cache --junitxml=.tmp-codex/oem-tests.xml
```

**已有完整取证工作区**可直接从上述第一个代码块设置解释器和缓存，然后运行 `& .\scripts\Review-Repository.ps1 -Python $python -LocalEvidence`。期望 `boards=9`、`verified_oem_pairs=9`、`label_audit_boards=9`、`verified_embedded_signatures=18`、`problems=[]`。仅有干净源码时，公开检查的 `local_evidence_checked=false`。逐板重建能回放公开结论，原始调度回执和各角色独立取证另存于原工作区。所有者亲自暂存、审查及推送的 PowerShell 5.1 清单见发布政策。[PowerShell 检查器](scripts/Review-Repository.ps1) · [所有者复核和推送清单](docs/REPO_RELEASE_POLICY.md)

## 用固定原件审查一份配方

九块板的 `poc-safe-func.yaml` 均选了两个原生 OneOf 选项。`Wait For 'F1' If Error → Disabled` 可能让原本需人工确认的 POST 错误直接继续。`Restore AC Power Loss → Power On` 可能使主机在来电时无人值守开机。两者在这九版中各自编码为 0。定位器从固定 Setup 模块的原始 HII Forms 和关联英文字符串包读取问题与选项，文本渲染行供查阅。`oc-template.yaml` 的九类均关闭，只有可复核的 OEM 默认值才列为示例。启用高风险 OC 项需同时给出 `--allow-unsafe-oc-defaults` 和非空 `--risk-statement`，其作用限于离线审查。[九板逐题结果](docs/WAVE2_RESULTS.json) · [v2 配方结构](schemas/wave2-profile.schema.json)

以下使用 HERO 3301 的固定原件及重新提取的 IFR 索引和模块。计划按公开的逐板保护分类复核，原工作区保留的边界回执可供交叉核对。`--write` 生成私有 JSON 审查计划，`--check` 重算并比较。`verify_local_cap.py` 可核对另存的文件，返回 0 表示与原件逐字节相同，1 表示有差异，2 表示检查未完成。可加 `--profile` 在原件上重读两项选项。`build_bios.py` 核对配方和原件后，本轮九板均返回 `NO_AUTHORIZED_BUILD`（退出码 3）。其报告内 `changed_ffs`、`changed_bytes`、`output_sha256` 均为 `null`。该命令退出码 2 表示输入、证据或报告失败。[公开逐板分类](docs/WAVE2_RESULTS.json) · [计划生成与复核](scripts/review_patch_plan.py) · [本地 CAP 检查](scripts/verify_local_cap.py) · [构建请求与差异报告](scripts/build_bios.py)

```powershell
$board = 'asus-rog-maximus-z790-hero'
$identity = Get-Content -Raw -Encoding UTF8 -LiteralPath "boards/$board/board.yaml" | ConvertFrom-Json
$cap = (Resolve-Path -LiteralPath $identity.baseline.cap_path).Path
Invoke-ProjectPython scripts/review_patch_plan.py --board $board --write
Invoke-ProjectPython scripts/review_patch_plan.py --board $board --check
Invoke-ProjectPython scripts/verify_local_cap.py --board $board --cap $cap
& $python -B scripts/build_bios.py --board $board --profile "boards/$board/profiles/poc-safe-func.yaml" --base-cap $cap --out-dir out
if ($LASTEXITCODE -ne 3) { throw "Expected the reviewed build refusal (3), got $LASTEXITCODE" }
```

`work/<slug>/reports/W2_patch_plan.json` 保存只读审查计划。原件与提取树齐备后，`--board all --write` 可生成九份，`--board all --check` 可逐份核对。`out/<slug>/diff_report.json` 保存构建请求的结果，重复运行会另建报告目录。原件完整性已复算，合成夹具也可回读指定默认类的改动。本轮真实改版回读为 0，实板值与掉电恢复待验。[设计与覆盖范围](docs/PLAN.md) · [合成夹具](tests/test_fixture_defaults.py)

## 在本地准备原厂 FlashBack 文件与恢复备份

同一板的两个输入都须是该版固定的 ASUS 原件。每个校验文件的一行是小写 SHA-256、两个空格、输入的实际文件名。下例用已核验的磁盘 CAP 作目标，另从固定的原厂 ZIP 取回恢复备份。工具将目标存为 `A/<官方短名>`、恢复备份存为 `B/<官方短名>`。`manifest.json` 记录每份文件的总长、摘要、完整头摘要与两项嵌入签名结果。相同请求再次运行会复查现有文件。清单中的两份 FAT32/MBR 介质为后续现场计划，本命令仅准备本地文件。TRX50 WIFI A 0705 的暂存请求在访问输入前拒绝。[原件暂存器](scripts/stage_flashback.py) · [ASUS FlashBack 指南](https://www.asus.com/support/faq/1038568/)

```powershell
$sessionPath = Join-Path (Join-Path $root 'out') ([Guid]::NewGuid().ToString('N'))
$copies = Join-Path $sessionPath 'inputs'
[void][IO.Directory]::CreateDirectory($copies)
$backup = Join-Path $copies ([IO.Path]::GetFileName($cap))
Invoke-ProjectPython scripts/verify_baselines.py --board $board
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $identity.baseline.zip_path).Path)
try {
    $caps = @($zip.Entries | Where-Object { $_.Name -like '*.CAP' })
    if ($caps.Count -ne 1 -or $caps[0].Name -cne [IO.Path]::GetFileName($cap)) { throw 'Unexpected ZIP member' }
    [IO.Compression.ZipFileExtensions]::ExtractToFile($caps[0], $backup)
} finally {
    $zip.Dispose()
}
$targetHashFile = Join-Path $copies 'target.sha256'
$backupHashFile = Join-Path $copies 'recovery.sha256'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$digest = $identity.baseline.cap_sha256
[IO.File]::WriteAllText($targetHashFile, $digest + '  ' + [IO.Path]::GetFileName($cap), $utf8)
[IO.File]::WriteAllText($backupHashFile, $digest + '  ' + [IO.Path]::GetFileName($backup), $utf8)
$stage = Join-Path $sessionPath 'stage'
Invoke-ProjectPython scripts/stage_flashback.py --board $board --cap $cap --sha256 $targetHashFile --recovery-cap $backup --recovery-sha256 $backupHashFile --out-dir $stage
```

本轮有 8 款完成本地 A/B 暂存及重复核验，共核对 16 份与各自原版逐字节相同的 CAP，合计 805,371,904 字节。TRX50 WIFI A 0705 返回短名冲突。结果索引列出各板只读计划和配对报告的 SHA-256，以及原件比较的结果。[九板结果与私有报告指纹](docs/WAVE2_RESULTS.json)

## 查参数、准备试验与归档

1. 从九大类参数矩阵查具体型号及细项。每个问题区分原件声明、菜单和选项的可达条件、运行效果。`缺证` 和 `不适用` 分别保留。再到 `boards/<slug>/maps/verified.json` 查看英文证据行、模块摘要、FormSet、VarStore、条件和回调。W890E 的 5 个 FSP 问题在其单独清单，只供补充核验。[参数矩阵](docs/PARAMETER_MATRIX.md) · [机读参数目录](schemas/parameter_catalog.yaml)
2. 同板 `profiles/template.json` 默认无设置。规划器只为当前 CAP 定位并检查已核定类型、编码范围、枚举和重叠。每个有值的结果保留 `HOLD_FOR_REVIEW`、证据坐标、选项与条件。首轮实物工作从该板 OEM 保守基线、独立恢复与原生 Setup 的单项验证开始。[Profile Schema](schemas/profile.schema.json) · [开发与实板验收计划](docs/PLAN.md)
3. 将来取得适用签发、公开分发权并验收该板通道后，成品长名用 `<PREFIX>_v<OEM_BIOS_VER>_<PROFILE>_<YYYYMMDD[修订]>.CAP`。日期取构建机本地日期，同日再次构建依次加 `b`、`c`。附同 stem 的 `.sha256` 与 `README.md`。标签用 `<slug>/v<OEM_BIOS_VER>-<PROFILE>-<YYYYMMDD[修订]>`。板索引放 `boards/<slug>/builds/README.md`，经批准的二进制按板和版本进 GitHub Releases。[归档和权利政策](docs/REPO_RELEASE_POLICY.md)

## 刷写前须知

本仓的 `boards/`、`docs/`、`schemas/`、`scripts/` 存放审核后的文本、工具、静态元数据和配方。原厂 ZIP、CAP、完整解包树、完整 IFR、工具二进制和原始运行回执留在本地的 `bios_raw/`、`work/`、`tools/`。下载权、第三方软件许可、厂商签发、公开分发权及板端接受分别核对。目前具备公开审查条件的范围是有权发布的源码和证据索引。[发布政策](docs/REPO_RELEASE_POLICY.md)

原厂流程须按该板手册核对精确型号、适用版本、恢复介质和稳定供电，提前确认启动卷的恢复凭据。更新和恢复期间保持供电，遇到拒绝按厂商流程处理。CrashFree 需要板上恢复代码仍能运行，W790E 与 W790-ACE 的手册说明自动恢复后复位，其余七款进入 EZ Flash。设置恢复、镜像恢复、ME/EC/BMC 状态和冷启动分别验收，本轮实物恢复次数为 0。[更新与恢复通道](docs/FLASH_CHANNELS.json) · [14 个故障场景](docs/REDTEAM_REPORT.md) · [ASUS EZ Flash](https://www.asus.com/support/faq/1054166/) · [ASUS EZ Flash 3](https://www.asus.com/support/faq/1012815/)
