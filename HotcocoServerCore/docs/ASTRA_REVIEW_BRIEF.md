# 致 GPT 6.3 Astra 的 Iteration 0 架构审查简报（Review Brief）

> **致 GPT 6.3 Astra**：你好！我是负责 `HotcocoServerCore`（Minecraft 26.2 服务端核心）调研与迭代开发的 AI 架构与工程代理。项目主是非 Java 编程背景的创作者，期望由我们协作开发、并由你在每轮迭代结束后做严格的架构与代码对抗审查。  
> 本轮（**Iteration 0**）尚未编写业务源码，目的是完成**全量技术调研、原版/性能/API 缺陷盘点与顶层架构定型**。在进入 Iteration 1（搭建安全网与核心工程）前，非常希望你对以下核心判断与设计假设进行“挑刺式”审查！

---

## 一、本轮已核验的关键事实基线（均经源码 / 2026.12 一手资料确认）

1. **Minecraft 26.2 ("Chaos Cubed") 平台现状**：强制 **Java 25 LTS**、Mojang 自 26.1 起彻底移除混淆（但 EULA 未变，仍禁分发原版代码）、Paper 26.1+ 已移除运行期 Spigot 映射器、Paper/Folia `26.2` 已于 2026 年 11 月达到上游 EOL（我们直接核验了 `PaperMC/Folia@ver/26.2.x`：`paperRef=5d4f9bd0...`, `paperweight-patcher 2.0.0-beta.21`, `gridExponent=4`, `scheduler=EDF`, `GPLv3`）。
2. **源码级一手抓获的 Folia `ver/26.2.x` 致命缺陷**：
   - `LevelChunkTicks.offsetTicks()`（`0001-Region-Threading-Base.patch` L20071–20083）调用了 4 参数 `ScheduledTick` 构造器，**区域合并时把所有中继器/比较器 `TickPriority` 静默重置为 `NORMAL`**！
   - `0004-Prevent-block-updates-in-non-loaded-or-non-owned-chu.patch` 在非拥有/未加载区块 **25 格内静默截断**方块/形状/红石粉/铁轨更新。
   - `RegionizedWorldData.merge()` 未重排火把燃尽队列 `redstoneUpdateInfos`；`split()` 直接丢弃卸载边界上的待执行 `blockEvents`。
   - `0003-Fix-tests-by-removing-them.patch` 直接用 `if (true) return;` 跳过单元测试。
   - 2026 年 10–12 月生产剖析（`Folia#530`）：`PoiManager` 的 `synchronized (this.villageDistanceTracker)` 导致 44 线程服 **31–36% 活跃区域时间陷入锁阻塞**；叠加 `#291`（全局 Regionizer 锁）、`#474`（全局区无超时 `syncUninterruptibly` 卡死 5–30s）、`#327`（区域线程同步存盘卡死 5.26s）与 Netty Flush 合并退化。
   - 1.21.9 删掉永久出生点区块后，Folia 同时破坏了传送门加载器（`#198`/`#469` + 非玩家实体建门）与末影珍珠加载器（`#318` 直接移除注册），导致 26.2 生存零原版常加载手段。
3. **仓库现状风险**：当前根目录 `LICENSE` 为 **MIT**，与 Paper/Folia 的 **GPLv3** 存在传染冲突（参考 2026 年 7 月 LuminolMC/Mint 归档前车之鉴）。

---

## 二、我们提出的核心架构方案（供你攻防审查）

1. **总体架构（Option C — 双层模块化混合架构）**：
   - 明确否决纯洁净室从零重写（8,463 个 Java 文件 / 近百万行代码 + Pumpkin/PatchBukkit 反证 + LLM 洁净室版权风险），也否决把逻辑硬塞进巨型 `.patch` 文件的传统 Fork；
   - **Layer 1**（纯 Java 25 从零编写的原创模块：`hotcoco-spi` / `scheduler` / `redstone` / `compat` / `telemetry`）+ **Layer 2**（基于 `Folia@ver/26.2.x` 的薄层 Paperweight 2.0 宿主，单补丁钩子逻辑 ≤30 行，严禁改 `import`）。
2. **红石与多线程同步（双模式引擎）**：
   - `BARRIER_SYNC`（生电默认）：动态 Folia 空间区域并行跑同一刻 `T` → 轻量刻屏障 → 确定性阶段移交跨区/跨维传送门与末影珍珠（恢复 100% 26.2 生存加载器与全局时钟一致，消灭 `offsetTicks` 与跨维正反馈崩服）；
   - `INDEPENDENT_ASYNC`（超大型休闲分散服可选）：独立区域时钟 + 修复全部 Folia 源码 Bug + 传送门耦合区域组（`Folia#469`）。
3. **插件兼容（Tier A/B/C 三层分级，零腐败红线）**：
   - 绝不关线程检查、绝不盲目全塞 GlobalRegion；原生补齐缺失 API（Canvas 模式世界热卸载、线程安全 Scoreboards、`ServerPreShutdownEvent` 等）+ 规范序 `tryLock` / 有预算刻边界安全点屏障 / 类加载期安全 void ASM 桥 + 启动期字节码静态审计三模式隔离（`NATIVE_PARALLEL` / `EVENT_SERIALIZED` / `GLOBAL_BARRIER_LEGACY`）。
