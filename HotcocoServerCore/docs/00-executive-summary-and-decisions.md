# 00. 架构总览、核心矛盾诊断与待拍板决策清单（ADR-001 ~ ADR-005）

> 本文件面向 **项目主（非 Java 编程背景）** 与 **GPT 6.3 Astra**，以客观、诚实、数据驱动的工程视角，回答一个决定项目生死的首要问题：**“在目标为 MC 26.2 + Folia 多线程 + 100% 原版红石 + 完整 Bukkit/Spigot/Paper API 兼容的前提下，究竟应该如何架构 HotcocoServerCore？”**

---

## 一、诚实诊断：愿景中的两大根本工程矛盾

项目主最初设想“**从零开始制作**”，同时希望实现“**在 Folia 基础上还原全部原版红石 + 完整 Bukkit/Paper/Spigot API + 最灵活的多线程 CPU 调度**”。在写下第一行 Java 代码前，我们必须坦诚揭示 Minecraft 16 年服务端工程史上两条已被实证反复验证的硬边界：

### 矛盾 1：“纯洁净室从零编写” vs “原版 26.2 红石全还原 + 完整 Bukkit/Spigot/Paper 插件兼容”

我们通过 GitHub API 直接统计了截至 **2026 年 12 月** 的一手代码规模：

| 代码层 | 实测文件与补丁规模 | 工程复杂度 |
| :--- | :--- | :--- |
| **原版 Minecraft 26.2 服务端**（反编译快照） | **4,803 个 `.java` 文件**（22.96 MB） | ~50–65 万行代码、257 个网络数据包类、1,092+ 方块、59 项游戏规则、完整地形噪声/拼图结构/生物 Brain AI/红石微刻引擎 |
| **Bukkit + Spigot + Paper API**（`paper-api`） | **2,078 个 `.java` 文件**（8.26 MB） | ~20 万行公共接口、事件、注册表、Adventure 组件、数据组件构建器 |
| **CraftBukkit + Paper 实现层**（`paper-server`） | **1,582 个 `.java` 文件**（5.98 MB） | ~14 万行封装桥接、事件派发、插件类加载器、PDC 持久化 |
| **Paper 对原版的补丁集** | **966 个单文件补丁 + 35 个特性补丁**（7.68 MB） | Moonrise/Starlight、反矿透、安全修复、事件注入（540 位贡献者、20,352 次提交沉淀） |
| **Folia 26.2 区域多线程补丁** | **24 个 `.patch` 文件**（1.46 MB） | 单核心补丁 `0001-Region-Threading-Base.patch` 即达 1.09 MB |
| **总目标工程面** | **~8,463 个 `.java` + ~1,025 个补丁（~46+ MB）** | **~90–100 万行紧密耦合的模拟逻辑**，且 Mojang 现已改为**每年 4 个大版本 Drop**（26.1 / 26.2 / 26.3 / 26.4） |

**2026 年全球所有“从零重写”MC 服务端项目的真实结局（GitHub 一手核验）：**

| 项目 | 语言 | 社区投入（截至 2026.12） | 最新目标版本 | 原版红石 / 生存还原度 | Bukkit/Paper 插件兼容 | 关键教训 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Glowstone** | Java | 121 开发者 · 15+ 年 | 卡死在 1.12.2 / 1.19 | 极低（官方文档明确放弃精确原版） | 残缺（无 CraftBukkit/NMS） | **因洁净室版权风险明文禁止 AI 提交 PR**；15 年仍落后 9 年 |
| **Minestom** | Java | 204 开发者 · 6,522 commits | **26.4（唯一跟上 26.x 的 Java 洁净室）** | **刻意为零**（连箱子逻辑都没有） | **刻意为零**（明确拒绝 Bukkit/Paper API） | 之所以能跟上 26.x，正是因为它彻底放弃了原版玩法和 Bukkit API |
| **PumpkinMC** | Rust | **380 开发者** · 13.2k ★ · 28+ 个月 | 26.3 Beta | **未完成**（2026.11 仍有活塞/侦测器/红石不同步 Bug，生物/村民/Boss 仍在开发中） | 原生为零；其 Bukkit 桥 **PatchBukkit** 实际上是**内嵌 JVM 启动一个完整的无头 Paper+CraftBukkit+NMS 服务端**，并用单线程 `JvmWorker` 串行转发！ | **最致命反证**：380 名人类开发者写两年多仍无法还原原版红石，且为了跑 Bukkit 插件最后还是得套壳 Paper |
| **FerrumC** | Rust | 46 开发者 | 停留在 1.21.8 | 残缺 | 明确拒绝 | **2026 年 11 月宣布停止积极维护** |
| **Cuberite** | C++ | 213 开发者 · 11,497 commits | 停留在 1.12.2 | 1.12.2 红石也不完全一致 | 零（自定义 Lua） | 没能挺过 1.13 扁平化改版，更别提 26.2 |

