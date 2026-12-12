# 06. 分阶段迭代路线图与 AI 代理 + GPT 6.3 Astra 协作治理规范

> **设计原则**：**先建安全网与验证标尺，再动引擎内核**。每一次迭代都必须产出可运行、可自动验证、可由 **GPT 6.3 Astra** 完整审计、且附带“一页通俗中文决策卡”给项目主的明确交付物。

---

## 一、目标目录与模块化工程结构（Option C 落地蓝图）

待 ADR-001 ~ ADR-005 确认后，`HotcocoServerCore/` 将演进为以下双层 Gradle 9.8 + Java 25 多模块工程：

```text
HotcocoServerCore/
├── README.md
├── LICENSE-GPLv3                         # Layer 2 宿主与发行物 GPLv3 协议
├── NOTICE-UPSTREAM.md                    # Paper / Folia / Canvas / Lithium / AC 上游署名台账
├── docs/                                 # 调研、ADR 与架构设计文档
├── hotcoco-spi/                          # [Layer 1 · MIT · 零NMS依赖] 稳定跨版本核心 SPI 契约接口
├── hotcoco-scheduler/                    # [Layer 1 · MIT · 纯Java 25] 双模式(Barrier/Async) + Affinity + 弹性CPU预算调度器
├── hotcoco-redstone/                     # [Layer 1 · MIT · 纯Java 25] 原版红石还原策略、边界协调器与可插拔WireEvaluator
├── hotcoco-compat/                       # [Layer 1 · MIT · 纯Java 25] 启动期ASM字节码静态体检 + Tier A/B/C 三模式兼容引擎
├── hotcoco-telemetry/                    # [Layer 1 · MIT · 纯Java 25] HDR直方图、JFR插件CPU归因、Prometheus/OTLP、AI快照
├── hotcoco-verification/                 # [验证引擎] ArchUnit、Lincheck、JCStress、GameTest红石包、Vanilla 26.2差分Oracle
└── hotcoco-host/                         # [Layer 2 · GPLv3 · Paperweight 2.0] 基于 Folia@ver/26.2.x 的薄层宿主与极简接线补丁
    ├── build.gradle.kts
    ├── hotcoco-api/
    └── hotcoco-server/
        ├── minecraft-patches/            # 每文件极简钩子（门禁：单钩子逻辑 <= 30 行，严禁写业务逻辑）
        └── paper-patches/
```

---

## 二、分阶段迭代计划（Iteration 0 → Iteration 6）

### Iteration 0（当前已完成）：全栈深度调研与架构蓝图
- **交付物**：[README.md](../README.md) 与 `docs/00` ~ `docs/06` + [ASTRA_REVIEW_BRIEF.md](./ASTRA_REVIEW_BRIEF.md)。
- **出口门禁**：项目主与 **GPT 6.3 Astra** 审查并拍板 **ADR-001 ~ ADR-005**。

### Iteration 1（Phase 0 — 安全网先行）：JDK 25 基座 + 6 层验证骨架 + 26.2 可启动核心
- **目标**：不写任何高风险性能优化，先搭出合法合规、可启动、带实证测试标尺的 26.2 工程基座。
- **核心任务**：
  1. 落实 GPLv3 / MIT 双层许可证与上游署名台账；升级开发/CI 环境至 **OpenJDK 25 LTS** + Gradle 9.8 + `paperweight-patcher 2.0`。
  2. 初始化 `hotcoco-host`（锚定 `PaperMC/Folia@ver/26.2.x`）并**向后移植 `ver/26.3.x` 稳定性修复**（地图/玩家保存、`ConcurrentHashMap`、`#393`、`#495`）与 **P0 安全修复**（`#454`, `#520`）。
  3. **撤销 `0003-Fix-tests-by-removing-them.patch`**，全面恢复 Paper ~7,485 个 JUnit 测试。
  4. 建立 **L1（ArchUnit + ErrorProne/NullAway + 严格 `TickThread` 断言）**、**L3（区域化改造的 Mojang 原生 `net.minecraft.gametest.Main` + 首批红石机关 `.nbt` 测试包）**与 **L4（官方 Vanilla 26.2 服务端逐刻差分对拍 Oracle 原型）**。
- **验收标准**：成功产出可进服的 `hotcoco-paperclip-26.2.jar`；CI 跑通 L1 + L2 + L3 + L4 基线报告（明确列出尚未修复的红石差异基线清单）。

