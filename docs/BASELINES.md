# 九款主板的原厂 BIOS 基线

2026-12-08 取证截面，九个型号各有一套 ASUS 正式版，`is_beta=false`。八个首批型号之外，Pro WS TRX50-SAGE WIFI A 有自己的产品页、下载包、胶囊内型号记录和版本序列，按第九款独立建档。每行的 `board.yaml` 保留厂商原始日期、直链、原件相对路径、摘要、FlashBack 判断和实机状态。所列通道是本版未改动原件的厂商流程，九板通道现场接收均为 `UNVERIFIED_ON_HW`。[通道与厂商手册索引](FLASH_CHANNELS.json)

## 型号、目录与通道

“主通道”适用于已经可以进入 Setup 的机器。版本保留前导零。归档使用前缀及长文件名，USB BIOS FlashBack 的短名只在使用该板对应恢复介质时生效。

| 官方精确型号 | boards/ 下的目录 | 产物前缀 | 芯片组 / 插座 | 正式版 · 发布日期 | FlashBack 短名 | 主通道 |
| --- | --- | --- | --- | --- | --- | --- |
| ROG MAXIMUS Z790 HERO | [asus-rog-maximus-z790-hero](../boards/asus-rog-maximus-z790-hero/board.yaml) | `ASUS-Z790-HERO` | Intel Z790 / LGA1700 | `3301` · 2026-11-06 | `MZ790H.CAP` | EZ Flash |
| ProArt Z790-CREATOR WIFI | [asus-proart-z790-creator-wifi](../boards/asus-proart-z790-creator-wifi/board.yaml) | `ASUS-Z790-CREATOR` | Intel Z790 / LGA1700 | `3301` · 2026-11-04 | `PAZ790CW.CAP` | EZ Flash |
| Pro WS W790E-SAGE SE | [asus-pro-ws-w790e-sage-se](../boards/asus-pro-ws-w790e-sage-se/board.yaml) | `ASUS-W790E-SAGE-SE` | Intel W790 / LGA4677 | `2003` · 2026-08-10 | `PWW790SG.CAP` | EZ Flash |
| Pro WS W790-ACE | [asus-pro-ws-w790-ace](../boards/asus-pro-ws-w790-ace/board.yaml) | `ASUS-W790-ACE` | Intel W790 / LGA4677 | `2003` · 2026-08-12 | `PWW790A.CAP` | EZ Flash |
| Pro WS W890E-SAGE SE | [asus-pro-ws-w890e-sage-se](../boards/asus-pro-ws-w890e-sage-se/board.yaml) | `ASUS-W890E-SAGE-SE` | Intel W890 / LGA4710-2 | `0603` · 2026-08-21 | `A5709.CAP` | EZ Flash |
| Pro WS W890-SAGE | [asus-pro-ws-w890-sage](../boards/asus-pro-ws-w890-sage/board.yaml) | `ASUS-W890-SAGE` | Intel W890 / LGA4710-2 | `0603` · 2026-08-21 | `A5710.CAP` | EZ Flash |
| Pro WS WRX90E-SAGE SE | [asus-pro-ws-wrx90e-sage-se](../boards/asus-pro-ws-wrx90e-sage-se/board.yaml) | `ASUS-WRX90E-SAGE-SE` | AMD WRX90 / sTR5 | `1405` · 2026-10-28 | `A5496.CAP` | EZ Flash |
| Pro WS TRX50-SAGE WIFI | [asus-pro-ws-trx50-sage-wifi](../boards/asus-pro-ws-trx50-sage-wifi/board.yaml) | `ASUS-TRX50-SAGE-WIFI` | AMD TRX50 / sTR5 | `1405` · 2026-10-28 | `A5497.CAP` | EZ Flash |
| Pro WS TRX50-SAGE WIFI A | [asus-pro-ws-trx50-sage-wifi-a](../boards/asus-pro-ws-trx50-sage-wifi-a/board.yaml) | `ASUS-TRX50-SAGE-WIFI-A` | AMD TRX50 / sTR5 | `0705` · 2026-10-28 | `null`，暂停 | EZ Flash |