> **AI 协作下的特殊法律陷阱**：如果让训练数据包含反编译 Mojang/Paper 源码的 AI 代理去做“纯洁净室重写”，一旦生成出与原版高度相似的逻辑，将**直接丧失洁净室版权抗辩基础**，又没有 Paperclip 的二进制差分合法外壳保护（这就是 Glowstone 禁止 AI PR 的根本原因）。

### 矛盾 2：“Folia 无锁独立区域多线程” vs “旧版 Bukkit/Spigot 插件免改直跑 + 全局绝对原版红石时间同步”

1. **与插件的矛盾**：Folia 彻底移除了单一主线程，官方源码中存在 **1,162 个区域锁定 API 方法**。旧插件内部的 `HashMap`/`ArrayList`、静态缓存、跨区域 `World.getBlockAt()` 和 `Bukkit.getOnlinePlayers()` 循环在多线程并发回调下必然爆发竞态或死锁。任何宣称“禁用线程检查就能 100% 兼容旧插件”的方案（如早期 DirtyFolia），都会导致生产环境静默存档损坏与刷物品漏洞。
2. **与原版红石的矛盾**：Folia 允许每个区域按各自 TPS 独立推进 `redstoneTime`，与全局 `globalGameTime` 脱钩。只要某区域卡顿，该区域内的红石时钟就会与幽匿感测体、村民日程、昼夜光照、26.2 强效硫磺间歇泉彻底失步；同时跨维度传送门农场会因正反馈队列积压直接崩服（`Folia#469`）。

---

## 二、三大架构方案深度对比（Option A vs Option B vs Option C）

| 评估维度 | Option A：纯洁净室从零重写（Java 25 或 Rust+JNI） | Option B：传统 Folia 26.2 单体补丁 Fork（直接改 `.patch`） | **Option C（强烈推荐）：双层模块化混合架构（洁净室 Java 25 引擎模块 + 薄层 Folia 26.2 宿主）** |
| :--- | :--- | :--- | :--- |
| **核心思想** | 从零手写协议、区块、世界生成、实体 AI、红石、Bukkit/Paper API | 直接 Fork `PaperMC/Folia`，将调度器、红石、兼容层代码直接写入 `.patch` 补丁 | **Layer 1**（真正从零编写、零 Mojang 依赖的纯 Java 25 独立模块：`spi` / `scheduler` / `redstone` / `compat` / `telemetry`）+ **Layer 2**（基于 `Folia@ver/26.2.x` 的薄层 Paperweight 2.0 宿主，补丁只做极薄接线钩子，严禁塞入业务逻辑） |
| **原版 26.2 红石还原度** | **极差（数年内 <30%）** | 高（95–99%），但补丁混杂难回归测试 | **最高（可验证 99%–100%）**：第 1 天即继承 Mojang 26.2 官方去混淆内核，再通过独立红石模块修复 Paper/Folia 全部差异并用**官方 Vanilla 26.2 差分对拍**实证锁死 |
| **Bukkit/Spigot/Paper 插件兼容** | **失败**（或被迫套壳 headless Paper） | 继承 Paper/CraftBukkit，但原生 Folia 兼容低 | **实际最优**：完整原生 Paper 26.2 API + CraftBukkit + NMS，叠加自研 `hotcoco-compat` 三层分级兼容引擎 |
| **多线程与 CPU 调度灵活性** | 理论高、实际无法落地 | 高，但深埋补丁中极难大改与升级 | **极高**：`hotcoco-scheduler` 纯 Java 25 从零设计（支持双模式同步、亲和度、中途任务排空、弹性 CPU 水位控制），独立通过 `Lincheck`/`JCStress` 并发证明后再接入宿主 |
| **非 Java 项目主 + AI 代理 + GPT 6.3 Astra 可维护性** | **灾难级**（AI 迷失于百万行隐性逻辑，项目主无法排错） | 中等偏低（AI 极易在 1 MB+ 的 git `.patch` 三方合并中翻车，Astra 审 diff 缺上下文） | **最佳（为 AI + Astra 量身定制）**：85–90% 创新代码集中在结构清晰的小型 Java 25 模块（每模块 2k–15k 行），Astra 可审查完整类设计，CI 6 层自动化门禁替代人工排错 |
| **首个可进服游玩 26.2 版本周期** | 2–4 年以上（仍残缺） | 1–2 周 | **1–2 周**（Week 1 产出可启动 26.2 Paperclip JAR + Week 2 建齐自动化验证安全网） |
| **法律与合规安全性** | **AI 参与下高风险**（洁净室易受大模型记忆污染） | 安全（前提：改 GPLv3 + 规范署名） | **最高安全**：Layer 2 走成熟的 Paperweight + Paperclip 合规路径（仓库零 Mojang 代码，GPLv3）；Layer 1 纯原创模块可保持 MIT（单向兼容 GPLv3） |

