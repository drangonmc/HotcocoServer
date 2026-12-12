# HotcocoServerCore — Minecraft 26.2 下一代多线程原版兼容服务端核心

> **当前阶段**：Iteration 0（全栈深度技术调研、缺陷与优化全景盘点、架构蓝图设计）  
> **目标版本**：Minecraft Java Edition **26.2 ("Chaos Cubed")** · **Java 25 LTS**  
> **开发协作模式**：项目主（非 Java 背景）+ AI 编码代理集群 + **GPT 6.3 Astra** 逐轮架构与代码审查

---

## 项目愿景与核心目标

`HotcocoServerCore` 旨在打造一个面向 **Minecraft 26.2** 的高性能、高可扩展、高兼容服务端核心，重点突破现有 Paper / Folia 生态的四大长期痛点：

1. **原版红石与技术向生电特性完整还原**：以 Folia 区域化多线程思想为基础，彻底修复 Paper、CraftBukkit 与 Folia 破坏原版红石（0-tick、QC/BUD、二极管优先级、区块边界截断、刷沙/刷铁轨/刷 TNT、跨维度传送门与末影珍珠加载器、26.2 硫磺方块/强效硫磺与幽匿联动等）的根因。
2. **最大化 Bukkit / Spigot / Paper 插件 API 兼容**：在绝不牺牲数据一致性、不禁用线程安全校验的前提下，通过原生线程安全重写 + 有界安全点屏障 + 启动期字节码静态审计与三模式隔离，尽可能让主流与遗留插件正常运行。
3. **最灵活的多线程与硬件资源调配**：消除 Folia 实测锁争用瓶颈，引入硬件亲和度调度、热点区域子并行（Entity Tracker / 网络序列化 / 异步路径与刷怪预计算）、水位驱动弹性线程池控制器，以及 Java 25 原生能力（JEP 519 紧凑对象头、分代 ZGC/Shenandoah、SIMD Vector API、FFM 零拷贝原生压缩加密、Netty 4.2 `io_uring`）。
4. **超越常规核心的 S 级生产能力**：原版安全的协议与反区域合并攻击加固、内建每区域 HDR 延迟直方图与 JDK 25 JFR 插件级 CPU 归因、区域故障隔离与安全玩家疏散、可插拔世界存储、按世界/区域动态策略配置文件，以及专为“非 Java 项目主 + AI 迭代”打造的 **6 层自动化实证验证金字塔**。

---

## 一句话通俗结论（给项目主）

经过对 2026 年 12 月最新技术生态、GitHub 实测代码规模与 `PaperMC/Folia`（`ver/26.2.x`）源码的一手调研，我们得出一项最核心的架构结论：

- **纯从零手写整个 MC 26.2 + Bukkit/Paper 核心（Option A）在工程与法律上均不可行**：原版 MC 26.2 + Paper API + CraftBukkit + Folia 总规模达 **约 8,463 个 Java 文件 + 1,025 个补丁（近 90–100 万行代码）**。即便是 380 位人类开发者历时 28 个月编写的 Rust 核心 PumpkinMC，至今仍未修好活塞与侦测器，且其 Bukkit 兼容桥（PatchBukkit）最终不得不内嵌 JVM 启动一个完整的 Paper 服务端。此外，用大模型做“洁净室重写”还存在极高的版权污染风险。
- **最佳实践是 Option C —— 双层模块化混合架构（核心引擎从零构建 + 薄层 Folia 26.2 宿主集成）**：
  - **Layer 1（真正从零编写的纯 Java 25 引擎模块）**：`hotcoco-spi`、`hotcoco-scheduler`（弹性 CPU/亲和度调度器）、`hotcoco-redstone`（原版红石还原与边界协调引擎）、`hotcoco-compat`（三层插件兼容与字节码审计引擎）、`hotcoco-telemetry`（观测与热点诊断）。代码完全原创、结构清爽、零 Mojang 代码耦合，极度适合 AI 代理高质量开发、JCStress/JUnit 自动化验证与 **GPT 6.3 Astra** 逐行审查。
  - **Layer 2（薄层 Folia 26.2 Paperweight 2.0 宿主核心）**：基于 `PaperMC/Folia@ver/26.2.x` 与 Mojang 26.1+ 已去混淆源码，仅保留极薄的接线补丁（严格遵守每文件补丁、零业务逻辑塞入 `.patch` 的纪律），第 1 周即可产出合法合规（Paperclip 分发）、可进服游玩、100% 兼容 26.2 协议与原版基线的服务端！

