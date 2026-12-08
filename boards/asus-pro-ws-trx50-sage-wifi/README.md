# Pro WS TRX50-SAGE WIFI

非 A 版，原厂正式 BIOS **1405**（2026-10-28），芯片组 AMD TRX50，插槽 sTR5。华硕另行提供 WIFI A 的 0705。两个型号有不同的 CAP 摘要和支持记录。[非 A 版官方下载页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-trx50-sage-wifi/helpdesk_bios?model2Name=Pro-WS-TRX50-SAGE-WIFI)

本版共复核 **1,413 个问题位置**，来自 9 组表单与英文字符串配对、8 个模块。1,146 个位置出自静态 HII 包表，267 个 AOD 位置由 PE 中的注册调用关联。STP 和 SHP 在合并模块与独立模块之间各有一套逐字节相同的表单和英文包，因此物理位置数包含副本。[已核映射与包摘要](maps/verified.json)

## 本版 Wave 2 配方

固定 1405 原件长 33,558,528 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。主 DXE 压缩容器、CBS 表单与出厂 NVAR 卷有原厂签名覆盖证据。板上 PSB 熔丝、CPU 绑定和实际默认值优先级仍待核。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x0441`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2C36`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 8 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

板内 1–8 槽可从原厂表单复核，本版配置表单未列 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 106 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/E26933_AMD_TR5_Series_BIOS_manual_EM_V2_WEB.pdf#page=106)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `A5497.CAP`。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 51 页](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI/E23017_Pro_WS_TRX50-SAGE_WIFI_EM_V2_WEB.pdf#page=51) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

| 项目 | 问题位置数 | 本版证据及适用条件 |
|---|---:|---|
| CPU 频率与功耗 | 411 | ASUS 全局 Ratio、16 个 CCD/CCX 倍频槽及 128 个每核 Boost 上限可定位。BCLK1/BCLK2 的文本回调到隐藏数值的倍率未知。CBS STP 将 PPT/TDP 标为 W，CBS SHP 标为 mW。ASUS PBO 帮助采用 W/A，AOD 两支为 mW/mA，SHP 电流再分 VDD0/1。 |
| CPU 电压与供电 | 434 | ASUS 两路 Core Voltage 为 Auto/Manual/Offset。AOD VDDCR_CPU0/1 数值为 0–2500 mV、步进 5 mV。AOD 两支全核 CO 幅度 0–50、Step=0，ASUS 全核、每核和 CCD 幅度 0–60。CO 整数到毫伏的换算未知。 |
| 内存频率与分频 | 20 | ASUS Ai Overclock Tuner 含 Auto/Manual/DOCP/EXPO，后两项受内存配置能力控制。ASUS 内存档位标签为 MHz，AOD Memory Target Speed 标为 MT/s。CBS STP 为 Numeric，SHP 为 OneOf。UCLK、FCLK 均按入口保留原始枚举。 |
| 内存及 IMC 电压 | 105 | ASUS 支持同步或逐 PMIC 的 VDD/VDDQ/VPP，八组表单槽与实际四条 DIMM 插槽的对应关系待测。AOD VDD 与 VDDQ 为 800–1430 mV、步进 10。VPP 数值上界 2130 mV，帮助另记 2135 mV。SoC 的 LN2 两组上界为 1300/2500 mV，步进 5。 |
| 内存时序 | 268 | CBS 的 Tcl 范围 22–64、Step=0，帮助写步进 2。AOD 的 Tcl 范围 22–62、Step=2。AOD STP 的 Trcd 共用一项、Step=0，SHP 分成读/写、Step=2。SPD 与 Non-SPD 入口和每项 Ctrl 分别门控。自由 Refresh Interval 的单位以及 1T/2T 命令率映射未知。 |
| Fabric 与 SoC | 32 | 2000 MHz FCLK 在 ASUS 的编码为 2000、Auto=0。CBS STP 的编码为 48、Auto=255。AOD STP/SHP 编码为 2000、Auto=65535。VDDG 和 SoC 保留各自控件。实测时钟、电压及逐 CCD 动态字段待证。 |
| VRM 与防掉压 | 66 | CPU Rail0/1 各有 Level 1–8 的 LLC。各自的 Segment2 控制另有 1–1023 A 门槛。固定开关频率 300–1000 kHz，步进 50。LLC 的毫欧值、实际相数、OCP/OTP 物理触发阈值均待证。 |
| VCCIN / FIVR | 0 | 此 AMD TRX50 版本在已绑定英文表单内没有确证的 Intel VCCIN、VCCIN_AUX 或 FIVR 控件。VDDCR_CPU、SoC、VDDIO 以各自的 AMD 名称和证据记录。 |
| 平台功能 | 118 | 含 SVM/IOMMU、SMT、PCIe 拆分/速率、Above 4G、Resize BAR、SR-IOV、Q-Fan、来电恢复、F1、串口与可选 IPMI 卡、CSM 和 Secure Boot 选项。Above 4G 的外层 SuppressIf 恒真。PCIEX16(G4) 的 GEN5 选项同样被隐藏。 |