## ZIP 与 CAP 的 SHA-256

ASUS 发布行给出整个 ZIP 的 SHA-256。取证同时读取磁盘 CAP 与该 ZIP 的唯一 CAP 成员。全批 ZIP 合计 140,439,675 字节，CAP 合计 436,244,480 字节。逐行比较完整 64 位摘要，型号、版本、任一摘要或包内 CAP 身份不符即停止。[固定版本下载器](../scripts/fetch_asus.py) · [独立双摘要复核器](../scripts/verify_baselines.py)

| 型号及版本 | 原厂 ZIP SHA-256 | 包内原厂 CAP SHA-256 | 官方来源 |
| --- | --- | --- | --- |
| ROG MAXIMUS Z790 HERO · `3301` | `f02719e079535224e9c2589a76ee827a26efe49e83a1990c61307e1ae667ff3f` | `c93788ae4d460be219ba8d2c3fd13b39ac997252c3d2fb7ffbc3b96b656f6f96` | [ASUS 公告](https://rog.asus.com/motherboards/rog-maximus/rog-maximus-z790-hero-model/helpdesk_bios/) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/ROG-MAXIMUS-Z790-HERO-ASUS-3301.zip?model=ROG%20MAXIMUS%20Z790%20HERO) |
| ProArt Z790-CREATOR WIFI · `3301` | `eb3409b96a2113417497dd52b3fa17cdf9c6265b03755b16b66d0306066873ae` | `c11780ee2af92c46358371f42f8ba4cf0542cd0ad135743c9eac7af4be5e1e43` | [ASUS 公告](https://www.asus.com/motherboards-components/motherboards/proart/proart-z790-creator-wifi/helpdesk_bios/?model2Name=ProArt-Z790-CREATOR-WIFI) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/ProArt-Z790-CREATOR-WIFI-ASUS-3301.zip?model=ProArt%20Z790-CREATOR%20WIFI) |
| Pro WS W790E-SAGE SE · `2003` | `d093fb2a045633eb7285a45606ea1548d9250982e266f7480193296ed8231845` | `a3af82847942227c11755db9ff5087cc4ef0f072ccfe421f1ed05d77446b5cc4` | [ASUS 公告](https://www.asus.com/supportonly/pro%20ws%20w790e-sage%20se/helpdesk_bios/) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-W790E-SAGE-SE-ASUS-2003.zip?model=Pro%20WS%20W790E-SAGE%20SE) |
| Pro WS W790-ACE · `2003` | `4ca36875d8c37310fe4e6eaddfd59e2433d3c2dbaf1d9551d3ade59f4a1ee47d` | `e9798691e66903f9106b04f2ac1d7da329776442cbc703571a4200f4a3ab9c8c` | [ASUS 公告](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w790-ace/helpdesk_bios?model2Name=Pro-WS-W790-ACE) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-W790-ACE-ASUS-2003.zip?model=Pro%20WS%20W790-ACE) |
| Pro WS W890E-SAGE SE · `0603` | `5bad35967954afb2f10123828e3698c1f36b413b21ce127f15778ed424997df8` | `c7b12934cd0904a9cd4cfca53f656931bd5164e3bc30b99b043c2c2cb39a92d1` | [ASUS 公告](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890e-sage-se/helpdesk_bios?model2Name=Pro-WS-W890E-SAGE-SE) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-W890E-SAGE-SE-ASUS-0603.ZIP) |
| Pro WS W890-SAGE · `0603` | `4a09919476a7bc8502dc49602751814b986a53697a15a60dfd1581ead5c0c346` | `405a62348e8cba330254e9fd2f4130224a0ce34287859e0014894816b5c6572e` | [ASUS 公告](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890-sage/helpdesk_bios?model2Name=Pro-WS-W890-SAGE) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-W890-SAGE-ASUS-0603.ZIP) |
| Pro WS WRX90E-SAGE SE · `1405` | `0514289740a8f0acbced89bb574c86b1a392b1b118784ca97b3c7b511cfa77da` | `79bc86dfae16f33be8184dd09325d3372c4209e217ae04c30bc1204f0cc9f5db` | [ASUS 公告](https://www.asus.com/uk/motherboards-components/motherboards/workstation/pro-ws-wrx90e-sage-se/helpdesk_bios?model2Name=Pro-WS-WRX90E-SAGE-SE) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-WRX90E-SAGE-SE-ASUS-1405.zip?model=Pro%20WS%20WRX90E-SAGE%20SE) |
| Pro WS TRX50-SAGE WIFI · `1405` | `b3d5b1d89b532dbc05801b74f56d7c93c9607354d797c53030c754870869b6e0` | `c290bbf72f26453459159fb78f58c1c848c4cf3e54628ce757a3f05b9c56c932` | [ASUS 公告](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-trx50-sage-wifi/helpdesk_bios?model2Name=Pro-WS-TRX50-SAGE-WIFI) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-TRX50-SAGE-WIFI-ASUS-1405.zip) |
| Pro WS TRX50-SAGE WIFI A · `0705` | `2cf78c846af6fa9b67edb928d8d14770428acdaf24ee1b4a0d0599044bedb833` | `43b27263ad8a07aeed6a8285f7ddf40e33e51ecef45c5676db1f14d60a94019b` | [ASUS 公告](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-trx50-sage-wifi-a/helpdesk_bios?model2Name=Pro-WS-TRX50-SAGE-WIFI-A) · [原厂 ZIP](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/Pro-WS-TRX50-SAGE-WIFI-A-ASUS-0705.zip?model=Pro%20WS%20TRX50-SAGE%20WIFI%20A) |

