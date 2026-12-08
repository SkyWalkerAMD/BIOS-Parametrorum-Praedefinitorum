# Pro WS W790-ACE

本板档案适用于华硕正式 BIOS **2003**（2026-08-12）。原厂 ZIP 的 SHA-256 为 `4ca36875d8c37310fe4e6eaddfd59e2433d3c2dbaf1d9551d3ade59f4a1ee47d`，包内 CAP 为 `e9798691e66903f9106b04f2ac1d7da329776442cbc703571a4200f4a3ab9c8c`。实板状态为 `UNVERIFIED_ON_HW`。[华硕下载页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w790-ace/helpdesk_bios?model2Name=Pro-WS-W790-ACE)

## 参数支持矩阵

从 4 个已确认英语字符串绑定的模块收录 **601 个不同问题、33 个主题**。同一字段可以属于两个主题，表内计数有重叠。参数行保留 FormSet、VarStore、原始字节、选项、默认声明及条件。PE 偏移以对应模块开头为零。[完整映射](maps/verified.json)

| 类别 | 静态问题数 | 本版证据 |
|---|---:|---|
| CPU 频率与功耗 | 260 | Xeon 的全核、按负载核数、分核倍频及 ASUS/Socket 功耗时间窗均有独立字段。60 个分核槽位是固件声明数。Socket 与 ASUS 的时间窗编码表分别解释。 |
| CPU 电压与供电 | 66 | Vcore 1.8V IN 和核心 SVID 请求各自存储。IA AC/DC 帮助显示 mΩ，原始步进到物理量的关系待证。 |
| 内存频率与分频 | 13 | Ai Tweaker 的 Auto=0。其余 169 项的静态英文标签为空，每项具有独立条件，实际 MT/s 以及 Gear 选择器待证。 |
| 内存与 IMC 电压 | 20 | Socket 分列 VDD、VDDQ、VPP 与 IMC 电压。部分手动字段按 mV 编码。ASUS 回调与 Socket 变量之间的同步关系待证。 |
| 内存时序 | 110 | Ai Tweaker 有 41 对同名 String/Numeric 和一个独立的命令率 OneOf。Socket 的三组九项时序分别具有条件。 |
| 缓存与 Mesh | 28 | Intel Mesh/Ring 和 Ai Tweaker Cache 有各自的倍率与电压声明，Platform Config 的一个上级 OC 入口受恒真抑制。 |
| VRM 与防掉压 | 19 | CPU、FIVRA、FAON 各有一组 LLC。三个标准默认均为 Auto=0。手动等级标签分别将 5、5、2 标作 Default，实际阻抗待测。 |
| VCCIN 与 FIVR | 14 | CPU Input Voltage 项位于恒真抑制内。IntelSetup 的 VccIn Override 与 VCCin Level 有不同的 SVID 门控。独立 VCCIN_AUX 未确认。 |
| 平台功能 | 77 | 已定位 VT-d、PCIe 资源、风扇、交流电恢复和服务器管理设置。实板拓扑、串口对应、BMC 通信及 Secure Boot 执行状态待测。 |

## 时序的菜单条件

Ai Tweaker 的 DRAM Timing Control 在 Setup 第 1872 行。第 9785 行的 tCL 是带回调的 String，原始选择器为 `0x4971`。第 9791 行的同名 Numeric 位于 `VARSTORE_OCMR_SETTINGS_NAME+0x5B3`，宽 1 字节，受第 9789–9790 行的恒真 SuppressIf 控制。全页 41 对控件具有这种结构。命令率另有一个恒隐藏 OneOf。回调怎样写入、保存后何时训练，尚无实板记录。

Socket Config 的 Memory Overclocking Menu 入口在第 30803 行，其外层比较两个值为零的常量，结果恒为真。表内 9 个手动时序的 GrayOutIf 直到 Q`0xF2C2` 等于 6 才解除。另两组各 9 项的局部 SuppressIf 分别比较 4 和 5，所见 XMP 选择器没有这两个选项。表单内部的条件与实际入口可达性分别记录在板级元数据中。

## 出厂默认与配置档

17 个表单包均声明标准类 0 与制造类 1。本镜像内解析出三份内容相同的 `StdDefaults`，每份 46,501 字节、含 32 个子变量。其中一份位于双层压缩数据中。按变量名及 GUID 对照 114 条 IFR 声明，50 条长度一致，63 条缺少对应的出厂子变量，1 条长度不同。`PlatformLang` 声明为 2 字节，三份出厂数据均为 6 字节的 `en-US\0`。镜像未检出具名 `MfgDefaults` 容器。