同一问题可以属于多个类别。映射中包含原始操作码、FormSet、VarStore、问题级条件和选项级条件，行号对应指定散列的英文导出。`selector_raw` 保存原始 VarStoreInfo。回调 String 同时保留字符长度。`documented_ui_unit` 的依据见对应行，单位为 null 的条目尚无可复核的物理量。每个类别的 PE 偏移和样本见[板级元数据](board.yaml)。

## 同名设置的编码差异

| 项目 | ASUS Ai Tweaker | AMD CBS STP | AMD CBS SHP | AMD Overclocking STP / SHP |
|---|---|---|---|---|
| PPT | 帮助标 W，String 回调与隐藏 Numeric 分开 | 32 位 Numeric，W | 32 位 Numeric，mW，十进制 | 两支均为 mW，须 PBO Advanced=2 且 PBO Limits Manual=2 |
| FCLK 2000 MHz | 32 位值 2000，Auto=0 | 8 位索引 48，Auto=255 | 已绑定 CBS 表单中未核实此枚举 | 两支均为 16 位值 2000，Auto=65535 |
| Memory Target Speed | 32 位枚举，非自动数值的标签为 MHz | 16 位 Numeric，原码 1000–6000，帮助仅列七个档 | 16 位枚举，DDR3600–DDR6400，间隔 400 MT/s | 两支均为 16 位，47 个非自动档位，帮助标 MT/s |
| CPU Core Curve Optimizer | 静态表单包含全核、Core 0–127 和 CCD 0–15 | — | — | 全核幅度原码 0–50。每核、逐 CCD 动态问题坐标未知 |

AOD 的通用 GUID Label 在本版 IFRExtractor-RS 文字导出中有错显。按原始 GUID 操作码尾部的 16 位小端值复核，两支的每核 CO 标签为 `0x211D / 0x211E`，逐 CCD CO 为 `0x2127 / 0x2128`，逐 CCD VDDG 为 `0x2121 / 0x2122`。各对 Label 紧邻，静态区间内没有独立 Question。两份 PE 坐标、原始字节和门控见[板级元数据](board.yaml)。

## 出厂默认、回调和 Profile

六份 `StdDefaults` NVAR 的原始记录相同，每份 20,214 字节、含 24 项子变量。`PlatformLang` 的 IFR 声明为 2 字节，NVAR 载荷是 `en-US` 及结尾 NUL，共 6 字节。Setup、OCMR、CBS STP、CBS SHP 的出厂载荷分别为 439、13,271、1,771、2,438 字节。IFR 有 Standard 和 Manufacturing 两类默认，AMITSE 代码分别请求两个名称，独立 `MfgDefaults` NVAR 未定位。

以 Memory Context Restore 为例，三个 VarStore 的字节偏移分别为 ASUS OCMR `0x5FE`、CBS STP `0x122`、CBS SHP `0x226`。ASUS 问题设置回调标志。回调的实际取值、初始化优先级、各入口冲突时的最终值与冷启动持久性均未知。User OC Profile 有 1–8 槽及 19 条候选变量描述。槽区完整格式、校验算法、实机导入导出与失败恢复的写入范围均待验证。

## 原厂更新与安全

- 华硕手册将 UEFI EZ Flash 列为本型号的原厂更新路径。USB FlashBack 的本板短名为 **A5497.CAP**，专用后置端口见 §2.7。CrashFree BIOS 3 的恢复流程依赖板上固件进入 EZ Flash。[板型和短名](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI/E23017_Pro_WS_TRX50-SAGE_WIFI_EM_V2_WEB.pdf#page=11) · [FlashBack](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI/E23017_Pro_WS_TRX50-SAGE_WIFI_EM_V2_WEB.pdf#page=46) · [EZ Flash 与 CrashFree](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_TRX50-SAGE_WIFI/E23017_Pro_WS_TRX50-SAGE_WIFI_EM_V2_WEB.pdf#page=50)
- IPMI 扩展卡兼容表在本型号的板载传感器监控列标记支持，远程强制主 BIOS 更新列为横线。表内脚注提示启用 IPMI 需要特殊 BIOS，并说明回刷正式版的限制。是否已装卡、接线以及特定 BIOS 的实际行为待测。[华硕兼容表及脚注](https://dlcdnets.asus.com/pub/ASUS/mb/Add-on_card/IPMI_EXPANSION_CARD/Compatible_Model_List.pdf#page=1)
- 原厂 CAP 的两项 RSA-2048/PSS-SHA256 签名均通过内嵌公钥离线校验。第一项覆盖布局表指定的九段载荷，以及含终止记录的完整布局表。第二项覆盖第一份证书记录，共 552 字节。[跨板原厂 CAP 验签记录](../../docs/CAPSULE_SIGNATURES.json)
- 11 张 AMD 目录、18 个 APCB 记录的校验通过。实板的 PSB 熔丝、OEM 信任绑定、回退策略、通道接受和启动结果均为 **UNVERIFIED_ON_HW**。AFU 缺少本板官方通道证明，Intel FPT 不适用于本 AMD 平台，外部编程器的器件与备份未实测。

[板级元数据](board.yaml) · [完整静态映射](maps/verified.json) · [空配置模板](profiles/template.json) · [构建与发布索引](builds/README.md)