### Iteration 2（Phase 1 — 锁核弹清零与观测先行）：可观测性 + Folia 四大瓶颈根治
- **目标**：先装上“仪表盘”，再用数据验证消除 Folia 最致命的 4 个锁与卡顿核弹。
- **核心任务**：
  1. 从零构建 `hotcoco-telemetry`（每区域 HDR MSPT/Lateness 直方图、热点探测器、JDK 25 JFR JEP 509/518/520 插件 CPU 与锁争用归因、Prometheus/OTLP + Spark 恢复 + AI JSON 诊断快照）及 `VarHandle` 无锁热重载配置框架。
  2. 根治四大实测瓶颈：
     - `PoiManager` `villageDistanceTracker` 读写分离/快照消除 31–36% 锁阻塞（`Folia#530`）；
     - `ThreadedRegionizer` 细粒度每区域/`ReentrantAreaLock` 锁（`Folia#291`）；
     - `Connection.syncAfterConfigurationChange()` 超时异步化（`Folia#474`）；
     - 虚拟线程按 UUID 串行化异步玩家存盘（`Folia#327`）+ 无锁 `RegionFileStorage` 文件句柄缓存 + 恢复每刻 Netty Flush 合并。
- **验收标准**：L5 `Lincheck` 证明新锁与无锁结构无竞态；对比原版 Folia 26.2 压测，`PoiManager` 锁阻塞 <1%，下线存盘停顿归零。

### Iteration 3（Phase 2 — 原版红石全还原里程碑）：`hotcoco-redstone` + 双模式同步引擎
- **目标**：实现 **L4 官方 Vanilla 26.2 差分对拍 0 差异** 的核心里程碑！
- **核心任务**：
  1. 修复全部 Folia 26.2 源码红石 Bug：`LevelChunkTicks.offsetTicks()` 保留 `TickPriority`、归并排序 `redstoneUpdateInfos`、保护边界 `blockEvents`、重写 Patch `0004` 消除 25 格边界静默丢更新、修复 `#470`（音符盒）、`#531`（玩家包 FIFO）、`#441`（传送保动量）、`#545`（跨维环境属性）。
  2. 剥离 Paper/CraftBukkit 破坏层（`VANILLA_TECHNICAL` 策略默认启用）：无监听器事件快路径旁路、原版 `PistonBaseBlock` 顺序、原版 `Entity.handlePortal()` 时机、**Lithium 风格 `LithiumStackList` 替换 Aikar 漏斗补丁**、每实体独立 `RandomSource`、全套原版技术向配置预设。
  3. 在 `hotcoco-scheduler` 中实现 **双模式同步引擎**（`BARRIER_SYNC` 确定性跨区/跨维传送门与末影珍珠加载器移交，恢复 26.2 完整生存区块加载；`INDEPENDENT_ASYNC` + 传送门耦合区域组），并内置 `microTiming` 区域安全诊断。
- **验收标准**：L3（`--verify=true` 100× 旋转）与 **L4（官方 Vanilla 26.2 差分 Oracle）在完整生电测试集（含 0-tick/QC/BUD/复制机/世吞/传送门&珍珠加载/1.21.9 置物架铜傀儡/26.2 硫磺魔方&强效硫磺间歇泉）上达成 0 差异通过！**

### Iteration 4（Phase 3 — 极致弹性多线程与 Java 25 硬件压榨）：`hotcoco-scheduler` 完整版
- **目标**：让多核 CPU 在分散服与热点服下均被安全榨干。
- **核心任务**：
  1. 完整实现 `hotcoco-scheduler`：Canvas 风格 `AFFINITY` 亲和度调度 + 中途任务排空 + 逾期窃取 + Linux 物理 P 核绑定 + **水位驱动弹性 CPU 预算控制器**（按 `p95 MSPT` 动态在区域刻与 ChunkGen/异步池间调配算力）+ 128B 防伪共享。
  2. 热点区域 Tier 1 子并行：后置不可变快照并行实体追踪 + 广播包单次序列化共享 `ByteBuf`。
  3. Java 25 底层全开：`PaperMC/crumple` FFM 化 + Netty 4.2 `AdaptiveByteBufAllocator`/加固 `io_uring` + VectorX 风格 SIMD 地形/位存储/地图 + FerriteCore `FastMap` + SparklyPaper 活跃集 `EntityScheduler` + Leyden AOT 预热脚本 + 默认 JDK 25 ZGC/Shenandoah + JEP 519 启动模版。
- **验收标准**：L5（Lincheck + jcstress + 区域混沌模糊测试 0 死锁）+ L6（SoulFire 200 假人分散 & 150 假人主城压测 + JMH 微基准）全部达标，并确认 L4 原版红石差分仍为 0 差异！