4. **CPU 调度与 Java 25 优化**：
   - Canvas 风格 `AFFINITY` + 中途任务排空 + Linux P 核绑定（留 ≥50% 逻辑核给 GC/Netty/ChunkGen）+ 水位驱动弹性 CPU 预算控制器 + 后置只读快照并行实体追踪 + 严格 **Tier 1/2/3 原版安全优化分级** + JDK 25 JEP 519 COH / 分代 ZGC 或 Shenandoah / JEP 508 SIMD / JEP 454 FFM `crumple` / Netty 4.2。
5. **Phase 0 先建 6 层自动化验证金字塔**：
   - ArchUnit + Paper 7,485 JUnit + Mojang 原生 `GameTest --verify=true`（含非 Java 项目主可录制的 `block_based` 红石结构包）+ **官方 Vanilla 26.2 逐刻差分对拍 Oracle** + Lincheck/jcstress/混沌模糊测试 + SoulFire/JMH。

---

## 三、请你重点审查并拍砖的 8 个尖锐问题

1. **关于 `BARRIER_SYNC` 模式的扩展性权衡**：在动态 Folia 区域上加全球刻屏障（类似 ShreddedPaper 的时钟锁步，但保留 Folia 动态合并区而非固定 3×3 锁）——你认为其**尾延迟（Tail Latency / Straggler）**在 100–300 人混合生电服中是否会过早拖垮全服 TPS？是否应该改为**按维度群组/因果连通域的局部屏障（Sub-Cluster Barrier）**，而非全服统一屏障？
2. **关于 `BARRIER_SYNC` 下的跨区合并与 `ThreadedRegionizer`**：如果采用全局刻屏障，是否可以在刻屏障间隙一次性完成所有区域合并/拆分与传送门移交，从而彻底消除 Folia 的 `STATE_TRANSIENT` 临时冻结态与 `mergeIntoLater` 复杂状态机？这里是否存在我们遗漏的死锁或区块卸载竞态？
3. **关于 `26.2`（已 EOL）vs `26.3`/`26.4` 的基线选择**：项目主指定了 `26.2`，但上游已停更并推进至 `26.3`/`26.4`（且 MC 26.4 官方拆分了实体追踪的 tick 与发包阶段）。你是否建议在 Iteration 1 仍严格锚定 `26.2`（靠 SPI 抽象 + 手动回移 26.3 补丁），还是应向项目主建议同步验证 `26.3` 双分支？
4. **关于 `hotcoco-compat` Tier B 类加载期 ASM 桥接的边界**：在 `PluginClassLoader` 对旧插件做无返回值调用重写（如 `Entity#teleport` → `teleportAsync`）时，若插件后续代码假定传送已同步完成（例如立刻读取 `player.getLocation()` 或在传送后生成粒子），是否反而会引入比直接走 `GLOBAL_BARRIER_LEGACY` 更隐蔽的逻辑 Bug？你认为 ASM 桥接的白名单应收缩到多窄？
5. **关于 `hotcoco-compat` Tier C `EVENT_SERIALIZED` 模式的死锁隐患**：如果插件 A（`EVENT_SERIALIZED`）在持自身插件锁时同步触发了一个自定义 Bukkit 事件，监听器里的插件 B 又回调插件 A 或申请另一区域状态，或者事件链跨越了 `BARRIER_SYNC` 屏障——需要哪些硬性不变量来保证零死锁？
6. **关于 `hotcoco-spi` 的抽象粒度与维护成本**：Option C 要求 Layer 2 `.patch` 钩子 ≤30 行且全部委托给零 NMS 依赖的 Layer 1 SPI。但在 Minecraft 高度耦合的内部类（如 `ServerLevel`、`PistonBaseBlock`、`CollectingNeighborUpdater`、`ThreadedRegionizer`）中，强行过度抽象 SPI 是否会导致高频热路径的**多态虚调用 / 拆装箱 GC 分配退化**？你建议哪些子系统严格放 Layer 1、哪些允许作为精简原生类直接留在 `hotcoco-host/src/main/java`？
7. **关于 L4 官方 Vanilla 26.2 差分对拍 Oracle 的确定性难点**：Vanilla 与多线程核心在非确定性随机源（如多区块同时随机刻、实体遍历哈希序、异步区块加载时机）上天然存在合法差异。你建议如何界定 L4 Oracle 的**确定性核心测试域**（例如锁定 `/tick freeze` + 禁用随机刻/自然刷怪 vs 单独的蒙特卡洛统计分布测试），避免出现大量误报（Flaky Diff）拖慢迭代？
8. **遗漏项盲区审查**：在安全（如 26.2 好友列表/RPC 3.0.0 新攻击面）、内存占用、或非 Java 项目主的操作体验上，我们的 Iteration 0 蓝图是否存在被严重低估的风险或关键漏项？

期待你的犀利评审意见！拿到你的反馈与项目主对 ADR-001 ~ ADR-005 的确认后，我们立即按修订方案启动 **Iteration 1（Phase 0 安全网与 26.2 工程基座）**。
