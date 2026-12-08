# Pro WS W890E-SAGE SE

基线为华硕正式 BIOS 0603（2026-08-21）。[华硕支持页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890e-sage-se/helpdesk_bios?model2Name=Pro-WS-W890E-SAGE-SE)

## 本版 Wave 2 配方

固定 0603 原件长 67,112,960 字节，EFI `HeaderSize` 为 4,096 字节。两项原厂嵌入公钥签名通过。本 E 款 0603 的复位 FIT 有五项，未列 ACM、KM 或 BPM。原厂载荷签名覆盖主 DXE 压缩容器和出厂 NVAR 卷，实板 IBB 范围仍未知。 [板档与边界](board.yaml) · [逐板原件和回放结果](../../docs/WAVE2_RESULTS.json)

| 原厂 Setup 项（本版 QuestionId） | 标准默认 | 审查选项 | 预期效果 |
| --- | --- | --- | --- |
| `Wait For 'F1' If Error`（`0x066A`） | Enabled（1） | Disabled（0） | 部分 POST 报错时可直接继续，值守人员可能错过 F1 确认。 |
| `Restore AC Power Loss`（`0x2C18`） | Power Off（1） | Power On（0） | 交流供电恢复时主机可能自行开机。 |

两项选择均由本版原始 HII 题目、选项和对应英文字符串复核。OC 模板九类均关闭，其中 4 类附有可追溯的标准默认值。本板没有改版输出或改版回读，实物状态为 `UNVERIFIED_ON_HW`。[两项功能配方](profiles/poc-safe-func.yaml) · [九类 OC 模板](profiles/oc-template.yaml)