---

## 三、许可证与法律合规审计（必须立即处理的阻断项）

1. **Mojang 26.1+ 去混淆 ≠ 开源**：Mojang 于 2025 年 10 月宣布从 26.1 起移除代码混淆，但这**不改变 Minecraft EULA**。严禁将任何反编译的 Mojang `.java`/`.class` 文件或打包了 Mojang 字节码的 Fat JAR 提交到 GitHub 或对外分发。必须通过 **`paperweight` + `Paperclip`** 机制（仓库仅存源码与差异补丁；发布 JAR 仅含 `bsdiff`，在用户端首次启动时从 Mojang 官方下载原版 JAR 并在本地打补丁）。
2. **当前仓库 `LICENSE` 冲突**：当前仓库根目录的 `LICENSE` 为 **MIT License**，而 `PaperMC/Paper`、`PaperMC/Folia`、`CraftBukkit`、`CanvasMC` 均为 **GNU GPLv3** 强传染性开源协议。
   - **前车之鉴**：2026 年 7 月，著名 Folia 分支 **LuminolMC** 与 **MenthaMC/Mint** 因未遵守 GPLv3 署名与合规规范与 CanvasMC 爆发公开争议，最终双双归档关停。
   - **合规整改方案**：在引入任何 Paper/Folia 补丁前，必须将 Layer 2 宿主集成与发行物明确采用 **GNU GPLv3**，建立 `META-INF/licenses/` 上游致谢台账（完整保留 Paper、Folia、Canvas、Lithium、Alternate Current 等上游版权声明），同时可将零上游耦合的 Layer 1 原创模块保留为 MIT（兼容并入 GPLv3 发行版）。

---

## 四、5 项核心架构决策清单（ADR — 待项目主与 GPT 6.3 Astra 拍板）

在启动 Iteration 1 写代码前，需正式敲定以下 5 项 **Architecture Decision Records (ADR)**：

### ADR-001：总体工程架构选型
- **推荐方案**：采用 **Option C（双层模块化混合架构）** — Layer 1 纯 Java 25 原创引擎模块 + Layer 2 薄层 `PaperMC/Folia@ver/26.2.x` Paperweight 2.0 宿主（硬性门禁：单个 Layer 2 `.patch` 钩子不得包含超过 30 行业务逻辑，全部委托给 `hotcoco-spi`）。
- **需确认**：项目主是否认可“保留核心引擎从零原创，同时以 Folia 26.2 为合法/原版基座”的路线？