例如 `Active Interposer Location 0` 的标准默认是 65535，制造默认是 0，出厂子变量中为 65535。ASUS User Profile 界面有 8 个槽位，保存逻辑的名称筛选表有 23 项。PEI 默认值回退、AMITSE 读取和 Profile 的静态代码证据分别建档。冷启动、清 CMOS 后的副本选择、Safe Boot 行为与恢复后的持久性仍待实板验证。

## 串口默认值

Serial Port Console Redirection 表单中有两个同名 CheckBox。两个问题的默认标志位均为零，显式标准默认来自嵌套的 64 位常量。制造默认另有独立声明。每行的源码位置、条件及完整表达式可在参数映射的 `scoped_default_expressions` 查阅。[完整映射](maps/verified.json)

| Setup 存储位置 | QID | 标准默认 | 制造默认 | 3 份出厂值 | IFR 问题行 |
|---|---|---:|---:|---:|---:|
| `0xF2` | `0x58B` | 0 | 0 | 0 | 20269 |
| `0xF3` | `0x58D` | 1 | 1 | 1 | 20295 |

这两个开关在对应能力位为零时隐藏。主板手册仅列出一个物理 COM 排针，第二个问题对应的实际接口仍待实板核实。[华硕手册 §1.2](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790-ACE/E22143_Pro_WS_W790-ACE_UM_V3_WEB.pdf?model=Pro+WS+W790-ACE#page=28)

## 原厂更新与安全边界

- 日常更新支持 UEFI EzFlash。USB BIOS FlashBack 使用指定后置 USB 端口与按钮，原厂短名为 **PWW790A.CAP**。CrashFree BIOS 3 依赖板上恢复代码运行。[华硕手册 §2.2](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790-ACE/E22143_Pro_WS_W790-ACE_UM_V3_WEB.pdf?model=Pro+WS+W790-ACE#page=55) · [EzFlash 与 CrashFree §3.3–3.4](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790-ACE/E22143_Pro_WS_W790-ACE_UM_V3_WEB.pdf?model=Pro+WS+W790-ACE#page=65)
- W790-ACE 的 IPMI 扩展卡须另购。华硕注明启用 IPMI 需要特殊 BIOS，安装后不能回刷正式版。实时监控需连接 BMC 针座，未连接时只能在启动时读取一次信息。远程带外更新还要连接 TPM/SPI。公开 2003 的特殊 BIOS 身份、目标卡和接线均未确认。[兼容表 W790-ACE 行及脚注 1–3](https://dlcdnets.asus.com/pub/ASUS/mb/Add-on_card/IPMI_EXPANSION_CARD/Compatible_Model_List.pdf?model=ipmi+expansion+card#page=1) · [扩展卡接针](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4677/Pro_WS_W790-ACE/E22143_Pro_WS_W790-ACE_UM_V3_WEB.pdf?model=Pro+WS+W790-ACE#page=27)
- 4 KiB AMI 头之后是 64 MiB SPI 映像。用 CAP 中的两把公钥离线验算，两条 RSA-2048-PSS/SHA-256 签名均成立。第一条覆盖按布局表原顺序拼接的 10 段载荷（12,709,839 字节）及含结束记录的 552 字节布局表。第二条覆盖首个证书记录，即 CAP 半开区间 `[0x20, 0x248)`。独立 OEM 信任根、密钥归属以及目标机对原厂或修改版 CAP 的接受性待证。[签名消息范围、摘要与回放记录](../../docs/CAPSULE_SIGNATURES.json)
- FIT 包含表头和两个微码条目，所见表没有 ACM、KM 或 BPM 条目。Boot Guard 熔丝和 BIOS Guard 强制状态待测。
- FLREG9 的描述符为 `0x2FFF0693`，SPI 范围为 `[0x693000, 0x3000000)`。UEFIExtract 将这段标为非空填充。CAP `0x2C61000` 处的 FFS 和 LZMA 数据经独立解包，内含 19 项 Intel FPT 和版本为 16.11.25.2028 的 FTPR。板上使用方与更新顺序未知。

[板级元数据与证据](board.yaml) · [配置模板](profiles/template.json) · [产物索引](builds/README.md)