板内 1–8 槽可从原厂表单复核，本版配置表单未列 USB 配置入口。本项目的配方用于离线审查。实机恢复设置时，使用同板、同版、匹配 CPU/DIMM 的原厂设置备份。[系列 BIOS 手册第 88 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/E27690_Intel_W890_Series_BIOS_manual_EM_WEB.pdf#page=88)

原厂常规更新使用 EZ Flash。USB BIOS FlashBack 是后续部署研究的目标通道，本版原厂短名为 `A5709.CAP`。CrashFree 需板上恢复代码能识别匹配的 USB 原件，随后转入 EZ Flash。定制文件接收与实物恢复均待验。[型号手册第 74 页](https://dlcdnets.asus.com/pub/ASUS/mb/LGA4710/Pro_WS_W890E-SAGE_SE/E26993_Pro_WS_W890E-SAGE_SE_EM_WEB.pdf#page=74) · [更新与恢复通道](../../docs/FLASH_CHANNELS.json)

## 参数支持矩阵

| 类别 | 已复核静态映射数 | 示例或状态 |
|---|---:|---|
| CPU 频率与功耗 | 447 | Performance Preferences |
| CPU 电压与供电 | 1238 | Compute Die0 Core Voltage |
| 内存频率与分频 | 12 | Ai Overclock Tuner |
| 内存与 IMC 电压 | 18 | High DRAM Voltage Mode |
| 内存时序 | 112 | DRAM CAS# Latency |
| 缓存、网格或 Fabric | 57 | Min. Compute Die0 Mesh Ratio |
| VRM 与防掉压 | 15 | CPU Load-line Calibration |
| VCCIN / FIVR | 25 | Vcore 1.8V IN |
| 平台功能 | 61 | BMC Support |

[完整映射](maps/verified.json)记录表单、变量存储、原始问题字节与条件的对应关系。源行号指向本地 IFR 导出。跨机器复核时使用模块与文本 SHA-256 重新定位。硬件效果的验证状态为 `UNVERIFIED_ON_HW`。

## 原厂更新与安全门禁

FlashBack 短名为 **A5709.CAP**。

- 原厂 0603 的 Aptio 扩展 Capsule 头为 4096 字节，SPI 载荷为 64 MiB。两条 RSA-2048 PSS/SHA-256 签名均已离线验证。第一条签名覆盖布局表指定的 14 段载荷（共 26,075,087 字节），按记录顺序拼接后再附含终止项的布局表。第二条签名覆盖第一把 RSA 公钥的 256 字节模数。 实板信任锚、私钥归属及各更新通道的实际接受性仍待核实。[原厂 CAP 双签名验证记录](../../docs/CAPSULE_SIGNATURES.json)
- 末端 VTF 指针指向五项 FIT。可定位两条微码、平台启动策略和 TXT 策略。该表没有引用启动 ACM、KM 或 BPM，IBB 区间和摘要暂缺。原始 CAP 与 S02 检查的已解包叶对象均未检出 AMI PFAT 封装标记。
- 本型号与 Pro WS W890-SAGE 均发布 0603。E 型专用短名为 A5709.CAP，非 E 型为 A5710.CAP。按丝印、完整型号、原厂 ZIP/CAP 散列及短名共同判定。
- ASUS 0603 发布说明列出 Intel ME 19.10.6.1494，BIOS 降级后 ME 保留已更新版本。原包同时包含该 CAP、独立 ME 文件和 CFG；0603 说明未单列 USB FlashBack 的 ME 行为。

- 本板实际 POST、训练、冷启动持久性、电压、CPU 倍频、风扇所有权和回退均为 UNVERIFIED_ON_HW。公开映射限定于指定 CAP 与各自表单中的编码。
- 跨版本、跨型号、跨 FormSet 和跨变量存储的复制均须重新取证。物理位宽、单位或目标缺失的回调字符串仅作界面证据。
- ACM/KM/BPM 的运行时来源、IBB 覆盖、Boot Guard 熔丝、BIOS Guard 强制策略、SPI 写保护和 OEM 签名信任根均待实板或厂商证据。

实板操作前核对丝印型号、版本更新说明及准确端口，保存恢复密钥和现有设置。优先使用该型号官方文档列出的更新通道。回退能力按目标版本另行验证。

[板级元数据](board.yaml) · [空配置模板](profiles/template.json) · [产物与索引](builds/README.md)

## 0603 的参数范围与实际作用域

[主映射](maps/verified.json)的 1981 条记录按模块和问题位置计数。同题名的数值、字符串、不同 Die 和不同核心各占一条记录。下表的行号是锁定 SHA-256 的英文 IFR 物理行。每题和每个选项各自保存条件；上级菜单入口及其限制可按模块与 FormId 查 form_navigation。factory_example 记录命名及长度匹配的工厂字节，unit_evidence 区分原始编码与界面帮助中的单位。

| 类别 | 0603 中能复核的范围 | 关键行与证据边界 |
|---|---|---|
| CPU 频率与功耗 | Ai Tweaker 提供全核、按活跃核数和分 Die 的倍频，另有 PL1/PL2 及各自时间窗。ASUS 逐核表每 Die 有 48 个槽位。 | Setup 521、554、564、2948–2975 行。菜单槽位数仅描述固件结构。现有证据未定位 CPU BCLK 数值编辑器。 |
| CPU 电压与 V/F | ASUS 每 Die 的核心电压有 Auto、Manual、Offset、Adaptive 四态。Intel Platform Config 的逐核心 V/F 组每 Die 有 43 个槽位，独立声明 OcSetup。 | Setup 1894 行，Platform 1625、1698–1720 行。后者的第 65 行入口受恒真条件抑制。分频点坐标与多入口优先级待证。 |
| 内存频率与分频 | Ai 模式编码为 Auto 0、XMP 5、D.O.C.P. 7。Ai DRAM Frequency 的 1–169 均为空标签，每一项独立受 QID 0x766 门控。Socket 的 Host Memory Frequency 自带带宽标签与另一套编码。 | Setup 455、586、588、594、1770 行，Socket 210、867 行。Ai 索引对应的 MT/s 和独立 Gear 选择器均未知。 |
| 内存与 IMC 电压 | ASUS 有 DRAM VDD、VDDQ、VPP、VCCD HV0/HV1，Socket 有 PMIC 电压设置。MC PLL 帮助标明 17.5 mV 每码。 | Setup 2276、2292、3062、10832 行，Socket 861–865 行，Platform 4173 行。各轨按原名记录，VDD2、VCCSA 和 TX VDDQ 暂缺独立字段。 |
| 内存时序 | 包括 tCL、读写 tRCD、tRP、tRAS、tRFC、tREFI、命令率及次三级时序。ASUS 可见回调字符串与隐藏数值题有独立选择子；Socket 使用另一份存储。 | Setup 10878、10884、10922、10950 行，Socket 916–932 行。Socket 的 Memory Overclocking Menu 父级入口有恒真抑制，内存训练结果待实测。 |
| Mesh、Ring 与 Uncore | 两个 Compute Die 与南北 IOD 各有最小及最大倍频。两个 Compute Die 各有手动、Adaptive 及偏移电压组。RING PLL 是单独字段。 | Setup 1777–1867、2030–2155、3054 行，Platform 4075 行。Intel Mesh 手动/Adaptive 数值上限为 2000 mV，帮助列 2050 mV。南北 IOD 的独立 Mesh 电压待证。 |
| DIGI+ VRM | LLC 为 16 位枚举，Auto 编码 255、Level 1–8 编码 0–7。CPU、FAON、FIVRA、EHV 的固定频率为 800–1000 kHz，步进 50 kHz。 | Setup 2624、2638、2656、2664 行。CPU Current Capability 由百分比档位表示，实际关断电流和逐档负载线阻值待实测。 |
| VCCIN / FIVR | ASUS VccIn 的显示受 SVID 控制。Platform 在启用 SVID 时提供 0–3000 mV 数值，关闭 SVID 时另有 VID 字段。Vcore 1.8V IN 和 FIVRA 1.8V IN 各自有模式与数值。 | Setup 2302、2478、2920、2924 行，Platform 4155 行。不同域的物理关系及 VCCIN_AUX 暂缺证据。 |
| 平台功能 | 包括 VMX、VT-d 相关策略、Above 4G、ReBAR、SR-IOV、七槽拆分、C-state、逻辑处理器、Q-Fan、来电恢复、F1、串口/BMC 及 Secure Boot 模式。 | Server Mgmt 28、39 行，Setup 19033、19044、20528、20630、21746、37129、37335 行。Above 4G 在两层恒真条件下被隐藏。Secure Boot 状态、独立 CSM/VT-d 开关及实际分配的 PCIe 通道数待证。 |

ASUS 的槽位规格随 CPU 而变。Xeon 690/670/650 使用七槽时的上限依次为 x16/x16/x16/x16/x16/x8/x16；Xeon 630 对应 x16/x0/x16/x0/x16/x0/x16。CPU 风扇控制题受 BMC 状态条件制约，系列手册也说明启用板载 BMC 后主机 Q-Fan 入口会隐藏。[型号规格](https://www.asus.com/us/motherboards-components/motherboards/workstation/pro-ws-w890e-sage-se/techspec/) · [W890 BIOS 手册第 70 页](https://dlcdnets.asus.com/pub/ASUS/mb/13MANUAL/E27690_Intel_W890_Series_BIOS_manual_EM_WEB.pdf#page=70)

## 默认值与三个不同的 Setup 声明

0603 有 17 组 IFR 标准与制造默认类声明。三个相同的 StdDefaults 记录各包含 50 个具名子记录。可直接从 CAP 读取两份，另一份位于双层 LZMA 压缩之内。工具识别的 153 条 NVAR 内没有独立命名的 MfgDefaults 记录。未知的实机活动变量和上电后的最终值在 [板级元数据](board.yaml) 中保存为 null。

| 表单或镜像对象 | 变量与长度 | 复核结果 |
|---|---|---|
| 主 Setup、Platform Config、Event Logs | 同 GUID 的 buffer 型 Setup，459 字节 | 工厂 Setup 的 459 字节及完整名称匹配。 |
| FSP UPD Configuration | 同 GUID 的 EFI 型 Setup，891 字节 | 类声明与工厂同名记录相差 432 字节，工厂值未知。 |
| Platform Config、Socket Config | 同 GUID 的 EFI 型 IntelSetup，891 字节 | 工厂另有同名同长的 IntelSetup。在 0x170，工厂 Setup 为 0，IntelSetup 为 1。FSP 与 Platform 的 Gen5 Link Degradation 都引用 0x170。 |
| Recovery | 另一 GUID 的 buffer 型 Setup，7 字节 | FormSet 为 Recovery，Form 1 的标题为 Flashing...。另一英语包有 Select Storage Device，属于单独注册。 |

[代码绑定补录](maps/runtime-bindings.json)包含五个 FSP 题目。解压 PE 中的注册调用将英文字符串包和表单包传入同一组包函数。补录保留各题的菜单、变量声明、条件和枚举，并记录 Recovery 渲染的纠正依据。实机上是否执行这些注册、何处提供 891 字节 FSP Setup，现有镜像无法回答。

ASUS User Profile 表单有 8 个槽位。加载和保存的选择子分别是 0x156 和 0x155。已定位读取档名的 DXE 代码与内置数据前缀，完整落盘对象、校验规则、跨版兼容性和 OC 失败后的自动回退次数均待实证。单通道 Safe Boot 与内存 I/O Health Check 的重试字段分属各自功能。[板级元数据](board.yaml)

## 两款 0603 的身份核验

| 原厂精确型号 | FlashBack 短名 | 官方 ZIP SHA-256 | 原厂 CAP SHA-256 |
|---|---|---|---|
| Pro WS W890E-SAGE SE | A5709.CAP | 5bad35967954afb2f10123828e3698c1f36b413b21ce127f15778ed424997df8 | c7b12934cd0904a9cd4cfca53f656931bd5164e3bc30b99b043c2c2cb39a92d1 |
| Pro WS W890-SAGE | A5710.CAP | 4a09919476a7bc8502dc49602751814b986a53697a15a60dfd1581ead5c0c346 | 405a62348e8cba330254e9fd2f4130224a0ce34287859e0014894816b5c6572e |

本板公开规格列有 EzFlash、USB BIOS FlashBack 与 CrashFree BIOS 3。板载 AST2600 支持带外管理，另有单独分发的 BMC 固件。BMC 直接更新主 BIOS、AFU、FPT、外部编程器的本型号接收条件缺少实板验证。[E 型产品页](https://www.asus.com/us/motherboards-components/motherboards/workstation/pro-ws-w890e-sage-se/) · [E 型规格](https://www.asus.com/us/motherboards-components/motherboards/workstation/pro-ws-w890e-sage-se/techspec/) · [非 E 型 BIOS 支持页](https://www.asus.com/motherboards-components/motherboards/workstation/pro-ws-w890-sage/helpdesk_bios?model2Name=Pro-WS-W890-SAGE)
