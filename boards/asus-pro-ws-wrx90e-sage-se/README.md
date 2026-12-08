# Pro WS WRX90E-SAGE SE

华硕正式 BIOS **1405**（2026/10/28），AMD WRX90、sTR5，板载 ASPEED AST2600。对应 ZIP 的官网 SHA-256 为 `0514289740a8f0acbced89bb574c86b1a392b1b118784ca97b3c7b511cfa77da`，解出的 CAP SHA-256 为 `79bc86dfae16f33be8184dd09325d3372c4209e217ae04c30bc1204f0cc9f5db`。[华硕支持页](https://www.asus.com/uk/motherboards-components/motherboards/workstation/pro-ws-wrx90e-sage-se/helpdesk_bios?model2Name=Pro-WS-WRX90E-SAGE-SE)

## 本版 Wave 2 配方

固定 1405 原件长 33,558,528 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。原厂签名覆盖主 DXE、两支 CBS 表单的压缩容器、出厂 NVAR 卷和六份标准默认记录的存储表示。板端 PSP/PSB 状态和活动 APCB 仍待核。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x04A6`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2C46`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 8 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

板内 1–8 槽可从原厂表单复核，本版配置表单未列 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 106 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/E26933_AMD_TR5_Series_BIOS_manual_EM_V2_WEB.pdf#page=106)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `A5496.CAP`。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 67 页](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_WRX90E-SAGE_SE/E27563_Pro_WS_WRX90E-SAGE_SE_EM_V4_WEB.pdf#page=67) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

| 类别 | 问题数 | 本版静态证据与范围 |
|---|---:|---|
| CPU 频率与功耗 | 227 | ASUS 全核和每 CCD 的 CCX 倍频、逐核 Boost 上限、BCLK 输入口，CBS P-state 频率，ASUS 与 AMD Overclocking 的 PBO。BCLK 原码与显示值的换算未知。 |
| CPU 电压与供电 | 434 | ASUS Rail0/Rail1 核心电压有 Auto、Manual、Offset。AMD Overclocking 两分支的 VDDCR_CPU0/1 使用 mV。Curve Optimizer 和 Curve Shaper 的数值按入口记录。 |
| 内存频率与分频 | 20 | Ai Overclock Tuner 的 Auto、Manual、DOCP、EXPO，CBS 的活动时序模式与分支特有速度，AMD Overclocking 的目标 MT/s、UCLK=MEMCLK 或 MEMCLK/2。 |
| 内存与 IMC 电压 | 96 | ASUS 的 VSOC、CPU VDDIO、按 PMIC 或同步调整的 VDD/VDDQ/VPP，以及 AMD 对应入口。CPU VDDIO、DIMM PMIC SWC VDDIO 和监控条目各有不同含义。 |
| 内存时序 | 268 | tCL、tRCD、tRP、tRAS、tRC、tRFC、次级与读写转换时序。ASUS 有 Refresh Interval，另有 DRAM Refresh Rate 策略。Command Rate 的可设置问题及编码未知。 |
| 缓存、网格或 Fabric | 30 | AMD FCLK、DF P-state、SoC/Uncore OC Mode、VSOC 和 VDDG。跨菜单 FCLK 编码见下表。 |
| VRM 与防掉压 | 38 | DIGI+ 两轨 LLC 等级、第二段负载线及电流阈值、开关频率、相位与温控。独立 CPU Current Capability 百分比和 VRM OCP/OTP 跳闸值未知。 |
| VCCIN / FIVR | 0 | Intel 平台专属范畴。此 AMD 版本的 VDDCR_CPU 和外部调压输入未建立等价映射。 |
| 平台功能 | 95 | SVM、IOMMU、4G 解码、Resize BAR、SR-IOV、七槽拆分与速率、SMT/C-state、风扇、AC 恢复、F1、CSM、Secure Boot 和 BMC/串口。监测值与控制项分开记录。 |

共有 **1,183** 个不同的模块内问题，其中 961 个来自已声明的 HII 包列表，222 个来自经 PE 注册调用和 FormSet GUID 绑定的英文包与表单（AMD Overclocking STP 85 个，SHP 137 个）。同一问题可以覆盖两类参数。合并驱动中与两个独立分支逐字节相同的包用于交叉校验。原始指令、包摘要、问题偏移和条件均可回放。[完整映射](maps/verified.json) · [板级取证与定位信息](board.yaml)

## 同名参数的编码与依赖

| 入口 | PPT | FCLK 中的 Auto / 2000 MHz |
|---|---|---|
| ASUS Ai Tweaker | PBO Manual=2，帮助以 W 表示。PPT 的可见回调 String 和恒隐藏 Numeric 有不同的 QuestionId。 | `VARSTORE_OCMR_SETTINGS_NAME[0x5B4]`，32 位，0 / 2000 |
| AMD CBS STP | `AmdSetupSTP[0x1C6]`，32 位，PPT Control=Manual(1)，以 W 表示。 | `AmdSetupSTP[0x1E2]`，8 位，255 / 48 |
| AMD CBS SHP | `AmdSetupSHP[0x419]`，32 位，PPT Control=Manual(1)，以 mW 表示。 | 本分支 CBS 表单未定位到对应 FCLK 枚举。 |
| AMD Overclocking STP | `AodSetupStp[0x95]`，32 位，mW。手动预算还包含 TDC/EDC，单位 mA。 | `AodSetupStp[0x90]`，16 位，65535 / 2000 |
| AMD Overclocking SHP | `AodSetupShp[0x95]`，32 位，mW。VDD0/VDD1 各自有 TDC/EDC，单位 mA。 | `AodSetupShp[0x90]`，16 位，65535 / 2000 |

AMD Overclocking 两分支的 PPT/TDC/EDC 均要求 Precision Boost Overdrive=Advanced(2) 且 PBO Limits=Manual(2)。正向 Boost Override 的 STP 输入为 8 位、25–200，SHP 为 16 位、25–500，二者步进均为 25。ASUS 的每核 Boost 上限和两分支的正向 Override 分别保留其帮助文本所能证实的单位。

ASUS 全核 Curve Optimizer 幅值为 0–60，两个 AMD Overclocking 分支为 0–50。单个步数的物理电压变化未知。两个 AMD Overclocking 分支的逐核、逐 CCD 曲线使用动态位置，Tiano GUID Label 操作码内 +19 的小端数值分别为 `0x211D/0x211E`、`0x2127/0x2128`。VDDG 表标题后的标签为 `0x2125/0x2126`，其 Per-CCD 模式另有 `0x2121/0x2122`。在两个独立和两个合并表单中验证了 64 处 Label。IFRExtractor-RS v1.6.1 显示的 LabelNumber 与这些 PE 字节不同。每对相邻 Label 之间有零个静态操作码，动态问题号、变量偏移和实际核心数量仍未知。[标签校正与原件定位](board.yaml)

STP 的全局 VDDG CCD/IOD 为 16 位数值，原码 0–2047，物理刻度未知。SHP 使用明确标注 mV 的枚举，例如 650 mV 对应原码 98，1650 mV 对应 248。两个 AMD Overclocking 分支的 VPP Adjust 数值范围均为 1500–2130、步进 10，帮助文本写到 2135 mV。ASUS 的 CPU VSOC Voltage 调压模式与 Voltage Monitor 下同名的 Ignore/Monitor/N/A 分属不同问题。

## 默认值与硬件状态

六份同内容的 `StdDefaults` 各含 25 个具名子记录。原厂记录中 Setup、ASUS OCMR、CBS STP、CBS SHP 的数据体分别为 533、13,271、1,771、2,438 字节，与各自 IFR 声明一致。`PlatformLang` 数据体含六字节 `en-US\0`，IFR 声明为两字节。六份预设均没有 `AodSetupStp` 或 `AodSetupShp`。两个 IFR 默认类与 AMITSE 对 `MfgDefaults` 的访问均有静态证据，156 个已解析 NVAR 记录中没有具名的 `MfgDefaults`。八个 ASUS Profile 槽位的界面、两种 CBS PEI 的变量读取及回退路径可定位，实际训练、通电后的入口优先级、持久化与恢复均为 **UNVERIFIED_ON_HW**。

## 原厂更新与安全门禁

**USB BIOS FlashBack 短名为 `A5496.CAP`**。华硕发布说明、原包 BIOSRenamer 对目标字段的取值及 CAP 两处同名字段一致。主板手册列出 EZ Flash、USB BIOS FlashBack 和 CrashFree BIOS 3。操作前核对主板丝印、原厂包和指定 USB 端口，备份现有设置及恢复密钥。[华硕主板手册，第 61、66–67 页](https://dlcdnets.asus.com/pub/ASUS/mb/SocketsTR5/Pro_WS_WRX90E-SAGE_SE/E27563_Pro_WS_WRX90E-SAGE_SE_EM_V4_WEB.pdf#page=61)

板载 AST2600。华硕 IPMI 指南记载的 OOB 主机 BIOS 更新流程由 BMC 将该型号原厂 CAP 挂载为虚拟介质，主机复位后执行。具体 BMC 固件的菜单、实际接受与回退仍待验。[华硕 IPMI 指南，第 125 页](https://dlcdnets.asus.com/pub/ASUS/mb/Add-on_card/IPMI_EXPANSION_CARD/E26328_IPMI_Card_EM_V3_WEB.pdf#page=125)

原厂 CAP 有 4096 字节 AMI 胶囊头和 32 MiB AMD 载荷。两把内嵌公钥的 RSA-2048-PSS/SHA-256 签名均通过离线验证。第一条消息按布局表顺序包含 9 个选段，共 32,890,733 字节，再加含终止记录的 504 字节布局表（CAP 区间 `[0x458, 0x650)`）。另有 663,699 个载荷字节在这条签名消息之外。第二条消息是首条证书记录的全部 552 字节，CAP 区间为 `[0x20, 0x248)`。[两条签名的消息摘要、校验区间与回放方法](../../docs/CAPSULE_SIGNATURES.json)

AMD 载荷内 11 个目录的 Fletcher-32 与 18 个 APCB 实例的声明长度校验均通过。主板 PSB 熔丝、OEM 密钥绑定、启动时实际认证的字节范围、活动 APCB 以及内嵌公钥与独立 OEM 信任锚的关系尚待确认。原厂与定制镜像均缺少本板更新、回退及断电恢复的实测记录，定制镜像发布状态为 **HOLD**。[空配置模板](profiles/template.json) · [产物与索引](builds/README.md)
