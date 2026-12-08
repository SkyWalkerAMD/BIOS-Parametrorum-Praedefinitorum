# BIOS 参数配方开发与验收计划

原厂默认值研究采用 **A＋C**。路线 A 审查固件内的 IFR 和工厂默认记录，路线 C 使用原厂 Setup 的 ASUS User Profile。Wave 2 已交付按板、版本和 CAP 摘要绑定的只读配方，以及原件、表单和本地文件复核工具。需要“首次上电即用新默认值”时，仍需能为该板构建和签发成品的 OEM 集成方。项目后续拟研究 USB BIOS FlashBack 部署。原厂能进入 Setup 时，常规更新使用型号手册所述的 EZ Flash。[复现步骤与命令](../README.md) · [逐板结果](WAVE2_RESULTS.json) · [原件身份](BASELINES.md)

## Wave 2 已覆盖的工作

| 工作 | 本轮可复核的结果 | 尚待取得的证据 |
| --- | --- | --- |
| 原件与菜单 | 九份原 CAP 各有两项嵌入公钥验签。九份 `poc-safe-func` 在原始 HII 包直接复核 18 项选择。九份 `oc-template` 共 81 个关闭的类别，其中 64 项附有可复核的原厂标准默认示例，余下 17 项保留空值。 | 每项在本板 Setup 中可见、已保存与生效的值，以及上电后的行为。[逐板指纹和选项](WAVE2_RESULTS.json) · [原始 IFR 解析](../src/bios_patcher/raw_ifr.py) |
| 路线 A · 默认值与压缩 | 只读核验原件的 FV/FFS 结构及压缩边界。九个物理引导压缩节的独立解码各自与 UEFIExtract 输出逐字节匹配。带非固件标记的合成夹具支持修改指定默认值、重新读取并比较差异。 | 九板实际改版 CAP 数为 0，修改后签名、实际差异和输出摘要均为 `null`。实板选择了哪一份标准或制造默认记录仍未知。[压缩复核](../src/bios_patcher/compression.py) · [合成夹具回读](../tests/test_fixture_defaults.py) · [原件核验](../src/bios_patcher/roundtrip.py) |
| 路线 C · 现场设置 | 在九版原厂表单找到板内 1–8 槽的加载和保存选择器。两款 Z790 有直接的 USB 配置入口，两款 W790 的该引用受恒真隐藏条件控制，两款 W890 和三款 AMD 的本版配置表单未列该引用。 | 专用文件的完整布局和校验未确证，离线导入后端返回 `UNSUPPORTED_PROFILE_FORMAT`。实际恢复、换件、清 CMOS 后的槽保留和配置覆盖范围待测。[原厂配置保存与加载](https://www.asus.com/support/faq/1053878/) · [配方与能力检查](../src/bios_patcher/profiles.py) |
| 熟悉设置的本机演练 | 有 HERO 3301 原厂环境时，可先记录原值和 CPU/DIMM 配置，在 Setup 核对一项非超频设置，再用同机同版本保存的配置恢复，分别记录重启及恢复后的读数。两项工作站配方分别会跳过部分 POST 的 F1 确认、在交流供电恢复后自动开机。 | 该方案无需更换 BIOS。本轮硬件演练为 0，首刷定制镜像候选为 0。[HERO 系列手册第 96 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA1700/ROG_MAXIMUS_Z790_HERO/E21287_ROG_Z790_Series_BIOS_Manual_EM_WEB.pdf#page=96) · [HERO 本板记录](../boards/asus-rog-maximus-z790-hero/README.md) |

非 E 的 **W890-SAGE 0603** 在已验证 BPM 声明的三个 IBB 区间之外识别到主卷物理容器和出厂 NVRAM 卷。三份 `StdDefaults` 的存放位置跨不同覆盖状态，其中一个直接副本完整落在 IBB 内，另一个直接副本在外，压缩副本只能按其容器归属。三份存储表示都在原厂胶囊签名覆盖内。其余五块 Intel 的卷级 IBB、三块 AMD 的板端 PSB 与防回退均待设备证据。这些发现没有给任何一块板提供改版授权。[W890 非 E 板档](../boards/asus-pro-ws-w890-sage/board.yaml) · [九板边界和胶囊验证](WAVE2_RESULTS.json)

Phase C 以安全源码、测试、配方和发布卫生检查为验收范围。私有原件、解包树、本地差异报告、A/B 暂存文件和缓存不进入源码交付。真正的 OEM 改版、独立改版回读和目标机接收另行验收。[复现与独立复核命令](../README.md) · [权利和发布条件](REPO_RELEASE_POLICY.md)

## 按九类参数开单

每张工单锁定 `board_slug`、原版 ZIP/CAP 双 SHA-256、硬件组合、目标语义、界面来源和可独立观察的结果。未给定目标电压、倍率或现场硬件配置时，相应值保持 `null`。G02 的公共目录含 9 类、35 个共享主题、101 个细项，六块 Intel 有 6,018 个主映射问题，三块 AMD 有 4,174 个。10,317 项主题归属允许一个问题属于多类。W890E 的 5 条补录从原版独立回放，且与主图无重复，仅供审查。[九板参数矩阵与精确证据行](PARAMETER_MATRIX.md) · [机读目录及 JSON Pointer](../schemas/parameter_catalog.yaml)

| 分类 | 工程任务 | 实机需取得的读数或现象 |
| --- | --- | --- |
| CPU 频率与功耗策略 | 拆开 P/E 核、Xeon 逐核与分 Die、CCD/CCX 与逐核 Boost。保留 BCLK、控制模式、PL1/PL2/Tau 或 PPT/TDC/EDC 的单位及条件。 | 固定负载，记录可见模式、各核和功耗限制回读。 |
| CPU 电压与供电 | 按 Manual/Offset/Adaptive/Override、V/F 或 CO、AC/DC Loadline、SVID 分开登记请求轨与控制来源。 | UI 读回、请求 VID、同一轨的可比遥测与误差分别登记。 |
| 内存频率与分频 | 按 JEDEC、XMP/EXPO、Manual、Gear、UCLK/MCLK、FCLK 建立互斥选择。 | 记录实际速率、分频及是否完成训练。 |
| 内存与 IMC 电压 | 分开 DIMM/PMIC 的 VDD、VDDQ、VPP 与 IMC、VDD2/VCCSA/TX VDDQ 或 AMD SoC。 | 逐轨核对可用传感器、模组和采样阶段。 |
| 内存时序 | 区分 tCL、tRCD、tRP、tRAS、tRFC、tREFI、Command Rate 的回调输入与隐藏标量。 | 记录训练后的生效时序、容量、内存诊断与适用的纠错计数。 |
| 缓存、网格、总线频率与电压 | 分别审查 Ring、Mesh、Compute Die/IOD 和 Fabric 的倍频、时钟与电压域。 | 逐域采样。只有汇总读数时缩小签收范围。 |
| 供电与防掉压 | 将 DIGI+ LLC、开关频率、Current Capability 与相数、过流和过温保护按含条件的档位登记。 | 在保留保护的条件下核对档位、负载及温度。 |
| VCCIN / FIVR | Intel VCCIN、VCCIN_AUX、FIVRA 输入与电流、开关项各存自己的量纲。AMD 三板此目录行属平台不适用。 | 核实外部轨或有板级依据的遥测和单位。 |
| 功能性参数 | 分别核对 VT-x/VT-d、SVM/IOMMU、Above 4G、Re-Size BAR、SR-IOV、PCIe、节能、SMT/HT、Q-Fan、来电自启、Wait for F1、串口、BMC/IPMI、CSM、Secure Boot。 | 各功能选择相应系统枚举、启动、设备、风扇或管理面行为作为旁证。 |

## 四条内置路线

| 路线 | 本批证据 | 实施与批准条件 |
| --- | --- | --- |
| A · IFR、StdDefaults、MfgDefaults | 九板均声明标准和制造默认类。六板 Intel 每板有 3 个 StdDefaults 提取节点，三板 sTR5 各 6 个，共 36 个。15 个有 CAP 线性坐标，余下 21 个须循提取链定位。每板的副本内容一致，九板的完整记录摘要各异。本批识别的 NVAR 条目中具名 MfgDefaults 数为 0。 | 当前给每项记录默认类、选项、工厂字节、原生消费者与未知处。镜像集成需 OEM 提供这一 SKU 的源、构建和签发权限，并确认正常更新、原厂恢复及实际所选副本。 |
| B · 生产时预填 FV_NVRAM | 工厂模板、实时活动变量和恢复副本各有生命周期。九板的 PlatformLang 表单声明为 2 字节，工厂值为含终止符的 6 字节。 | 须有厂商生产配置接口、逐变量白名单、保留设备唯一身份/启动配置/密钥的范围、事务与断电恢复试验。只在这些条件成立后评审生产预填。 |
| C · ASUS User Profile | 九板都有 1–8 槽的装载与保存选择器，部分原生调用可回放。整槽序列化、校验、上机覆盖范围及清 CMOS 后保留未知。W790-ACE 的装载路径还可能依条件处理核心位图。 | 首次实机试验用同一台、同版、同 CPU/DIMM 的空闲槽，从 OEM 保守配置只改一项。先预览并取消，再经批准保存、重载、比较所有变更。换版或换件重新建立本机样本。[ASUS 配置保存与加载](https://www.asus.com/support/faq/1053878/) |
| D · 轻量 DXE/PEI 回退策略 | 部分代码能读到原生回调和找不到默认值后的分支。若内存训练尚未完成，本轮启动可能无法进入 DXE。 | 保留为设计。只有 A＋C 有可量化的未满足需求，且 OEM 提供早期健康信号、受支持的状态接口、掉电事务语义、独立恢复与签发时才评审。训练失败信号与正常重训需在本机区分。[UEFI PI 阶段说明](https://uefi.org/specs/PI/1.8A/V2_Overview.html) |

用 `scripts/inspect_defaults.py --board <slug>` 可在本机现有提取树中复查工厂记录。WRX90E 的六份工厂模板含 CBS STP/SHP 变量，已识别的模板中无 AOD 两个同名目的存储。板档给出实际声明字节数、作用域与原始来源。初始模板及序列化长度须逐项取证。[默认记录检查器](../scripts/inspect_defaults.py) · [WRX90E 工厂记录及原生路径](../boards/asus-pro-ws-wrx90e-sage-se/README.md) · [W790E 槽名与元数据](../boards/asus-pro-ws-w790e-sage-se/README.md)

## 默认值、用户设置与冷启动

Forms Processor 响应“按某个默认类重置单题”时，优先取可用的 `DEFAULT_x` 回调结果，其次为驱动响应的 `ALTCFG`，随后是该问题内匹配 DefaultId 的 `EFI_IFR_DEFAULT`、选项标准/制造默认标志、布尔题自身默认标志。没有适用默认值时保留该题当前值。该规范描述浏览器请求。各板首次建库、原有变量、F5 保存、制造模式、Clear CMOS、固件更新和失败恢复时究竟由哪个消费者最后写入，须分别取证。[UEFI 2.9A 第 33.2.5.8 节](https://uefi.org/specs/UEFI/2.9_A/33_Human_Interface_Infrastructure.html#defaults)

| 操作或事件 | 计划中允许的状态变化及观察 |
| --- | --- |
| 建立 `OEM_BASELINE` | 按当前板、CPU、DIMM 与固件组合保存原厂可启动基线。普通启动保留用户已保存的工作配置。记录冷、暖启动、训练时间、温度与系统功能。 |
| `REVIEW_ONLY` → `TRIAL_ARMED` | 提交一项本机可见的保守试验，记录候选编码、所有依赖、独立恢复路径和授权。输入、设备或操作者确认有变化就重新审查。 |
| `TRIAL_OBSERVED` → `ACCEPTED` | 独立保留编辑前、保存摘要、暖启后、正常关机再断交流电后的冷启四个观测点。确认 Setup、实际功能及保护均符合。在不同组合上重新编号。 |
| 重置、换件、更新 | 分别测首次建库、F5 放弃、F5 保存、清 CMOS、原厂更新。换 CPU/DIMM、来源变化、部分保存或恢复请求时作废先前试用，禁止旧槽或配方自启动再次套用。 |
| `RECOVERY` → `OEM_BASELINE` 或 `HOLD` | 已显示恢复提示、训练超出本板经测窗口、发生异常掉电或保护告警时，隔离试用。走该板手册支持的独立恢复并再次冷启。无法回到已知保守基线则留档交 OEM。 |

默认回退要能回到独立的、已验证的 OEM 保守路径。将来若集成方改变了标准默认，重复载入该默认可能复现故障。任何未来的自动机制应允许从中断状态恢复上一份完整确认或进入原厂保守状态。当前九板通用的失败次数与固定训练超时均为 `null`。[故障处置和现场字段](REDTEAM_REPORT.md)

## 跨版重定位与依赖审查

当前 DSL v1 以 `board_slug + bios_version + cap_sha256` 锁定原件，以 `module_sha256 + module_offset` 定位本版问题，再核对合法编码。支持已确认存储内的 Numeric、CheckBox 与 OneOf。对已选枚举返回符合该值的每个选项及其条件，范围/步进、重复坐标和同声明内的已知重叠会触发检查。数值请求遇到回调 String 或缺少可证明位宽的位域会被拒绝。含回调标记的合法数值声明仍须审核。规划结果 `HOLD_FOR_REVIEW` 只签出定位和候选原码。[v1 规划器](../scripts/plan_profile.py) · [数据结构](../schemas/profile.schema.json)

Wave 2 的离线重定位器可在有依据的两份映射上检查唯一匹配、存储类型与选项，分析显式前置冲突和已知的 sTR5 重叠控制。G04 的同版回放和 13 个受控用例保留作第一轮记录。本批每板只有一份可复核的正式版，跨版行为仅在元数据夹具测过，真实跨版命中率、错误匹配率和执行时间仍为空。[重定位与前置条件分析](../src/bios_patcher/relocate.py) · [回归用例](../tests/test_relocate.py)

1. **锁定两版**。对同一精确板型和分支固定旧、新 ZIP/CAP、审核图及工具摘要。在新原件完整提取索引中重新枚举候选。旧 token、QuestionId、VarStoreId、偏移和行号全部重新获取。
2. **确认 HII 包归属与菜单**。保存 FFS/section 祖先、FormSet GUID、表单包和英文字符串包的边界与摘要，验证同一声明列表或静态注册调用。AMD 的代码绑定同时核对表单和字符串长度前缀、FormSet 引用、同一调用及整个双包摘要。沿已证菜单根和 Ref 追到目标。九板内部完全同名 Prompt 重复组共 2,326 组。相同 token 或语言用于召回候选。
3. **确定唯一语义与存储**。候选键纳入来源、CPU 分支、通道/核/Die 等实例、菜单路径、Prompt/Help、FormSet、VarStore 类型/GUID/大小/属性、题型、宽度、回调及单位。源到目标、目标到源都应唯一。记录字节、位、字符串标识各自的选择子。PE 文件偏移、RVA、VarStore 相对偏移、CAP 线性偏移分栏。解压模块没有可证明的 CAP 线性坐标时填 `null`。
4. **重新编码与求依赖**。逐一读取新版本的量纲、比例、Auto 哨兵、步进、上下界、枚举各自的守卫及不同默认类。建立菜单、上游 Ref、父题、目标题、选项/默认、回调或外部状态的依赖图。对 SuppressIf、GrayOutIf、DisableIf 和不可求表达式分别做真/假/未知判断。某条入口受抑制，再检查是否存在其他可达入口。已保存的当前值、人工选择、默认值分别记录。
5. **给出可审查差异**。对可控且唯一的离散父值只提出建议，附来源谓词。用户的显式选择发生矛盾则返回 `CONFLICT`。多分支、循环、未知硬件、未证的跨入口优先级、位域缺证或编码冲突均暂停该组。按 `UNRESOLVED`、`AMBIGUOUS`、`INCOMPATIBLE`、`REENCODE_REVIEW`、`UNIQUE_STATIC` 输出旧新证据坐标、所有备选及排除理由。独立审核人对目标 CAP 再提取后，才签收新版本的图。

首组回归用例选 W790-ACE 的 tCL 字符串与恒真抑制的 Numeric、HERO 的条件性枚举、Creator 同原码不同条件的 150%/200%、W890E 同名 Setup 和 FSP 补录、TRX50 A/非 A 同题不同布局。构造 ID/位置漂移、同名双匹配、单位改变、父项冲突及未知硬件输入。每项记录解析身份、可达性、可编辑性、编码和硬件状态五种独立结果。[逐题实例](PARAMETER_MATRIX.md) · [W890E 五个 FSP 问题](../boards/asus-pro-ws-w890e-sage-se/maps/runtime-bindings.json)

## 四个平台的实板优先序

| 平台 | 固定版中可回放的差异 | 下一步的独立测量 |
| --- | --- | --- |
| Intel Z790 · HERO / Creator 3301 | 两板的 ASUS Ring Down Bin 是 Auto=0、Disabled=1、Enabled=2，Intel CpuSetup 的同名题是 Disabled=0、Enabled=1。HERO 的 Intel Default Settings 在英文 IFR 473 行另带问题条件，Extreme 选项在 477 行再受一个条件。VCCIN_AUX 的输入轨、限流与 PCH 开关各自归档。 | 从原厂工作点确认菜单、父项和选项可见性，固定核心、内存与负载，对照 Ring 请求值、实际时钟与被选择的轨。保护设定保留。[HERO 条件性选项](../boards/asus-rog-maximus-z790-hero/maps/verified.json#L73) · [ASUS Ring 入口](../boards/asus-rog-maximus-z790-hero/maps/verified.json#L9630) |
| Intel W790 · W790E / ACE 2003 | IntelSetup 的 Mesh 最小/最大倍率分别声明 0–127。SVID 模式改变后 VccIn 的两个字段使用不同步进。ACE 的 tCL 在 IFR 9785 行是回调 String，在 9791 行是受恒真 SuppressIf 的 1 字节 Numeric。 | 逐个 Xeon SKU 记录实际 Mesh、外部输入和 FIVRA 轨，保持同一负载，保留正负号、单位和 UI 保存行为。VID 和独立测量单独登记。[ACE Mesh](../boards/asus-pro-ws-w790-ace/maps/verified.json#L25454) · [ACE tCL 编辑器](../boards/asus-pro-ws-w790-ace/maps/verified.json#L48621) |
| Intel W890 · W890E / W890 0603 | 两个 Compute Die 以及南北 IOD 各有 Mesh 频率入口。Die1 与模式还受本板能力门控，南北 IOD 的专属 Mesh 电压入口缺证。W890E 同 GUID 下常规 Setup 为 459 字节 Buffer，FSP Setup 为 891 字节 EFI 变量。 | 以实际可访问的 Die 拓扑建档，逐 Die 回读。确认不同级别的输入、PLL 和 Mesh 请求各自的传感器。W890E 的 5 条 FSP 补录保持独立。[W890E Die0](../boards/asus-pro-ws-w890e-sage-se/maps/verified.json#L60) · [FSP 与存储声明](PARAMETER_MATRIX.md#w890e-的五个-fsp-补录) |
| AMD sTR5 · WRX90E、TRX50、TRX50 A | 各板有 ASUS OCMR、CBS 的 AmdSetupSTP/SHP 和 AOD 的 AodSetupStp/Shp。FCLK 的 Auto / 2000 MHz 在 ASUS 为 0/2000，在 CBS STP 为 255/48，在 AOD 两支为 65535/2000。CBS SHP 该枚举缺证。非 A 与 A 的 ASUS PPT 数值分别在 OCMR +0x1A8 / +0x3FB。AOD PPT 的前置为 PBO Advanced 和 PBO Limits Manual，单位 mW。 | 先用受支持处理器和原厂只读观察确定实际分支。按 ASUS、CBS、AOD 每次只选一个入口，优先选择可恢复的 Memory Context Restore 比较训练事件。PPT/TDC/EDC 的 W/mW、A/mA 按来源换算。用独立遥测及恢复试验核实来源优先级。活动 APCB、PSB 熔丝与认证范围等待 OEM 或实机佐证。[WRX90E FCLK](../boards/asus-pro-ws-wrx90e-sage-se/maps/verified.json#L40477) · [TRX50 A PPT](../boards/asus-pro-ws-trx50-sage-wifi-a/maps/verified.json#L774) |

三块 sTR5 的主图内分别已有 WRX90E 222、TRX50 267、TRX50 A 434 个通过 x64 静态注册证据绑定的问题。每核/逐 CCD CO、部分逐 CCD VDDG 仅见动态 Tiano Label。工具的 578 个 Label 坐标中 577 个渲染号有误、1 个匹配。逐项按原始 UINT16 回放，未来运行时题号、VarOffset 与实际电压效应保留空值。[Label 原字节勘误](IFR_LABEL_AUDIT.json) · [主映射回放](../scripts/replay_maps.py)

## 工作顺序与交付条件

| 阶段 | 交付及负责人要确认的项目 |
| --- | --- |
| 已有静态基线 | 九板 S01–S11、板级返工、跨板矩阵、签名及通道表均有本版证据。第一轮调度保存在历史摘要，Wave 2 的证据按本版逐板索引。[第一轮记录](ORCHESTRATION_SUMMARY.json) · [Wave 2 结果](WAVE2_RESULTS.json) |
| 逐板开发验证 | 生成 `work/<slug>/reports/W2_patch_plan.json` 后用 `--check` 重算。核对 `poc-safe-func` 的两项操作效果以及九类关闭的 `oc-template`。在有本地 OEM 原件与提取结果时，再核验原始包、签名和原码。现场 `B0–B2` 另建原厂对照、单项试用和冷暖启动记录。[审查计划生成与核对](../scripts/review_patch_plan.py) · [独立九板复核](../scripts/review_wave2.py) |
| 扩展与运维 | 用 `B3–B6` 逐项覆盖换件、F5/清 CMOS、原件更新、各域状态与意外中断恢复。记录未执行和部分恢复的组合。台架优先查可达性、单位与守卫，再查跨入口优先级，最后评估需厂商帮助确认的早期认证或活动 APCB。[台架和停止条件](REDTEAM_REPORT.md) |
| 新 OEM 基线 | 另取本板新原件并固定双摘要，重做静态签名、解包、表单、独立 QA 和通道确认。旧版留存。双向重定位、唯一性、依赖回归与真实第二版证据完成后才签新坐标。 |
| 成品与公开分发 | 单板、单配置、单固件版本、逐通道按七项门禁签收，包括权利、恢复实测及独立复核。按本地日期和修订命名，把输出哈希、变更、硬件兼容范围与原版双摘要一并归档，由所有者决定发布。[G07 发布政策与手工清单](REPO_RELEASE_POLICY.md) |
