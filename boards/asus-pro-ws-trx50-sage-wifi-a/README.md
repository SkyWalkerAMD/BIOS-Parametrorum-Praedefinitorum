# Pro WS TRX50-SAGE WIFI A

本档案固定华硕正式 BIOS **0705**（2026-10-28），平台为 AMD TRX50 / sTR5。WIFI A 与 WIFI 各有独立板号、CAP 和支持页。0705 的内嵌板号为 `Pro-WS-TRX50-SAGE-WIFI-A`。[华硕 BIOS 支持页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-trx50-sage-wifi-a/helpdesk_bios?model2Name=Pro-WS-TRX50-SAGE-WIFI-A)

## 本版 Wave 2 配方

固定 0705 原件长 33,558,528 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。原厂签名覆盖主 DXE 压缩容器、STP/SHP 两支 CBS 表单、六份标准默认记录的存储表示及出厂 NVRAM。实际 CPU 分支和板端 PSB 状态仍待核。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x0445`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2C36`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 7 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

板内 1–8 槽可从原厂表单复核，本版配置表单未列 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 106 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/E26933_AMD_TR5_Series_BIOS_manual_EM_V2_WEB.pdf#page=106)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道。A 型 0705 的短名冲突尚未解除，本地单份及 A/B 配对暂存均冻结。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 65 页](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI_A/E26245_Pro_WS_TRX50-SAGE_WIFI_A_EM_WEB.pdf#page=65) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

[完整映射](maps/verified.json)收录 1578 个有原字节依据的问题位置。同一问题可属于多个类别。合并包与各 CPU 分支的独立包分别保留模块散列，重复出现的菜单项不代表额外的物理硬件。

| 类别 | 问题位置 | 本版依据与边界 |
|---|---:|---|
| CPU 频率与功耗 | 415 | CPU Core Ratio、CCD 0–15 的 CCX0 倍频、Core 0–127 的 Boost 上限、BCLK、PBO 与 PPT/TDC/EDC。逐核固定倍频、BCLK 回调换算未知。 |
| CPU 电压与供电 | 472 | CPU Core0/1 有 Auto、Manual、Offset；ASUS 与 AOD 的 CO 分别保留。AMD SVI 与 Intel SVID/AC/DC Loadline 无已证实的等价映射。 |
| 内存频率与分频 | 20 | Auto、Manual、DOCP、EXPO、目标数据率、UCLK:MEMCLK、FCLK。EXPO/DOCP 有各自 SPD 可见条件；实机 DIMM 能力未知。 |
| 内存与 IMC 电压 | 107 | VDD、VDDQ、VPP、VSOC、VDDIO、VDDP 和 VDD_11_S3/MC 分开记录。PMIC 各项及字符串回调按来源区分。 |
| 内存时序 | 362 | tCL、tRCD/tRP、tRAS、tRC、tRFC1/2/sb、Refresh Interval 以及次级/三级参数；Command Rate 的静态题目和 1T/2T 编码待证。 |
| 缓存、网格与 Fabric | 34 | FCLK、DF 状态、SoC/Uncore、VDDG CCD/IOD。AMD Data Fabric 是本板对象；Intel Ring/Cache 和 Mesh 无对应项。 |
| VRM 与防掉压 | 54 | CPU Rail0/1 的 LLC 各有 Auto 与 Level 1–8。手动开关频率、相位与部分保护项可定位；CPU Current Capability 百分比及硬件跳闸点未知。 |
| VCCIN / FIVR | 0 | 本板为 AMD sTR5。已绑定表单未发现 Intel VCCIN、VCCIN_AUX 或 FIVR 字段。 |
| 平台功能 | 138 | SVM/IOMMU、Above 4G/Re-Size BAR/SR-IOV、PCIe 拆分与链路、SMT/C-States、Q-Fan、来电恢复、F1、串口、选配 IPMI、CSM/Secure Boot。 |

## STP、SHP 与 ASUS 菜单的单位

| 入口 | 字段和声明单位 | 手动条件与编码 |
|---|---|---|
| CBS STP | TDP/PPT 为 W，按十六进制显示 | AmdSetupSTP 的 TDP/PPT 控制分别在 0x1C0/0x1C5，Manual=1；两个 UINT32 值在 0x1C1/0x1C6。 |
| CBS SHP | TDP/PPT 为 mW，按十进制显示 | AmdSetupSHP 的控制在 0x413/0x418，Manual=1；两个 UINT32 值在 0x414/0x419。 |
| Ai Tweaker | PPT 用 W，TDC/EDC 用 A | PBO Manual=2。VDD1 的 TDC/EDC 有额外的 Q0x4E6 分支，详见问题及选项条件。 |
| AMD Overclocking STP / SHP | PPT 用 mW，TDC/EDC 用 mA；SHP 分 VDD0、VDD1 | 两支的 PBO Advanced=2、PBO Limits Manual=2。两处枚举使用各自的问题和 VarStore。 |

