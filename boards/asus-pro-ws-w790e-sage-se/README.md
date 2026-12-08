# Pro WS W790E-SAGE SE

华硕正式 BIOS **2003** 发布于 2026-08-10，适用于 Intel W790、LGA4677、板载 AST2600 的 Pro WS W790E-SAGE SE。原厂 ZIP 的 SHA-256 为 `d093fb2a045633eb7285a45606ea1548d9250982e266f7480193296ed8231845`，解出 CAP 的 SHA-256 为 `a3af82847942227c11755db9ff5087cc4ef0f072ccfe421f1ed05d77446b5cc4`。[华硕 BIOS 支持页](https://www.asus.com/supportonly/pro%20ws%20w790e-sage%20se/helpdesk_bios/) · [板卡规格](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w790e-sage-se/techspec/)

从四个模块的 Forms 包与同包英文字符串逐条核对了 **515 个不同问题、1,076 个选项和 420 个显式默认声明**。下表的类别可重叠，例如同一个调校模式可同时涉及 CPU 和内存。每行的问题号、变量 GUID、原始字节、选项条件和帮助 token 均可回查。实际菜单可见性、保存重启后的值、测得电压和训练结果为 `UNVERIFIED_ON_HW`。[完整映射](maps/verified.json)

## 本版 Wave 2 配方

固定 2003 原件长 67,112,960 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。主卷压缩容器、出厂 NVRAM 及三份标准默认记录的存储表示有原厂胶囊签名证据。复位 FIT 未提供可核算的 IBB 范围。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x0681`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2B3F`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 7 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

板内 1–8 槽可从原厂表单复核，USB 配置引用受恒真的隐藏条件控制。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 90 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790-ACE/E23759_Intel_W790_Series_BIOS_Manual_EM_V3_WEB.pdf#page=90)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `PWW790SG.CAP`。CrashFree 在恢复代码能读到匹配原件时自动恢复，完成后自动复位。第 80 页未列 `ASUS.CAP` 别名。定制文件接收与实物恢复均待验。[型号手册第 80 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790E-SAGE_SE/E22125_Pro_WS_W790E_SAGE_SE_UM_V2_WEB.pdf#page=80) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

| 类别 | 静态映射数 | 本版可核对的字段和限制 |
|---|---:|---|
| CPU 频率与功耗 | 148 | Ai Tweaker 有全核同步、8 组活动核心配置及 Core0–Core59 的单核索引。PL1/PL2 与各自的时间窗在 ASUS 和 Socket RAPL 入口使用不同编码。ICC 时钟项明确以 10 kHz 为一步，Ai Tweaker 的 BCLK 换算待证。 |
| CPU 电压与供电 | 75 | 外部 Vcore、Global Core SVID、逐核 Adaptive/Override、11 个 V/F 点与 IA AC/DC Load Line 可定位。逐核条目的可见性受核心数条件限制。 |
| 内存频率与分频 | 13 | 华硕模式有 Auto、Manual、XMP、D.O.C.P.。Ai Tweaker 频率的 1–169 号选项各有独立条件，本版静态英文标签为空。Socket 的长频率表提供 3200–8800 MT/s 的离散选项。Gear 分频与 EXPO 的对应关系未知。 |
| 内存与 IMC 电压 | 24 | Socket 手动页的 PMIC VDD/VDDQ 为 800–1435 mV，VPP 为 1500–2135 mV，均为 5 mV 步进。MC 字段为 1100–1520 mV，步进 5 mV。VCCDDRD、VCCDDRA 另有独立入口，VCCSA、VDD2、TX VDDQ 的等价映射待证。 |
| 内存时序 | 77 | Ai Tweaker 的 tRCD 和 tRC 由各自的帮助 token 区分。另有 tCL、tRP、tRAS、tRFC、tREFI、Command Rate 和次级、三级时序。Socket 的 4/5 两组条件在 XMP 选择器里缺少可选枚举。 |
| 缓存、网格与互连 | 45 | Platform Config 的 Mesh/Ring 最大和最小倍频均为 0–127；电压模式有 Adaptive、Override，幅度与符号分开保存。已知父菜单的 Ref 恒受抑制。fADR Mesh Ratio 只针对 fADR 事件。 |
| VRM 与防掉压 | 24 | CPU、FIVRA、FAON 各有 Auto 与 LLC Level 1–8。三路的标准默认标志均落在 Auto。四路 VRM 固定开关频率为 800–1000 kHz，步进 50 kHz。 |
| VCCIN 与 FIVR | 16 | IntelSetup 的 SVID 开启分支接受 0–3000 mV、步进 1 mV；关闭分支接受 500–3040 mV、步进 10 mV。该组上层的 OC 菜单引用恒受抑制。 |
| 平台功能 | 99 | 覆盖 VMX、VT-d、Above 4G、Re-Size BAR、SR-IOV、PCIe 拆分与链路速率、C-State、SpeedStep/HWP、Q-Fan、来电恢复、F1、串口、BMC、CSM 与 Secure Boot。板载设备的运行状态及密钥状态待实测。 |

### 可复核的菜单条件

- **tRCD 与 tRC**。Setup 的 9808/9812 行含 `Delay`，帮助明确标注 tRCD。隐藏 Numeric 位于 OCMR 的 `0x5B4`，编码 0–127。9915/9919 行的标题少了 `Delay`，帮助标注 tRC，其隐藏 Numeric 位于 `0x5C2`，编码 0–255。两者均逐码递增。相邻的 String 各有回调和独立选择器，允许 0–20 个字符。换算与实板写回仍未知。
- **菜单与字段分开回放**。Setup 的 DRAM Timing Control 引用在第 1883 行。Socket 的 Memory Overclocking Menu 引用在第 30803 行，30791 行起的外层条件是常量相等。即使在目标表单内选到 Manual，原有菜单引用仍受抑制。Re-Size BAR 受 Above 4G 与另一个运行时状态分别控制隐藏和灰显，见 Setup 第 20866–20870 行。完整映射的 `navigation` 保存同模块可逆查的 67 条菜单引用。
- **BMC 接口与网络**。Server Mgmt 的 BMC Support 和 BMC init phase 均有恒真抑制。ServerSetup 的 `0x26`、`0xA3` 分别是 DM_LAN、Shared LAN 的 IPv4 来源，编码 0/1/2 对应 Unspecified、Static、DynamicBmcDhcp，见第 327、369 行。两个 VLAN 控件同受第 697 行恒真抑制。实际网络配置回读、IPMI 命令、风扇控制权及重启持久性仍待实板验证。
- **串口的表达式默认值**。Setup 第 20357、20383、20443 行的标准默认由子表达式给出。前两个控制台重定向的编码均为 0，EMS 波特率编码为 7，对应 115200 bit/s。每个子表达式的原字节、常量和模块坐标收录于映射的 `scoped_default_values`。[默认表达式回放脚本](../../scripts/inspect_defaults.py)

### 默认值与恢复行为

17 个表单包均有标准类 0 和制造类 1。三个 StdDefaults 完整记录各占 46,901 字节，散列相同。两份可从 CAP 直接定位，一份位于双层 LZMA 内。解包报告第 323、1740、2725 行分别记录这三处。启动代码有制造默认变量的访问点，本版解包未发现具名 MfgDefaults 记录。[默认值与证据坐标](board.yaml)

| 对象 | IFR | 原厂 StdDefaults 中的对应数据 |
|---|---:|---|
| PlatformLang | 2 字节，两个默认类别的选择码均为 0 | 6 字节 `65 6e 2d 55 53 00`，即带终止符的 `en-US`。外层子记录连头共 30 字节。索引到语言字符串的转换待证。 |
| Setup | 604 字节 | 数据区也是 604 字节，含头记录为 621 字节。 |
| SocketPowerManagementConfig | 356 字节 | 数据区也是 356 字节，含头记录为 395 字节。 |

八个 Profile 插槽各有名称。原生代码访问 `ProfileName1` 至 `ProfileName8`，名称元数据的写入长度为 28 字节。整个配置槽的数据布局、校验与跨版本兼容性未知。手册把 Safe Boot 描述为临时以安全参数启动并保留超频设置，ReTry 以原设置重试。F5、Clear CMOS、自动训练恢复的字段选择与执行次序待实测。[华硕主板手册](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790E-SAGE_SE/E22125_Pro_WS_W790E_SAGE_SE_UM_V2_WEB.pdf?model=Pro+WS+W790E-SAGE+SE)

## 原厂更新与安全门禁

| 场景 | 本板原厂证据 |
|---|---|
| 正常主机 BIOS 更新 | 华硕手册列有 UEFI 内的 ASUS EzFlash Utility。[手册第 3-3 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790E-SAGE_SE/E22125_Pro_WS_W790E_SAGE_SE_UM_V2_WEB.pdf?model=Pro+WS+W790E-SAGE+SE#page=79) |
| USB BIOS FlashBack | 2003 专用短名为 **PWW790SG.CAP**。发行说明、CAP 名称字段与随包 Renamer 读取位置一致。使用本板后置专用端口；旧版 0805 的发行说明给出另一短名。[2003 发行说明](https://www.asus.com/supportonly/pro%20ws%20w790e-sage%20se/helpdesk_bios/) · [手册第 2-23 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790E-SAGE_SE/E22125_Pro_WS_W790E_SAGE_SE_UM_V2_WEB.pdf?model=Pro+WS+W790E-SAGE+SE#page=69) |
| 带外主机 BIOS 更新 | 华硕明确说明本型号的板载 AST2600 与专用千兆管理口可通过网页更新主机 BIOS。BMC 自身固件另有独立包。本次没有实板 OOB 验收记录。[华硕 W790 产品说明](https://press.asus.com/news/press-releases/3384/) |
| USB 恢复 | 手册列出在恢复程序仍能工作时使用 CrashFree BIOS 3。AFU、FPT、外部编程器没有本板和本版的已验证操作流程。[手册第 3-4 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790E-SAGE_SE/E22125_Pro_WS_W790E_SAGE_SE_UM_V2_WEB.pdf?model=Pro+WS+W790E-SAGE+SE#page=80) |

原厂 2003 CAP 有 4 KiB 的 AMI Aptio 头与 64 MiB SPI 载荷。使用 CAP 内两把公钥，已在离线环境验证两条 RSA-2048-PSS/SHA-256 签名。第一条消息按布局表顺序拼接 10 段载荷（12,709,839 字节），随后拼入含终止记录的布局表（552 字节）。第二条消息是首个证书记录，CAP 区间为 `[0x20, 0x248)`。独立 OEM 信任锚、私钥归属和各更新通道对原版或改版的实板接受性仍待确认。[原厂 CAP 签名证据](../../docs/CAPSULE_SIGNATURES.json)

IFD 列出 ME、BIOS 和一个 FLREG9 区间，GbE 槽未分配。由末端指针定位的 FIT 只有头与两条微码记录。Boot Guard 熔丝、IBB 范围、BIOS Guard 运行策略与运行时 SPI 锁待实板取证。[板级门禁](board.yaml)

华硕说明 2003 会同步更新 Intel ME 至 16.11.25.2028，回退旧版主机 BIOS 后 ME 保持更新后的版本。实板操作前应核对板型、专用端口、待用版本、恢复密钥与现有配置。[华硕发行说明](https://www.asus.com/supportonly/pro%20ws%20w790e-sage%20se/helpdesk_bios/)

[配置模板](profiles/template.json) · [产物命名与索引](builds/README.md)
