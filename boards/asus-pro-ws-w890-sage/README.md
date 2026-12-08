# Pro WS W890-SAGE

基线为华硕正式 BIOS 0603（2026-08-21）。[华硕支持页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890-sage/helpdesk_bios?model2Name=Pro-WS-W890-SAGE)

## 本版 Wave 2 配方

固定 0603 原件长 67,112,960 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。本非 E 款 0603 的主卷容器和出厂 NVRAM 卷位于 BPM 声明的三个 IBB 区间之外。三份 `StdDefaults` 中，一个直接副本全在 IBB 内，另一个直接副本在外，压缩副本按其容器定位。三份存储表示均受原厂签名覆盖，重置后选择的副本未知。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x064C`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2C06`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 5 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

板内 1–8 槽可从原厂表单复核，本版配置表单未列 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 88 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/E27690_Intel_W890_Series_BIOS_manual_EM_WEB.pdf#page=88)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `A5710.CAP`。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 65 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4710/Pro_WS_W890-SAGE/E27874_Pro_WS_W890-SAGE_EM_V2_WEB.pdf#page=65) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

| 类别 | 已复核静态映射数 | 示例或状态 |
|---|---:|---|
| CPU 频率与功耗 | 456 | Performance Preferences |
| CPU 电压与供电 | 84 | Compute Die0 Core Voltage |
| 内存频率与分频 | 15 | Ai Overclock Tuner |
| 内存与 IMC 电压 | 26 | High DRAM Voltage Mode |
| 内存时序 | 124 | DRAM CAS# Latency |
| 缓存、网格或 Fabric | 71 | Min. Compute Die0 Mesh Ratio |
| VRM 与防掉压 | 16 | VRM Initialization Check |
| VCCIN / FIVR | 13 | FIVRA 1.8V IN |
| 平台功能 | 67 | Console Redirection |

[完整映射](maps/verified.json)记录表单、变量存储、原始问题字节与条件的对应关系。源行号指向本地 IFR 导出。跨机器复核时使用模块与文本 SHA-256 重新定位。硬件效果的验证状态为 `UNVERIFIED_ON_HW`。

## 原厂更新与安全门禁

FlashBack 短名为 **A5710.CAP**。

- 原厂 CAP 的两份 RSA-2048-PSS/SHA-256 签名均通过离线验证。第一份签署 ROM 布局表按记录顺序选定的 14 段载荷（共 26,075,087 字节），随后纳入含终止项的完整布局表。第二份签署第一把公钥的 256 字节模数。OEM 信任锚、签名私钥归属及实板更新接受性仍待核实。[原厂 CAP 签名证据](../../docs/CAPSULE_SIGNATURES.json)
- FIT 共 9 项，包含启动 ACM、KM 和 BPM。镜像内两份 RSA-3072-PSS/SHA-256 签名和 KM 对 BPM 公钥的 SHA-384 引用均通过离线复核。BPM 声明的 3 段 IBB 共 5,920,384 字节，按序重算的 SHA-1、SHA-256、SHA-384 与 SM3 全部匹配。
- IFD 区表分配 Descriptor、ME、BIOS 和全 0xFF 的 FLREG9。GbE 区槽未分配。22 个可定位的 FV 头部校验通过，另有 5 个解压后嵌套卷。
- 原始 CAP 及 ZIP 成员中未发现有完整边界的 AMI PFAT 包。解压所得的两个驱动含 PFAT 标记，目标机器的 BIOS Guard 更新策略仍为未知。

- 芯片安全熔丝、实际 Verified/Measured Boot 策略、SPI 写保护、OEM 升级认证和个别更新通道的硬件接受性均为 UNVERIFIED_ON_HW。
- 采信的表单位于 0603 的已绑定英语 HII 包。CPU 型号、DIMM、选装 IPMI 卡、回调换算、动态菜单、最终寄存器或训练结果及断电持久性尚待实板测量。
- 主机 BIOS 的 IPMI 带外更新、AFU、FPT 和外部编程器均缺少此型号的验证依据。正常更新与恢复按华硕相应版号的说明执行。

实板操作前核对丝印型号、版本更新说明及准确端口，保存恢复密钥和现有设置。优先使用该型号官方文档列出的更新通道。回退能力按目标版本另行验证。

[板级元数据](board.yaml) · [空配置模板](profiles/template.json) · [产物与索引](builds/README.md)

## 0603 的字段与生效条件

下表中的行号是对应模块英语 IFR 的物理行号。每条映射均保留模块 SHA-256、原始问题操作码、变量 GUID、编码和问题或选项自身的条件。表单入口另有守卫，固件可在运行时更新菜单。