CBS 的 32 位 TDP/PPT 原始步进为 0。AOD 的 `AodSetupStp`、`AodSetupShp` 与 CBS 的 `AmdSetupSTP`、`AmdSetupSHP` 是分别声明的存储。映射中的 `power_limit_units` 给出每个功率/电流单位对应的源文件、帮助 token、模块偏移和条件行。

AOD VDDG 的 STP 全局 CCD/IOD 是 16 位 Numeric，范围 0–2047、标准默认 903，物理刻度未知。SHP 全局 CCD/IOD 是离散 OneOf，Auto=0，650–1650 mV 的 101 个明确选项分别编码。全板的 22 个表单包含 158 个 Tiano Label。对四份 AOD 表单复核时，IFRExtractor-RS 1.6.1 的 64 个 Label 显示值均存在高字节乘数错误。其中 32 个涉及 CO/VDDG，编号按小端原字节解码；动态分核、分 CCD 题号与偏移留空。

## 工厂模板与配置保存

6 个可解码的 StdDefaults 副本内容相同。原 CAP 直接可定位的一份在 0x1BE1090，包含 23 个子记录。22 个子记录与 IFR 的变量名、GUID 及长度三者相符，PlatformLang 未找到对应的三项匹配。Setup、OCMR、CBS STP、CBS SHP 的模板分别为 438、13906、1771、2438 字节。另一个 7 字节 Recovery Setup 具有不同 GUID。两个 AOD 变量缺少可匹配的工厂模板。

原生代码包含 AMITSE 对标准与制造默认值的读取、Setup 对 8 个 User Profile 槽的 Load/Save 分派，以及 PEI 对 OCMR 和 CBS 两支的读取。F5、Safe Boot、训练失败、掉电后重载、跨入口优先级和独立 MfgDefaults 块均留待验证。

## 更新通道与安全门禁

- 0705 发布说明写 A5492.CAP，包内改名工具按 CAP 的板号记录得到 A5692.CAP，A 型号手册也写 A5692.CAP。FlashBack 短名留空，自动重命名已禁用。
- AMI Aptio 胶囊头为 0x1000 字节，后接 32 MiB AMD 载荷。第一把内嵌公钥的 RSA-PSS/SHA-256 签名覆盖按布局表顺序拼接的 9 个片段（32,890,733 字节）及含终止记录的 504 字节布局表。第二把内嵌公钥的签名覆盖第一条证书记录，CAP 范围为 [0x20, 0x248)。两项均通过离线数学验签。
- 原 CAP 中 11 张相连的 AMD 目录通过 Fletcher-32 校验，18 个 APCB 引用的声明内容通过 sum8。PSB 启用状态、CPU 熔丝及启动时实际执行的硬件认证范围需读取真机证据。
- A 型手册列出 EZ Flash 和 CrashFree BIOS 3。ASUS 兼容表仅为本板的选配 IPMI 卡列出传感器监控，远程强制更新列为不支持。定制镜像发布保持 HOLD。

A 型号手册第 13 页列出短名，第 60 页说明 FlashBack，第 64–65 页说明 EZ Flash 与 CrashFree。[A 型号手册](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI_A/E26245_Pro_WS_TRX50-SAGE_WIFI_A_EM_WEB.pdf) · [IPMI 扩展卡兼容表](https://dlcdnets.asus.com/pub/ASUS/mb/Add-on_card/IPMI_EXPANSION_CARD/Compatible_Model_List.pdf)

华硕公布的 SHA-256 对应 ZIP，CAP 散列另行记录。独立 OEM 信任锚及签名密钥归属尚待确认，PSB 熔丝、更新通道对原版和修改版的接受性、冷启动及恢复效果均为 `UNVERIFIED_ON_HW`。[原厂 CAP 签名证据](../../docs/CAPSULE_SIGNATURES.json)

## 回放依据

映射中的 `navigation_and_expressions` 记录进入已选表单的 121 个静态 Ref、380 个在同一 FormSet 中找到声明的条件题号，以及两处分辨串口重定向标准默认的常量表达式。每条映射的条件、默认和选项都带证据行号，模块偏移从已解压 PE 起算。

用锁定工具从本板原版 CAP 重建 IFR 索引后，可运行 `python -B scripts/replay_maps.py --board asus-pro-ws-trx50-sage-wifi-a` 回放 1,578 个问题。

[板级元数据](board.yaml) · [空配置模板](profiles/template.json) · [产物索引](builds/README.md)