## 型号相近时如何判定

- **TRX50 WIFI A 0705**。发布说明写 `A5492.CAP`。A 型手册 PDF 第 13 页、该 CAP 两处板号记录和包内 BIOSRenamer 的取名依据指向 `A5692.CAP`。非 A 版 1405 有自己的 `A5497.CAP`。本板 `flashback_name=null`、`automatic_flashback_rename_allowed=false`。先由 ASUS 针对 A 版 0705 书面澄清，再对该板单独复核。仍可依 A 型号手册审查 EZ Flash。CrashFree 3 要求主机恢复代码能运行，`ASUS.CAP` 是该恢复通道的别名。更新或恢复是否完成须留实机记录。[0705 公告](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-trx50-sage-wifi-a/helpdesk_bios?model2Name=Pro-WS-TRX50-SAGE-WIFI-A) · [A 型号手册](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI_A/E26245_Pro_WS_TRX50-SAGE_WIFI_A_EM_WEB.pdf)
- **两款 W890 0603**。完整型号、USB 短名、CAP 和签名载荷摘要分别不同。两板第二条签名认证的第一把嵌入公钥模数相同。型号和单板存储布局始终独立。两款 0507 公告曾说明 EZ Flash 选整 ZIP 可更新 ME，FlashBack 不自动更新 ME，准备 0603 介质应以本版自己的说明为准。[W890E 板档](../boards/asus-pro-ws-w890e-sage-se/board.yaml) · [W890 板档](../boards/asus-pro-ws-w890-sage/board.yaml) · [逐板签名证据](CAPSULE_SIGNATURES.json)
- **相同版本号**。HERO 与 Creator 均为 3301，W790E 与 ACE 均为 2003，WRX90E 与非 A TRX50 均为 1405。现场先登记 PCB 丝印、修订和 Setup 身份，再查本板 ZIP、CAP 与可用通道。八个核定短名反映原件证据，发布档案始终按本板长名索引。[发布与命名规范](REPO_RELEASE_POLICY.md)