---

## 文档目录导航

| 文档 | 内容摘要 | 适合读者 |
| :--- | :--- | :--- |
| [00-executive-summary-and-decisions.md](./docs/00-executive-summary-and-decisions.md) | 两大核心工程矛盾剖析、Option A/B/C 全面对比矩阵、许可证（MIT vs GPLv3）合规审计，以及 **5 项待拍板架构决策（ADR-001 ~ ADR-005）** | **项目主必读** · GPT 6.3 Astra |
| [01-mc26.2-and-folia-baseline.md](./docs/01-mc26.2-and-folia-baseline.md) | Minecraft 26.1/26.2（Chaos Cubed）全量技术基线、Java 25、Mojang 去混淆影响、世界目录大改、Paper Hard-Fork 与 Folia `ver/26.2.x` 现状与未修复问题清单 | 架构师 · GPT 6.3 Astra |
| [02-vanilla-redstone-parity-audit.md](./docs/02-vanilla-redstone-parity-audit.md) | Paper/CraftBukkit/Folia 破坏原版红石的**全量分级审计**（含 `ver/26.2.x` 源码级实测未修复 Bug：`LevelChunkTicks.offsetTicks()` 清空 `TickPriority` 等）、多线程与 100% 原版的数学边界、双模式同步架构设计 | 核心开发 · 生电测试 · Astra |
| [03-plugin-api-compatibility-matrix.md](./docs/03-plugin-api-compatibility-matrix.md) | Folia 1,162 个区域锁定 API 盘点、Unchecked `Player` 静默竞态、`PaperLib` 26.x 回退 Bug、主流插件现状，以及 **Tier A/B/C 三层分级兼容引擎** 设计 | 插件生态 · 核心开发 · Astra |
| [04-multithreading-and-cpu-optimization.md](./docs/04-multithreading-and-cpu-optimization.md) | Folia 四大实测锁与卡顿瓶颈（含 `PoiManager` 31–36% 锁阻塞）、热点区域子并行可行性、硬件亲和度与弹性 CPU 控制器、Java 25 JEP 深度利用，以及 **Tier 1/2/3 原版安全优化总表** | 性能架构 · 运维调优 · Astra |
| [05-security-observability-and-qa.md](./docs/05-security-observability-and-qa.md) | 原版安全反攻击与反 Folia 区域合并 DoS、JDK 25 JFR + Prometheus 可观测性、**6 层自动化实证验证金字塔**（含官方 Vanilla 26.2 差分对拍 Oracle），以及 S 级高阶特性蓝图 | 安全 · QA · 项目主 · Astra |
| [06-roadmap-and-iteration-plan.md](./docs/06-roadmap-and-iteration-plan.md) | Phase 0（安全网先行）至 Phase 4 分阶段迭代路线图、风险分级 PR 门禁，以及 AI 编码代理 + GPT 6.3 Astra 协作工作流规范 | **项目主必读** · 开发排期 |
| [ASTRA_REVIEW_BRIEF.md](./docs/ASTRA_REVIEW_BRIEF.md) | 致 **GPT 6.3 Astra** 的 Iteration 0 架构审查交接简报与 8 项关键攻防质疑点 | **GPT 6.3 Astra 专用** |

---

## 本轮（Iteration 0）全量盘点速览：需要完善 vs 需要优化

### 一、必须完善与修复的功能/正确性缺口（Correctness & Parity Gaps）
- **Folia 26.2 源码级实测 Bug（已核验代码行）**：
  - `LevelChunkTicks.offsetTicks()` 调用 4 参数构造器，区域合并时将所有计划刻 `TickPriority`（中继器 `-3/-2/-1`、比较器 `-1`）**静默重置为 `NORMAL`**！
  - `0004-Prevent-block-updates-in-non-loaded-or-non-owned-chu.patch` 在非拥有/未加载区块 **25 格半径内静默丢弃**方块更新、形状更新、充能铁轨与红石粉连接。
  - `RegionizedWorldData.merge()` 合并红石火把燃尽队列 `redstoneUpdateInfos` 未按时间戳重排；`split()` 明确注释直接丢弃卸载区块的待执行 `blockEvents`（活塞/音符盒）。
  - `0003-Fix-tests-by-removing-them.patch` 直接跳过测试而非修复测试。
