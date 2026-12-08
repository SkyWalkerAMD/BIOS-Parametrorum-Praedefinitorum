# ProArt Z790-CREATOR WIFI

华硕正式 BIOS **3301** 发布于 2026-11-04，适用于 Intel Z790 / LGA1700 的 ProArt Z790-CREATOR WIFI。FlashBack 专用短名为 **PAZ790CW.CAP**。[华硕支持页](https://www.asus.com/motherboards-components/motherboards/proart/proart-z790-creator-wifi/helpdesk_bios/?model2Name=ProArt-Z790-CREATOR-WIFI) · [官方 BIOS 包](https://dlcdnets.asus.com/pub/ASUS/mb/BIOS/ProArt-Z790-CREATOR-WIFI-ASUS-3301.zip?model=ProArt%20Z790-CREATOR%20WIFI)

| 校验对象 | SHA-256 |
|---|---|
| 官方 ZIP，与厂商公布的 ZIP 摘要一致 | `eb3409b96a2113417497dd52b3fa17cdf9c6265b03755b16b66d0306066873ae` |
| 原始 CAP，与 ZIP 内同名成员逐字节一致 | `c11780ee2af92c46358371f42f8ba4cf0542cd0ad135743c9eac7af4be5e1e43` |

## 本版 Wave 2 配方

固定 3301 原件长 33,558,528 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。原厂载荷签名覆盖主卷压缩容器、出厂 NVRAM 和三份标准默认记录的存储表示。复位 FIT 未列 ACM、KM 或 BPM，板端 IBB 范围仍未知。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x141D`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2CC7`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 9 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

本版原厂配置表单有 1–8 个板内槽及 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 88 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/PRIME_PROART_TUF_GAMING_INTEL_700_Series_BIOS_EM_WEB_EN.pdf#page=88)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `PAZ790CW.CAP`。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 74 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ProArt_Z790-CREATOR_WIFI/E20704_ProArt_Z790-CREATOR_WIFI_UM_WEB.pdf#page=74) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

50 个 Setup 表单共收录 **962 个独立问题**，含 216 个 String 回调。部分问题同时归入两个主题，全部问题共有 971 条主题归属。每条映射保留模块偏移、表单、VarStore、问题号、选项及条件。菜单是否实际显示和设置是否生效均待实板验证。[完整映射](maps/verified.json) · [表单路线和来源行号](board.yaml)

| 类别 | 静态问题数 | 本版可核验的内容 |
|---|---:|---|
| CPU 频率与功耗 | 167 | OCMR 含 P 核、E 核组及活动核数模式。Ai Tweaker 的 BCLK 数值编码默认 1000000，换算未知。两个 Intel 参考项的帮助分别给出每计数 10 kHz、1 MHz。PL1/PL2 的 OCMR 输入帮助使用 W，另两项 CpuSetup 使用 mW、步进 125。Tau 选项分别最高 448 s 和 128 s。 |
| CPU 电压与供电 | 243 | 外部 VRM 核心电压、全局核心 SVID、电压符号、Intel V/F 曲线与 AC/DC 负载线使用各自的问题和条件。SVID Behavior 的标准默认标志在编码 4。GUI 电压的显示范围及步进单独核对，OCMR 标量到实际电压的通用换算仍未知。 |
| 内存频率与分频 | 38 | Ai Overclock Tuner 包括 Manual、XMP I/II/Tweaked、D.O.C.P. I/II 与 AEMP II，按选项能力条件显示。ASUS DRAM Frequency 的 169 个非零索引英语标签为空。BCLK:DRAM 与内存控制器:DRAM 分频独立，后者列有 1:1、1:2、1:4。 |
| 内存及 IMC 电压 | 60 | PMIC 一致与逐片分支独立，四组 PMIC 均有 VDD/VDDQ/VPP。IVR Transmitter VDDQ、System Agent 与 Memory Controller Voltage 有独立输入。计算基准 Vdd2Mv 与 Intel 参考 VccDD2 也分别记录。电压监控页第 43342 行属于显示策略，未列入设定值。 |
| 内存时序 | 151 | OCMR tCL 为 16 位、0–92，DDR5 偶数规则来自帮助。tRCD Read/Write、tRP、tRAS、tRFC、tREFI、Command Rate 与三级时序有独立题目。OCMR tREFI 为 32 位，SaSetup 对应项为 16 位。没有确证名为 tRC 的独立问题。 |
| Ring/缓存 | 70 | Ring Down Bin 在未命名能力问题 0x15ED 值为 7 时通过局部门禁。OCMR 的最小/最大缓存倍频以及 Cache SVID 独立。Cache SVID 的 Offset 枚举本身恒被抑制，Adaptive 有能力条件。Intel Ring 参考表单根路径有恒真抑制。 |
| VRM 与防掉压 | 27 | CPU LLC 为 Auto 与 Level 1–7，CPU Input LLC 为 Auto 与 Level 1–3。CPU Current Capability 的 150% 与 200% 共享编码 6，具体显示取决于各自条件。开关频率、固定设置及相数控制分别建档。 |
| VCCIN 与 FIVR | 17 | CPU Input Voltage 的 ASUS 输入帮助以 V 表示，VccIN Aux Icc Max 帮助给出每计数 0.25 A。Intel VCCIN AUX CPU 参考 Numeric 为 1620–1900 mV、步进 10，默认 1800。两条入口的物理电源轨等价性待测。 |
| 平台功能 | 198 | VT-x、VT-d、Above 4G、Resize BAR、SR-IOV、PCIe 插槽、C-states/HT、Q-Fan、AC 恢复、F1、串口、CSM 与 Secure Boot 具有静态控件。分拆枚举为 0/1/3。常规 3301 的 IPMI 与实板密钥、实际启动验证状态未知。 |

## 默认值与启用行为

- 三份 `StdDefaults` 记录逐字节一致，每份含 30 个子项。其中两份能直接在 CAP 定位，另一份经过两层 LZMA 解码。标准类与制造类的 IFR DefaultId 分别为 0 和 1。已解析 NVAR 中未发现独立的 `MfgDefaults` 记录。
- `PlatformLang` 的 IFR 声明为 2 字节，默认 NVAR 中实际保存 6 字节的 `en-US` 加 NUL。Setup、CpuSetup、SaSetup 和 OCMR 的声明大小分别为 3384、962、1434 和 15804 字节，与抽查的默认存储相符。
- ASUS User Profile 有 8 个 UI 槽位和独立的名称元数据。PEI 读取 OCMR 后在两个 HOB 中复制其 1424 字节前缀。DXE 的 VMD 消费者读取 SaSetup 的 0xFA 字节。用户配置档完整介质布局、启动时默认源优先级、掉电后的结果和训练失败重试阈值仍未知。
- IFR 工具列出 78 个字符串包。复核网络模块的注册输入又确认三个，因此本板确证的下界为 81 个。网卡、Intel RST 和 HTTP Boot 的三个英语标题通过驱动构造包表并向 HII Database 注册的代码建立对应关系。运行时可见性待测。

## 更新通道与已知限制

- **EZ Flash 3** 是本型号手册列出的常规原厂更新通道。手册另列出 USB BIOS FlashBack 和 CrashFree BIOS 3 恢复。FlashBack 使用 `PAZ790CW.CAP`。CrashFree 还接受 `ASUS.CAP`。华硕说明 3301 更新 Intel ME 至 16.1.40.2765，后续回退 BIOS 时会保留更新后的 ME。[本型号手册，第 63、73–74 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ProArt_Z790-CREATOR_WIFI/E20704_ProArt_Z790-CREATOR_WIFI_UM_WEB.pdf#page=63) · [华硕更新说明](https://www.asus.com/motherboards-components/motherboards/proart/proart-z790-creator-wifi/helpdesk_bios/?model2Name=ProArt-Z790-CREATOR-WIFI)
- **选装 IPMI 扩展卡**的兼容表给本型号列出实时监控与远程 BIOS 更新。带外更新要求专用 IPMI BIOS，并连接 BMC 和 TPM/SPI 排针。华硕注明专用 BIOS 无法刷回正式分支。常规 3301 的 IPMI 接收及固定 BMC 功能缺少实板结果。[华硕扩展卡兼容表，型号行及脚注 1–3](https://dlcdnets.asus.com/pub/ASUS/mb/Add-on_card/IPMI_EXPANSION_CARD/Compatible_Model_List.pdf#page=1)
- **微码检查**在官方原包内复现一项警告。FIT 第四项对应 CPU 签名 `0x00FF0671`、修订 `0x104`，原 CAP 的 `0x0112EC00` 起 197632 字节按小端 32 位求和为 `0x01E80000`。另外三项求和为零。该对象对具体 CPU 的适用性与加载结果未知。[原厂基线及定位数据](board.yaml)
- **原厂胶囊签名**。3301 的两条内嵌 RSA-2048-PSS / SHA-256 签名均通过离线验证。第一条签名绑定布局表所选的 9 个载荷段（共 14,155,727 字节）和随后追加的 456 字节布局表（含终止记录）。第二条签名绑定首个 552 字节证书记录。签名私钥归属、板上信任锚及更新通道接收状态仍待验证。[原厂 CAP 验签证据](../../docs/CAPSULE_SIGNATURES.json)
- **启动与写入门禁**。复位 FIT 中未列出 Boot Guard 启动 ACM、KM 或 BPM。硬件熔丝、执行策略、IBB 范围和 BIOS Guard 策略均未知。AFU、FPT 和外部编程器缺少对应本型号的原厂常规流程证据。
- **实板状态**为 `UNVERIFIED_ON_HW`。冷启动、默认设置恢复、DIMM 训练、硬件负载结果和更新接收待验，定制镜像发布状态为 `HOLD`。[空配置模板](profiles/template.json) · [产物命名](builds/README.md)
