# 固件归档、发布与实板验收

截至 2026-12-08，九块主板均已通过 S11 静态复核。九个板档案的实板状态均为 `UNVERIFIED_ON_HW`，本批没有定制 CAP、成品摘要、实板签收或适用于整包的公开再分发授权。项目所有者审查后可先发布源码、配方、板级元数据、官方来源与基线摘要。定制镜像发布保持 **HOLD**。

## Git 或 Release 应放什么

九块主板各取一个版本，官方 ZIP 合计 140,439,675 字节（133.93 MiB），原版 CAP 合计 436,244,480 字节（416.04 MiB）。两者合计 549.97 MiB，尚未计入解包数据、历史版本或配置变体。体积取自各板 `board.yaml` 对应的本地原件。

| 位置 | 体积与获取方式 | 版权及防误刷处理 |
|---|---|---|
| GitHub Releases | 每个标签绑定一个 Git 提交。用户按板、版本和配置选择附件，一般克隆源码不下载这些附件。GitHub 文档列出的单附件上限为小于 2 GiB。 | 将来取得相应授权且本板通过实板验收后，首选每板每版本一个 Release。标题首列精确型号，附长文件名、摘要和说明。GitHub 自动提供的 Source code 压缩包只包含标签对应的源码树。 [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) |
| Git LFS | Git 记录指针，客户端另取对象。每次更新计入整份文件的存储量，下载计入仓库所有者的带宽用量。源码归档是否包含 LFS 对象由仓库设置决定。 | 本仓不启用固件 LFS。公开指针、对象下载和历史版本仍需处理授权，取到对象后仍须核对板型和摘要。 [Git LFS 原理](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage) · [Git LFS 用量](https://docs.github.com/en/billing/concepts/product-billing/git-lfs) |
| Git 目录直接存放 | 常规 Git 对大于 50 MiB 的单文件发出警告，GitHub 阻止大于 100 MiB 的文件。已入历史的固件会加重克隆及维护负担。 | `boards/<slug>/builds/README.md` 只放本板索引和验收状态。源码树排除 OEM 包、CAP、ROM、提取模块、整份 IFR、厂商可执行文件及缓存。按型号分目录仍需在选包时验明硬件身份。 [GitHub 仓库大文件限制](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github) |

ASUS 公开 EULA 第 1、2、3、6 节涉及适用产品的固件、个人非商业使用、备份、修改限制和权利归属，其中 FOSS 组件适用各自随附许可。发布人须查该型号和版本实际随附的条款，分别核对 ASUS、第三方组件以及项目自身内容。公开下载地址、购买主板、仓库公开或给项目源码加许可证，均不足以证明整包改作及再分发权。此处记录本项目采纳的发布条件，具体权利取决于适用的文件。 [ASUS 公开 EULA](https://livechat.asus.com/plugin/static/ASUS_EULA_20251023.pdf#page=2) · [GitHub 仓库授权说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

- 当前公开集限于有权发布的项目文本和工具、来源链接、板级事实、配方、输入摘要与审核结论。用户从该板官方支持页自行取原件。OEM ZIP、原版和改版 CAP、厂商工具、可重建 OEM 内容的差分或模块保持本地。工具自身的上游许可证和通知单独核对。
- 将来若要随 Release 提供成品，先把权利人、授权依据及版本、准许的修改和公开分发范围、第三方告知或源码义务记录到发布审查单。无法覆盖该资产或授权已失效时，维持配方发布。涉及个人信息或保密条款的授权原件只保存在授权档案，公开索引记录可披露的依据和结论。

## 版本、文件名与校验链

每个 Release 只对应一个 `board_slug`、一个 OEM 版本和一个 `PROFILE`。以 `boards/<slug>/board.yaml` 的精确型号、`prefix`、原版版本字符串为准，保留 `0603`、`0705` 的前导零。W790 两板同为 `2003`、W890 两板同为 `0603`。TRX50 WIFI 和 WIFI A 是不同 BIOS 分支。操作人须用 PCB 丝印上的完整型号、适用的 PCB 修订以及 BIOS 中的型号信息逐项核对。相同版本号、芯片组、插座或相似短名都不足以选包。

| 项目 | 约定 |
|---|---|
| 成品归档 | `<PREFIX>_v<OEM_BIOS_VER>_<PROFILE>_<YYYYMMDD[修订]>.CAP`。日期取构建机器当地日历。首版无后缀，同板、版本、配置、日期再次构建依次加 `b`、`c` 等。PROFILE 沿用现有 Schema，首字符为字母或数字，最多 48 个字符，只用 ASCII 字母、数字和连字符。 |
| 标签与索引 | `<slug>/v<OEM_BIOS_VER>-<PROFILE>-<YYYYMMDD[修订]>`。签收前复查本地构建索引、Git 标签及远端已有 Release。规划器只检查本地 `builds/`，给出的 `proposed_stem` 尚未预留。发现名称占用就分配新修订，同一标签保留当次提交和资产身份。 |
| 随件 | 同 stem 的 `.sha256` 与该版本的 `README.md`。`.sha256` 每行用 64 位小写十六进制、两个空格、精确的长文件名。只对实际生成和验过字节的成品填写输出摘要。将可公开的这两份文本放入本板 `builds/<stem>/`，成品 CAP 仅作为核准的 Release 附件。`builds/README.md` 登记标签、完整提交 ID、原版与成品摘要、实测硬件和恢复结论，并链接对应 Release。 |
| 说明页 | 列明完整型号及 PCB 修订、适用与排除范围、官方 URL 和日期、输入 ZIP/CAP 的字节数及 SHA-256、配置和改动摘要、工具锁文件及配方摘要、实际输出字节数及 SHA-256、获准使用的更新通道、签名审查、许可和实板证据。相近型号名称写全。出现误标或坏包时，撤回受影响资产，在板索引留下原标签、摘要、原因和修订指向。 |

发布时先确认已审查的配方提交并将标签指向它，随后在 Release 说明中填写这个完整提交 ID。Git 内的索引可在后续提交登记已存在的标签、提交 ID 与资产链接。

校验应能从官方支持页一直追溯到最终交到操作者手中的文件。

1. 选定完整型号、OEM 版本和正式/Beta 状态，查官方支持页及 HTTPS 下载地址。用实际下载 ZIP 的 SHA-256 对照 ASUS 发布值和 `baseline.zip_sha256`。本批 `vendor_sha256_object` 均为 `zip`。
2. 从该 ZIP 唯一的 CAP 成员读取字节，独立计算 CAP 摘要。它须与磁盘 CAP、`baseline.cap_sha256`、所选板的映射和 Profile 输入一致。按固定标签复现时使用 `fetch_asus.py --board <slug> --pinned`。默认下载入口会重新查询厂商目录，可能选到另一个版本。官网移动文件或任何一处摘要不一致时停止。
3. 将来生成成品时，登记输入双摘要、板型、Profile 和工具摘要、源码提交、输出长文件名/字节数/摘要和授权范围。重新构建并说明一致性结果。接收方从已核对的发布提交或签署清单获取预期摘要，再独立散列下载件和介质副本。`.sha256` 证明字节是否匹配。发布者身份、ASUS 签名信任以及实际通道是否接受须各自举证。
4. 只有具备本板本版本的签名或原厂支持通道依据、授权范围和相应实板记录，方可标记为可部署。首次发布配方时，成品摘要、通道实测和硬件结论中的未知值保留 `null` 或 `UNVERIFIED_ON_HW`。 [只读规划器](../scripts/plan_profile.py) · [基线验证器](../scripts/verify_baselines.py) · [开发计划](PLAN.md)

## FlashBack 重命名设计

现有九份板档案中，八份允许对锁定的原版 CAP 规划短名，一份因冲突暂停。现有 `scripts/plan_profile.py` 仅能给出归档长名。以下是后续短名工具的设计，第一版只面向本板 **原版 CAP**，默认只预演。后续获准的定制资产仍须有自己的输出摘要、通道依据及实板签收记录。

1. 显式输入精确 slug、完整型号、OEM 版本、已复核的 `board.yaml`、输入 CAP、目标介质身份及输出目录。预演列出完整型号、长名、预期短名、输入摘要、目标位置和准入结论。检查 `automatic_flashback_rename_allowed` 为真、`flashback_name` 符合该板记录、该版无未解决冲突。同时验证原版 ZIP/CAP 链及实际 CAP 字节。按这个版本复查官网、手册和包内 Renamer 证据，再让操作者与 PCB 丝印对照。
2. 预演通过后，未来的显式准备模式可向该板专用介质的根目录**复制**一个短名副本，保留原长名档案。目标卷必须与操作者选择的可移动介质一致，拒绝系统盘、重解析跳转、多块板的 CAP 混放及同名异摘要文件。写临时副本后重算摘要，再以禁止覆盖的方式就地改名，然后重读最终短名核对大小和 SHA-256。已有同名同摘要副本可直接复核。失败只清理本次创建的临时文件。准备模式止于文件校验。
3. 接受用例为已知准确型号及双摘要、单一目标和短名证据一致。拒绝用例包括邻近型号、过期版本、错 CAP、未知短名、来源冲突、路径越出目标卷、目标已有异摘要文件和重复运行时介质已更换。操作者仅在本板说明书指定的 USB 端口使用授权镜像，并按官方说明保持供电。 [ASUS USB BIOS FlashBack 指南](https://www.asus.com/global/support/faq/1038568/)

**Pro WS TRX50-SAGE WIFI A 0705 继续 HOLD。** 0705 官方发布说明写 `A5492.CAP`。原版 CAP 中供随包 Renamer 读取的两处记录（文件偏移 `0x1C01F55`、`0x1E01F55`）和 A 型号手册第 13 页的文件名表均为 `A5692.CAP`。手册第 60 页要求使用该表，前一版 0617 的发布说明也写 `A5692.CAP`。`flashback_name=null`，`automatic_flashback_rename_allowed=false`。厂商对 **A 型号 0705** 的冲突给出明确说明并重新审查前，不生成任何短名或 FlashBack 介质。普通 WIFI 1405 的 `A5497.CAP` 只属于普通版。A 版能进入 Setup 时，可按其手册核对 EZ Flash 与原版完整 CAP 的适用条件。本项目尚无该通道的实板签收。 [0705 发布页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-trx50-sage-wifi-a/helpdesk_bios?model2Name=Pro-WS-TRX50-SAGE-WIFI-A) · [A 型号手册，第 13、60、64 页](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI_A/E26245_Pro_WS_TRX50-SAGE_WIFI_A_EM_WEB.pdf) · [A 板档案](../boards/asus-pro-ws-trx50-sage-wifi-a/board.yaml)

## 开发与物理机验收顺序

| 阶段 | 实施与签收依据 |
|---|---|
| 1. 锁定输入和配方 | 复核九板 S11、双摘要、静态映射和 Profile dry-run。新 OEM 版建立独立基线，重做映射及通道核验。当前交付到达静态阶段。 |
| 2. 建立单板原厂对照 | 现场登记 PCB 修订、CPU、DIMM 料号/容量/槽位、供电、当前 BIOS 及 ME/PSP、EC/BMC 等适用版本，保存可恢复的用户设置及必要恢复密钥。对照板册核清恢复入口、允许的版本和指示灯。在该板的受支持通道上验证原厂流程，记录从启动至 Setup/OS 的时间、Q-Code 或 LED。 |
| 3. 验证一个配置 | 先在同一板、同一 CPU/DIMM 上，经 Setup 和厂商支持的配置途径验证一组最小设置。分别记录 Setup 回读、OS 可观察值、热重启、关机冷启动、断电后启动、内存重训和恢复默认。互相影响的菜单入口逐个测试。短名冲突、反回退、签名或恢复能力待定时停止相应测试。 |
| 4. 扩展板型与故障恢复 | 九板分别建记录，扩展受支持的 CPU 代际、DIMM 排布/容量、必要的 BMC 卡配置。记换件、Clear CMOS、载入默认、ASUS Profile 持久性以及 POST/训练异常后的恢复结果。断电测试只在关机并确认更新完成后实施。Intel 记录 BIOS 回退后 ME 的实际版本，AMD 记录 PSP/PSB 证据与 CPU 分支。反复训练或无可复现的官方恢复路径时退回原厂流程，必要时由 ASUS 服务处理。 |
| 5. 单板发布 | 在目标板上，按所声明的每一种更新和恢复通道分别签收。定制 CAP 另需授权且受支持的构建/签名途径、实际字节和同版实测。归档板型、配置、次数、预期/实际结果、错误与恢复记录、操作人及日期。只对经过验收的组合开放资产。其他板、版本或 CPU/DIMM 组合保留各自状态。 [开发计划](PLAN.md) |

可按同一配置连续三次冷启动、三次热重启制定首轮测试矩阵，先用原厂对照测得本板正常训练时长，再确定复测窗口。这里的次数是项目验收建议。出现 POST 失败、回读值偏离、持续重新训练、已知恢复路径失效或更新组件版本与记录冲突时，记下首次异常，暂停该组合的发布。

## Windows PowerShell 5.1 复核

从目标仓库内启动 Windows PowerShell 5.1（`powershell.exe -NoProfile`）。下列代码块依序共用此会话。`Review-Repository.ps1` 检查公开候选集、Git 状态和空白，可建立项目内临时目录及本地 Git 缓存排除项。暂存、提交和推送由所有者在下一节分别执行。新克隆先跑公开检查。只有拥有九板原件、私有清单和完整提取/IFR 证据的取证工作区才运行 `-LocalEvidence`。单独执行 `--pinned` 只能恢复该板原始 ZIP/CAP。 [PowerShell 复核脚本](../scripts/Review-Repository.ps1) · [固定基线下载器](../scripts/fetch_asus.py)

```powershell
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) {
    throw 'Open Windows PowerShell 5.1.'
}
function Assert-NativeExit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE)." }
}
$repo = git rev-parse --show-toplevel
Assert-NativeExit 'Locate repository'
Set-Location -LiteralPath $repo
$cache = Join-Path $repo '.tmp-codex'
$cachePaths = @{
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
foreach ($entry in $cachePaths.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($entry.Key, (Join-Path $cache $entry.Value), 'Process')
}
[void][IO.Directory]::CreateDirectory($env:TEMP)
$python = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
& $python --version
Assert-NativeExit 'Python version'
& .\scripts\Review-Repository.ps1 -Python $python
```

下面以 A 版为例复核身份、输入双摘要和只读规划。可以改成另一个已建档的精确 slug。PowerShell 5.1 默认的文件解码依赖系统代码页，因此显式指定 UTF-8。`Get-FileHash` 独立读取磁盘上的两个文件。Python 验证器还校验了 ZIP 中 CAP 成员的实际内容。

```powershell
$board = 'asus-pro-ws-trx50-sage-wifi-a'
$meta = Get-Content -LiteralPath "boards/$board/board.yaml" -Raw -Encoding UTF8 | ConvertFrom-Json
if ($meta.board_slug -cne $board) { throw 'Board metadata mismatch.' }
& $python -B scripts/fetch_asus.py --board $board --pinned
Assert-NativeExit 'Pinned ASUS pair'
& $python -B scripts/verify_baselines.py --board $board
Assert-NativeExit 'ZIP member verification'
$zipHash = (Get-FileHash -LiteralPath $meta.baseline.zip_path -Algorithm SHA256).Hash
$capHash = (Get-FileHash -LiteralPath $meta.baseline.cap_path -Algorithm SHA256).Hash
if ($meta.baseline.vendor_sha256_object -ine 'zip' -or
    $zipHash -ine $meta.baseline.vendor_sha256 -or $zipHash -ine $meta.baseline.zip_sha256 -or
    $capHash -ine $meta.baseline.cap_sha256) { throw 'OEM digest mismatch.' }
& $python -B scripts/plan_profile.py "boards/$board/profiles/template.json" --cap $meta.baseline.cap_path
Assert-NativeExit 'Read-only profile plan'
if ($board -ceq 'asus-pro-ws-trx50-sage-wifi-a' -and $meta.baseline.version -ceq '0705') {
    if ($null -ne $meta.flashback_name -or -not [object]::Equals($false, $meta.automatic_flashback_rename_allowed)) {
        throw '0705 FlashBack conflict must stay on hold.'
    }
}
```

在本项目完整取证工作区再执行以下一条命令。检查输出应为 `boards=9`、`verified_oem_pairs=9`、`local_evidence_checked=true`、`problems=[]`。单独的公开检查输出 `local_evidence_checked=false`。首次提交前文件仍未跟踪，因此还须逐一审查下一节的暂存内容。

```powershell
& .\scripts\Review-Repository.ps1 -Python $python -LocalEvidence
```

未来取得核准的 Release 成品时，在同一会话载入以下函数。由已审查的发布清单读取该板的精确长文件名和预期 SHA-256，再调用 `Test-ReleaseCap -CapPath <下载文件的路径> -ExpectedName <清单中的长名> -ExpectedSha256 <清单中的摘要>`。它核对同目录同 stem 的 `.sha256` 与下载件。本批没有供此函数验收的成品。

```powershell
function Test-ReleaseCap([string]$CapPath, [string]$ExpectedName, [string]$ExpectedSha256) {
    $file = Get-Item -LiteralPath $CapPath -ErrorAction Stop
    if ($file.PSIsContainer -or $file.Extension -cne '.CAP' -or $file.Name -cne $ExpectedName -or
        $ExpectedSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'Unexpected release identity.' }
    $sidecarPath = [IO.Path]::ChangeExtension($file.FullName, '.sha256')
    $lines = @(Get-Content -LiteralPath $sidecarPath -Encoding UTF8)
    if ($lines.Count -ne 1 -or $lines[0] -cne ($ExpectedSha256 + '  ' + $ExpectedName)) {
        throw 'Checksum sidecar mismatch.'
    }
    $hash = Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256
    if ($hash.Hash -ine $ExpectedSha256) { throw 'Release CAP digest mismatch.' }
    $hash
}
```

## Git 提交身份

每次提交均显式传入所有者的姓名及 GitHub noreply 邮箱。作者和提交者须相同，提交信息中不得添加任何 `Co-authored-by:` 行。新克隆可执行以下命令启用本仓库的身份检查。

```powershell
git config --local user.name SkyWalkerAMD
git config --local user.email 98302729+SkyWalkerAMD@users.noreply.github.com
git config --local user.useConfigOnly true
git config --local core.hooksPath scripts/hooks
```

提交钩子检查命令级身份设置、Git 实际解析的作者和提交者，以及提交信息。发布时复核整个 `main` 分支。

```powershell
git log main --format="%H | %an <%ae> | %cn <%ce> | %s"
git log main -i --extended-regexp --grep='^[[:space:]]*Co-authored-by[[:space:]]*:' --format=%H
```

第一条命令的每一行均应显示两次相同的所有者身份，第二条命令应无输出。

## 项目所有者手动首次提交与推送

2026-12-08 核查时，配置的唯一 origin 收发地址均指向目标公开仓库，`git ls-remote --refs` 未返回分支或标签，本地 `main` 尚无首个提交。以下是所有者完成复核后的**人工操作**，各段执行完先检查结果。若运行时远端已经有引用，应先审查远端历史和本地工作区的关系，再决定正常合并或快进。

**核对目的地和公开范围。** 先运行此段，并在推送前重复调用目的地检查函数。

```powershell
$expectedOrigin = 'https://github.com/SkyWalkerAMD/BIOS-Parametrorum-Praedefinitorum.git'
function Confirm-ReleaseDestination {
    $branch = git branch --show-current
    Assert-NativeExit 'Read branch'
    $fetchUrls = @(git remote get-url --all origin)
    Assert-NativeExit 'Read fetch destination'
    $pushUrls = @(git remote get-url --push --all origin)
    Assert-NativeExit 'Read push destination'
    if ($branch -cne 'main' -or $fetchUrls.Count -ne 1 -or $fetchUrls[0] -cne $expectedOrigin -or
        $pushUrls.Count -ne 1 -or $pushUrls[0] -cne $expectedOrigin) { throw 'Unexpected branch or origin.' }
    $refs = @(git ls-remote --refs origin)
    Assert-NativeExit 'Read remote refs'
    if ($refs.Count -ne 0) { throw 'Remote has refs. Review its existing history before the first push.' }
}
Confirm-ReleaseDestination
git status --short --branch --untracked-files=all
Assert-NativeExit 'Review visible files'
```

**暂存后逐项审查。** 以下 `git add` 只指定公开目录。确认 `bios_raw/`、`work/`、`tools/`、`.tmp-codex/`、固件、私有资料及凭据均未进入清单，并在 diff 中逐项确认发布文字、授权依据和所有变更。

```powershell
git add -- .gitattributes .gitignore README.md boards docs schemas scripts
Assert-NativeExit 'Stage reviewed public paths'
git diff --cached --check
Assert-NativeExit 'Staged whitespace'
git diff --cached --name-status
Assert-NativeExit 'Staged filenames'
git --no-pager diff --cached --stat
Assert-NativeExit 'Staged summary'
git --paginate diff --cached --
Assert-NativeExit 'Inspect staged content'
git diff --quiet --
Assert-NativeExit 'Check for unstaged changes'
$remaining = @(git ls-files --others --exclude-standard)
Assert-NativeExit 'Check untracked files'
if ($remaining.Count) { throw 'Review the remaining untracked files first.' }
& .\scripts\Review-Repository.ps1 -Python $python
```

**确认暂存内容后，由所有者提交。** 记录新提交 ID，确认 `git status` 显示工作区干净。

```powershell
git -c user.name=SkyWalkerAMD -c user.email=98302729+SkyWalkerAMD@users.noreply.github.com commit -m "Add reviewed ASUS BIOS baselines and release policy"
Assert-NativeExit 'Create initial commit'
$reviewedCommit = git rev-parse --verify HEAD
Assert-NativeExit 'Read committed object'
git --no-pager show --stat --oneline --no-renames $reviewedCommit
Assert-NativeExit 'Review committed files'
git status --short --branch
Assert-NativeExit 'Review final status'
```

**所有者决定公开后，只推送已审查的 main。** 以下最后一段核对将要推送的提交及 GitHub 返回的主分支提交。固件附件、标签及 Release 另按本政策办理。

```powershell
Confirm-ReleaseDestination
$localMain = git rev-parse --verify refs/heads/main
Assert-NativeExit 'Read local main'
$changes = @(git status --porcelain --untracked-files=all)
Assert-NativeExit 'Read worktree status'
if ($localMain -cne $reviewedCommit -or $changes.Count) { throw 'Reviewed state changed.' }
git push --no-follow-tags --set-upstream origin refs/heads/main:refs/heads/main
Assert-NativeExit 'Push reviewed main'
$remoteMain = @(git ls-remote --exit-code --refs origin refs/heads/main)
Assert-NativeExit 'Read published main'
if ($remoteMain.Count -ne 1 -or (($remoteMain[0] -split '\s+')[0] -cne $reviewedCommit)) {
    throw 'Remote main does not match the reviewed commit.'
}
$reviewedCommit
```