### Iteration 5（Phase 4 — 插件生态大一统）：`hotcoco-compat` 三层分级兼容引擎
- **目标**：在 0 存档腐败红线下，让尽可能多的 Bukkit/Spigot/Paper 插件开箱可用。
- **核心任务**：
  1. **Tier A 原生补齐**：异步 `BukkitScheduler` 桥接与 `delay<=0` 钳位、Canvas 风格 `createWorld`/`unloadWorldAsync`、线程安全 Scoreboards/Teams/BossBars、Map 锁、World PDC 锁、`ServerPreShutdownEvent`（修 `#353`）、`PlayerTeleportEvent`/`PlayerChangedWorldEvent`（修 `#490`/`#546`）、`getRespawnLocationAsync()`、修复 `PaperLib` 26.x 探测兼容。
  2. **Tier B 有界同步原语与加载期 ASM 桥接**：规范序多区域 `tryLock`、带阿姆达尔归因预算的刻边界安全点屏障、类加载期安全 void/实体调用自动重写。
  3. **Tier C 启动期字节码体检与三模式隔离**：`NATIVE_PARALLEL` / `EVENT_SERIALIZED` / `GLOBAL_BARRIER_LEGACY` + 老 Spigot-NMS 硬拦截提示 + 严堵 Unchecked `Player` 静默竞态。
- **验收标准**：主流 30+ 热门插件自动化冒烟与多区域并发压测矩阵（覆盖 PacketEvents/ViaVersion/LuckPerms/WorldEdit/WorldGuard/VaultUnlocked/EssentialsX/MythicMobs/Citizens 等）0 静默坏档、0 死锁。

### Iteration 6（Phase 5 — S 级生产韧性与高阶能力）
- **核心任务**：
  1. **三级区域故障隔离与玩家安全疏散**（单区异常/超时仅隔离该区并转移玩家，健康区持续 20 TPS）。
  2. **按世界/坐标动态 Policy Profiles**（`VANILLA_TECHNICAL` / `SURVIVAL_SCALE` / `LOBBY_HUB`）在线热切换 + `SURVIVAL_SCALE` 拥挤区紧急 3×3 锁子分片逃生舱。
  3. **可插拔世界存储**（`ANVIL_ZSTD` 默认、`ECC_COW`/`BLINEAR_V3` 带 CRC32C、`POLAR_INMEM` 大厅模板 + 离线校验转换器）。
  4. **Velocity 4.0 + Transfer Packet 两阶段零停机滚动更新（`/hotcoco drain`）+ 运行期插件熔断器**。

---

## 三、风险分级 PR 门禁与 GPT 6.3 Astra 审查机制

每次迭代结束，所有改动按风险分级通过强制 CI 门禁，自动打包 **PR 证据包（Evidence Bundle）** 提交给 **GPT 6.3 Astra** 审查：

| 风险级别 | 涉及模块 | 强制 CI 门禁 | 审查与放行机制 |
| :---: | :--- | :--- | :--- |
| **Tier 0（低）** | 文档、配置 Schema、日志/指标、只读管理命令 | L1 + L2 | Astra 快速审计 |
| **Tier 1（中）** | 玩法/红石修复、Bukkit/Paper API、安全护栏、存储编解码 | L1 + L2 + L3（`--verify`）+ L4（Vanilla 26.2 差分 = 0） | Astra 深度审查 + 项目主中文决策卡签字 |
| **Tier 2（高危）** | `hotcoco-scheduler`、区域锁/刻屏障、Netty 管道、ASM 字节码桥、区块 I/O | **全套 L1–L6**（含 Lincheck + 区域混沌测试 + SoulFire + JMH 对比） | Astra 对抗式并发与不变量审计 + 灰度浸泡测试 |

### GPT 6.3 Astra 强制审查红线清单
1. **防作弊检查**：编码代理是否以任何理由弱化、跳过、注释或删除了已有测试、ArchUnit 规则、GameTest 断言或 L4 差分校验？（无正当理由直接一票否决）
2. **并发不变量检查**：所有跨线程共享可变状态是否均有严格证明（区域独占 `TickThread.ensureTickThread`、不可变快照或 Lincheck 证明）？刻线程是否 100% 零无界阻塞？
3. **补丁卫生检查**：Layer 2 `.patch` 文件是否遵守“每文件补丁、全限定类名不改 `import`、逻辑 ≤30 行全部委托给 Layer 1 SPI”的纪律？
4. **向项目主交付一页白话中文决策卡**：说明“改了什么、L1–L6 实测通过情况、性能/内存变化、已知权衡点、一键回滚方式”。