| 项目 | 本版静态证据与范围 | 模块及行号 |
|---|---|---|
| Xeon 倍频与 RAPL | 两颗 Compute Die 均声明全核和逐核控件。逐核模板的最大编号随表单而异。PL1、PL2 在 Ai Tweaker 和 Socket 电源页使用不同变量。时间窗口按枚举标签解读。CPU BCLK 数值控件待证。 | Setup 555、559、2953、2958、2975、2980；Socket Config 3000、3046 |
| 核心电压、LLC、VccIn | Ai Tweaker 的 Auto、Manual、Offset、Adaptive 分别编码为 0、1、2、3。分支分别控制覆盖值、自适应附加值和偏移。LLC 的 Auto 编码为 255，Level 1–8 对应 0–7。OcSetup 的 VccIn 有独立的 SVID 条件与 mV 字段，FIVRA 1.8V IN 另有模式选择器。 | Setup 1899、2629、2925、2929；Platform Config 4176 |
| 内存模式和频率 | Ai Overclock Tuner 的实际枚举为 Auto、XMP、D.O.C.P.，后两项有独立条件。DRAM Frequency 的 1–169 在本包中的英语标签为空。SocketMemoryConfig 的两个 Host Memory Frequency 问题共用偏移 0x351，选项给出 MT/s，其中一个问题恒隐，另一个有受抑制的入口与置灰条件。DDR Gear 数值映射待证。 | Setup 460、591；Socket Config 210、850、867 |
| DIMM 与 IMC 电压 | DRAM VDD、VDDQ、VPP 都有回调 String 与同名恒隐 Numeric。界面以 V 显示，原始 UINT16 到 V 的换算未知。Socket 内存页的 VDD、VDDQ、VPP 以 mV 声明。HV0/HV1 是独立命名的 MC 电源轨，其别名与最终电压待实测。 | Setup 2273、2281、2289、2297、10733、10781、10829、10837；Socket Config 861–865 |
| DDR 时序 | Ai Tweaker 的 52 组 String/Numeric 共用各自标签，两个控件有各自的 QuestionId 和选择值。tRFC、tRFC2、tRFCsb 的 ASUS 数值上限均为 2045，tREFI 为 32767。Socket 有独立的 tRFC 范围。Command Rate 的 0、1、2 分别对应 Auto、1N、2N。 | Setup 10883、10889、10928、11029、11033；Socket Config 538、912 |
| Mesh | 两颗 Compute Die 以及南、北 IOD 各有最小和最大比率。Die1 另受 Q0x73C 门控。Mesh 电压模式要求 Q0x73E 为 7，再按 Manual、Offset、Adaptive 控制相关字段。Platform Config 的 Mesh/Uncore 入口受抑制，fADR 的倍率仅描述该事件；专属南北 IOD 电压和实测 MHz 均未知。 | Setup 1778–1872、2035、2103；Socket Config 1026、2803、2813、2818、2828；Platform Config 65 |
| PCIe 与虚拟化 | 具名 Above 4G Decoding 在恒真抑制条件内，标准预设为 1。ASUS Resize BAR 与 Intel 同功能字段占用不同存储，两者标准预设分别是 0、1。四个具名 Gen5 插槽可分别选择 x16 或 x4/x4/x4/x4，并各有存在条件。VMX 在 TXT=1 时置灰，VT-d 主开关的具名绑定待证。 | Setup 18941、18952、18967；Socket Config 1694、18839、18843；Platform Config 303 |
| 启动、风扇和管理 | 断电恢复与 Wait for F1 分别位于 Setup +0x183、+0x148，预设为 Power Off、Enabled。OS Type 与 Secure Boot Mode 有独立谓词及 UEFI 状态来源。固件有各风扇通道、串口与 IPMI 表单，外置 IPMI 卡是否安装须在实板确认。 | Setup 20492、21033、33935、33962、34168；Server Mgmt 28 |

### 默认值与同名存储

三份 StdDefaults 的完整记录 SHA-256 均为 `2ab622edb87e63f1189e050d3abf44c4671a78d67d63824d62968f1510a4e6ba`，每份含 49 个成员。两个完整记录位于原 CAP 的 `0x35E1090`、`0x3F11CFC`。第三份经两层 LZMA 解压得到。22 个表单包分别声明标准和制造默认类。已解析的 NVAR 树中仅识别出具名 StdDefaults 容器，AMITSE 分别查找 StdDefaults 和 MfgDefaults。不同开机路径使用哪一份默认值仍待验证。

| 对象 | IFR 声明 | StdDefaults 实际值长度 | 含义 |
|---|---:|---:|---|
| Setup，GUID `EC87D643-EBA4-4BB5-A1E5-3F3E36B20DA9` | 主 Setup 413，另一模块 891 字节 | 413 字节 | 变量名和 GUID 相同，表单声明长度仍须按模块核对。 |
| PlatformLang，GUID `8BE4DF61-93CA-11D2-AA0D-00E098032B8C` | 主 Setup 2 字节 | 6 字节 | 两种长度均来自原件，默认体边界单独校验。 |

OC Profile 的保存和载入选择器均声明 1–8 号槽。`ProfileName%d` 的证据只支持槽名称读写。槽内容格式、校验算法、跨 BIOS 版本兼容、失败训练回退次数与 Clear CMOS 后的最终选值保留未知。

### 更新通道

华硕列出 EZ Flash、USB BIOS FlashBack 和 CrashFree BIOS 3。0603 更新说明列出 ME 19.10.6.1494 与 FlashBack 短名 `A5710.CAP`。0507 说明另行明确 EZ Flash 处理 ZIP 时自动更新 ME，FlashBack 不自动更新 ME。该通道说明有明确的版本范围。[0603 和 0507 发布说明](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890-sage/helpdesk_bios?model2Name=Pro-WS-W890-SAGE)

本板提供 BMC 接口，IPMI 扩展卡单独销售。主机 BIOS 带外更新和扩展卡实装状态仍待确认。[华硕 W890-SAGE 规格](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890-sage/techspec/)