- **Paper/CraftBukkit 底层原版红石破坏**：
  - `BlockPhysicsEvent` 破坏同刻门更新（`Paper#12114`）；`PistonBaseBlock` 在 `allow-piston-duplication: false` 时篡改方块清除顺序；CraftBukkit 将非玩家 `Entity.handlePortal()` 推迟至 `postTick()`；Aikar `0031-Optimize-Hoppers` 1.12 碰撞箱与 `setChanged()` 抑制；共享实体 `RandomSource`；`spigot.yml` 默认 `max-tnt-per-tick: 100`、`entity-activation-range` 冻结远处掉落物/矿车、`delay-chunk-unloads-by: 10s` 等。
- **26.2 与 1.21.9+ 叠加致命缺口**：
  - 1.21.9 移除了永久出生点区块，而 Folia 同时破坏了 **下界传送门区块加载器**（`#198` 异步延迟 + 非玩家实体建门、`#469` 跨维正反馈崩服）与 **末影珍珠区块加载器**（`#318` 直接移除注册逻辑），导致 MC 26.2 Folia 下**零原版生存区块加载手段**。
  - 26.2 新增 **强效硫磺间歇泉 → 幽匿感测体** 存在 `redstoneTime` 与 `globalGameTime` 时钟撕裂问题。
- **Folia API 与命令大面积缺失**：
  - 禁用 24–25 条原版命令；`Scoreboard`、`createWorld`/`unloadWorld`、`BukkitScheduler`（含异步接口）、`Entity#teleport` 全部报错；`Player` 对象缺少线程检查导致静默竞态；`onDisable()` 在 `TickRegionScheduler` 停机后才执行（`#353`）；`PlayerTeleportEvent` / `PlayerChangedWorldEvent` 缺失（`#490`, `#546`）；`ver/26.2.x` 已于 2026 年 11 月 EOL，需向后移植 `ver/26.3.x` 已修复的地图自动保存（`#372`/`#540`）、玩家保存、并发集合等修复补丁。

### 二、必须优化的性能与资源调度瓶颈（Performance & Resource Gaps）
- **锁争用“核弹”**：
  - `Folia#530`（2026 年 10–12 月实测）：`PoiManager` 的 `synchronized (this.villageDistanceTracker)` 导致 44 线程服 **31–36% 的活跃区域刻时间陷入阻塞**（20:1 锁护航效应）。
  - `Folia#291`：每世界全局 `ThreadedRegionizer` 锁在鞘翅跑图/RTP 时阻塞全服所有区域线程。
  - `Folia#474`：`Connection.syncAfterConfigurationChange()` 无超时同步阻塞导致全局区域卡死 5–30 秒。
  - `Folia#327`：玩家下线在区域线程同步写盘 `PlayerDataStorage.save()`，造成最高 5.26 秒卡顿。
  - Vanilla `RegionFileStorage` 256 项全局同步 LRU 缓存在大范围 RTP 时剧烈抖动。
- **网络与热点瓶颈**：
  - Folia 回退了原版/Paper 的每刻 Netty Flush 合并机制，退化为逐包 `flush` 系统调用风暴。
  - 单区域热点问题（主城/活动/大型红石基地 100+ 玩家坍缩至 1 核，Folia 500 假人压测跌至 4.40 TPS）：需通过**只读快照后置并行实体追踪 + 广播包单次序列化 + 可选子区域分片**破解。
- **静态线程池僵化 & Java 25 潜能未释放**：
  - 需用 **Canvas Affinity 亲和度 + 中途任务排空 + 水位驱动弹性 CPU 预算控制器** 取代固定配比静态线程池，并全面启用 Java 25 **JEP 519 紧凑对象头**、**分代 ZGC / 分代 Shenandoah**、**JEP 508 SIMD 世界生成/位存储**、**JEP 454 FFM 原生 `libdeflate`/OpenSSL**、**Netty 4.2 `AdaptiveByteBufAllocator`/`io_uring`** 与 **Leyden AOT 预热缓存**。

---

## 下一步行动

请项目主与 **GPT 6.3 Astra** 审阅 [00-executive-summary-and-decisions.md](./docs/00-executive-summary-and-decisions.md) 中的 **5 项关键决策（ADR-001 ~ ADR-005）** 与 [ASTRA_REVIEW_BRIEF.md](./docs/ASTRA_REVIEW_BRIEF.md)。一旦架构路线拍板，Iteration 1 将立即启动 **Phase 0（JDK 25 + Paperweight 2.0 工程基座 + 自动化测试与 Vanilla 26.2 差分对拍安全网）**。