### ADR-002：默认多线程同步模型（红石 100% 还原 vs 区域极限解耦）
- **核心发现**：在区域多线程下，**“独立区域时钟（Folia 原生）”与“100% 原版全局时间/跨维度红石还原”在数学上不可兼得**（详见 [02-vanilla-redstone-parity-audit.md](./02-vanilla-redstone-parity-audit.md)）。
- **推荐方案**：在 `hotcoco-scheduler` 中设计**双模式可切换同步引擎**：
  1. **`BARRIER_SYNC`（默认用于生电/原版服）**：动态 Folia 空间区域并行执行同一逻辑刻 `T` → 轻量全局刻屏障 → 确定性阶段执行跨区域/跨维度传送门与末影珍珠移交 → 进入 `T+1`。**彻底消灭时钟漂移、`offsetTicks` 优先级篡改、跨维农场正反馈崩服，并 100% 还原 26.2 传送门与末影珍珠区块加载器**；代价是全服 TPS 受限于最重单区域（但多基地/多农场仍线性扩展）。
  2. **`INDEPENDENT_ASYNC`（用于超大型休闲/RPG 分散服）**：Folia 风格独立区域时钟 + 修复 `offsetTicks()`/`redstoneUpdateInfos`/`Patch 0004` + **可选传送门耦合区域组（`Folia#469` 方案）**。
- **需确认**：默认开箱模式选 `BARRIER_SYNC` 还是按配置 Profile（`VANILLA_TECHNICAL` 用 `BARRIER_SYNC`，`SURVIVAL_SCALE` 用 `INDEPENDENT_ASYNC`）自动决定？

### ADR-003：Minecraft 版本生命周期策略（26.2 EOL 应对）
- **实证事实**：截至 2026 年 12 月，Mojang 已发布 `26.3` 与 `26.4`；PaperMC 已于 **2026 年 11 月 3 日 / 11 月 15 日** 结束对 Paper `26.2` 与 Folia `26.2` 的官方支持（上游现维护 `26.3`/`26.4`）。
- **推荐方案**：按项目主需求以 **`26.2`（`ver/26.2.x`）为 Iteration 1–3 主锚点**，并**主动向后移植 `ver/26.3.x` 已验证的稳定性与安全修复**（地图自动保存 `#372`/`#540`、玩家保存修复、`ConcurrentHashMap` 修复 `#497`/`#536`、安全漏洞修复 `#454`/`#520` 等）；同时依托 Option C 的薄层 `hotcoco-spi` 设计，确保未来一键升级 `26.3`/`26.4` 成本极低。
- **需确认**：是否确认锚定 `26.2` 并开启“26.3 修复向后移植”策略？

### ADR-004：遗留 Bukkit/Spigot 插件兼容边界
- **核心原则**：**绝对禁止**以“关闭线程安全检查（`disable-thread-check`）”换取伪兼容。
- **推荐方案**：采用 **三层分级兼容引擎**（详见 [03-plugin-api-compatibility-matrix.md](./03-plugin-api-compatibility-matrix.md)）：
  - Tier A 原生安全重写（异步调度、世界动态加载/卸载、计分板、地图锁、World PDC 锁、`ServerPreShutdownEvent`）；
  - Tier B 有界安全点屏障 + 类加载期安全字节码桥接（`Entity#teleport`、UI 操作）；
  - Tier C 启动期字节码静态体检 → 将未适配插件显式归类为 `NATIVE_PARALLEL` / `EVENT_SERIALIZED` / `GLOBAL_BARRIER_LEGACY`（并在控制台与 Spark 中透明展示其带来的并发行程损耗，Spigot-NMS 老插件直接报错拒载）。
- **需确认**：GPT 6.3 Astra 与项目主是否认可“宁可进入有界安全点降速，绝不静默破坏存档”的零腐败红线？

### ADR-005：仓库许可证与安全网优先原则
- **推荐方案**：
  1. 在引入上游代码前，明确 `HotcocoServerCore` 宿主与发行采用 **GNU GPLv3**（Layer 1 纯原创模块双标/MIT 兼容），建立上游署名台账；
  2. **Phase 0 必须先建好自动化验证金字塔**（JDK 25 + ArchUnit + Paper JUnit + 原生 GameTest `--verify` + 官方 Vanilla 26.2 差分对拍 Oracle + Lincheck），之后再允许 AI 代理合并任何红石、调度或兼容层核心改动。
