# ROG MAXIMUS Z790 HERO

本板采用 Intel Z790、LGA1700。本次基线为 ASUS 正式版 **3301**（2026-11-06）。官网公布的 SHA-256 对应 ZIP。解压所得 CAP 另行计算摘要。[华硕 BIOS 下载页](https://rog.asus.com/motherboards/rog-maximus/rog-maximus-z790-hero-model/helpdesk_bios/)

| 文件 | SHA-256 |
|---|---|
| OEM ZIP | `f02719e079535224e9c2589a76ee827a26efe49e83a1990c61307e1ae667ff3f` |
| OEM CAP | `c93788ae4d460be219ba8d2c3fd13b39ac997252c3d2fb7ffbc3b96b656f6f96` |

## 本版 Wave 2 配方

固定 3301 原件长 33,558,528 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。复位 FIT 未列 ACM、KM 或 BPM，主卷和出厂 NVRAM 的 IBB 覆盖仍待实板核实。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x1442`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2CCE`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 9 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

本版原厂配置表单有 1–8 个板内槽及 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 96 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21287_ROG_Z790_Series_BIOS_Manual_EM_WEB.pdf#page=96)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `MZ790H.CAP`。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 80 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21512_ROG_MAXIMUS_Z790_HERO_UM_V3_WEB.pdf#page=80) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

本版收录 **1,091 个唯一问题、32 个参数子类、85 个表单**。表中计数以问题在解压模块中的位置去重。同一问题可属于多个子类。行号均指该 CAP 的主 Setup 英文 IFR。[完整参数映射](maps/verified.json)

| 类别 | 已核问题 | 本版具体表现 | IFR 行 |
|---|---:|---|---|
| CPU 频率与功耗 | 203 | P/E 同步与分核倍频、BCLK、Turbo、PL1/PL2/Tau。ASUS 的两项功耗上限以 W 说明，Intel CpuSetup 的两个字段以 mW 说明。 | 1939、2127、4889–4946、13318、13368 |
| CPU 电压与供电 | 250 | 外部 VRM 与 SVID 请求、ASUS 11 个 V/F 点、Intel Processor 15 个点及 AC/DC 负载线。幅值、符号和文字编辑器各有问题标识。 | 2367、2418、4221、4954、37513–37714 |
| 内存频率与分频 | 34 | 有 XMP I/II/Tweaked、BCLK:DRAM、MC:DRAM 与 SA GV。DRAM Frequency 的 Auto 可识别，另 169 个选项的英文标签为空。 | 505–557、730、747–1931、14691–14733 |
| 内存与 IMC 电压 | 56 | CPU System Agent、Memory Controller、IVR Transmitter VDDQ 与四组 PMIC 的 VDD/VDDQ/VPP。PMIC 编号对应实体 DIMM 槽、VDD2 别名均待核。 | 2761–2795、2820–2837、6166–6215、6244 起 |
| 内存时序 | 128 | 主时序、tRFC 各变体、tREFI、Command Rate 与三级时序。ASUS tREFI 数值宽 32 位，SaSetup 的 tREFI 宽 16 位。独立 tRC 的英文题名尚未定位。 | 6740–6809、6842–6878、6945 后、15505 |
| 缓存与 Ring | 73 | ASUS Cache 最小/最大倍频、Ring Down Bin、Cache SVID 与 Intel Ring V/F 的 15 个点。Intel 参考菜单的上游入口在此版 IFR 中受恒真条件抑制。 | 2303–2321、2561–2594、9440、37821–38079 |
| DIGI+ VRM 与防掉压 | 53 | 核心及输入 LLC、VR 开关频率、电流能力、供电相位与热保护。固定开关频率受模式控制。LLC 档位尚无实测毫欧值。 | 4376、4400、4567、4582、4602、4617 |
| VCCIN / FIVR | 19 | ASUS CPU Input、Intel VCCIN AUX CPU 及其监测、PCH VCCIN_AUX 配置、FIVR 扩频。跨菜单同名电源轨的物理对应关系待核。 | 2804、13409–13418、14075、23753、38210–38216 |
| 平台功能 | 281 | VMX/VT-d、Above 4G、Resize BAR、SR-IOV、PCIe 拆分与速率、HT/节能、Q-Fan、来电恢复/F1、UART、CSM/Secure Boot。BMC/IPMI 通道未获型号资料佐证。 | 11442、15186、41375–41419、42938、43029、43810、53347–53772 |

解压后的 Setup PE SHA-256 为 `1afc65a1d5209b6e6baca4669e34ea536175e52929932d67ea941dd18cccd6da`。主表单集 GUID 为 `7B59104A-C00D-4158-87FF-F04D6396A915`。映射保留问题原码、存储声明、枚举和默认值的完整条件。板档另列出 94 条菜单引用，方便核对含隐藏上游入口的 Intel 参考表单。[板级元数据与菜单引用](board.yaml)

**XMP 与 DRAM 频率。** Ai Overclock Tuner 的 XMP I、XMP II 和 XMP Tweaked 分别编码为 5、6、11，各自选项受条件控制。DRAM Frequency 的 1–169 受 QID 0x164B 门控，静态英文字符串均为空。SaSetup 另有带 MHz 标签的 Maximum Memory Frequency。ASUS 频率序号到实际频率的映射留空。

**Ring 与 V/F。** 第 14 点的符号问题保留有名的英文 token，第 15 点的符号提示为空，其同层幅值及正负枚举仍可回查。ASUS String 编辑器与隐藏 Numeric 的 QuestionId、选择器和类型分别列出。回调换算与最终生效电压留空。

**PCIe 与风扇。** Resize BAR 引用 SaSetup 的 Above 4G 问题（QID 0x1387），Launch CSM 等条件还会使它置灰。另一个 Setup 同名问题受恒真条件抑制。CPU Optional Fan Speed 是监测选项。实际 PCIe 通道分配、风扇转速与温控响应有待实测。

## 默认值、配置档与恢复

三份 `StdDefaults` 记录逐字节相同，每份均有 29 个具名子项。两个副本可用 CAP 偏移 0x1001090 与 0x1FA79AC 定位，第三份位于两层 LZMA 压缩节中。每份有 28 个子项与匹配的主 IFR 存储声明大小一致。唯一差异 `PlatformLang` 的模板体是 6 字节的 `en-US\0`，IFR 第 8 行声明 2 字节。

标准与制造 DefaultStore 均有声明。Setup Animator 的标准值为 1、制造值为 0，三个模板中的字节为 1。固件会查询制造默认变量，OEM 模板目录中未定位独立的 MfgDefaults 记录。

ASUS User Profile 有 8 个 UI 槽，Setup 有加载、命名和保存字段，DXE 中可定位配置名变量和解压接口的调用。物理槽位置、校验算法与冷启动持久性尚待核验。Safe Boot 按键选项和 POST 失败诊断可分别定位，自动恢复阈值、恢复目标与实际行为留空。

## 原厂更新与安全门禁

| 通道 | 型号专属资料 |
|---|---|
| ASUS EZ Flash 3 | 手册第 3.3 节记录 UEFI 内的常规原厂更新。 [手册 3-3](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21512_ROG_MAXIMUS_Z790_HERO_UM_V3_WEB.pdf#page=79) |
| USB BIOS FlashBack | 专用后置端口和按钮使用 **MZ790H.CAP**。本版发布说明、手册和 Renamer 从 CAP 提取的短名一致。 [手册 2-28](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21512_ROG_MAXIMUS_Z790_HERO_UM_V3_WEB.pdf#page=70) |
| CrashFree BIOS 3 | 恢复环境可以识别 ASUS.CAP 或 MZ790H.CAP，之后转入 EZ Flash 3。 [手册 3-4](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21512_ROG_MAXIMUS_Z790_HERO_UM_V3_WEB.pdf#page=80) |
| BMC/IPMI、AMI AFU、Intel FPT、外置 SPI 编程器 | 已查阅的本型号资料未列为支持的终端用户刷写通道，各通道的板级验收留空。 [型号手册](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21512_ROG_MAXIMUS_Z790_HERO_UM_V3_WEB.pdf) |

- 3301 的 4 KiB AMI Aptio 胶囊头声明 RSA-2048/SHA-256。外层类型来自 CAP 0x28 的证书 GUID，载荷内的 SignedData OID 属于其他对象。官方摘要覆盖 ZIP，CAP 有独立 SHA-256。
- 使用 CAP 内的两把公钥，两条 RSASSA-PSS 签名均通过离线验证。第一条消息依次包括 9 个载荷片段（14,155,727 字节）和含终止项的 456 字节布局表。第二条消息是第一条完整证书记录（552 字节）。[验签范围与复算证据](../../docs/CAPSULE_SIGNATURES.json)
- 顶端指针指向 CAP 0x1091100 的 FIT，共 8 项，包含 6 个微码条目与 TXT Policy。该表未列启动 ACM、KM 或 BPM。IBB 覆盖、Boot Guard 熔丝及实机执行状态留空。
- FIT 索引 4、5、6 指向的三个原厂微码对象，各自按完整对象长度累加小端 32 位字，模 2³² 的结果均为 `0x01E80000`。CPU 对这些对象的实际接受和执行状态待核。
- CAP 与 48 个解压数据块中未检出 AMI PFAT 标记。已定位 BIOS Guard 诊断文字，运行策略和保护范围留空。

ASUS 3301 版本说明标明同步更新 Intel ME 至 16.1.40.2765，回退 BIOS 后 ME 仍保留。 [华硕 3301 发布说明](https://rog.asus.com/motherboards/rog-maximus/rog-maximus-z790-hero-model/helpdesk_bios/)

离线验签使用镜像内的公钥。独立 OEM 信任锚、私钥归属和板上配置待证。各刷写通道对原厂或定制镜像的接受情况、实际熔丝、远程管理能力、冷启动与内存训练均为 `UNVERIFIED_ON_HW`。定制镜像发布状态为 `HOLD`。

[板级元数据](board.yaml) · [空配置模板](profiles/template.json) · [产物归档规则](builds/README.md)
