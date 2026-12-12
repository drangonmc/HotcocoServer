# 03. Bukkit / Spigot / Paper 插件 API 兼容全景与三层兼容引擎设计

> **目标**：系统梳理 Folia 26.2 下插件失效的每一处技术细节、调研 2024–2026 全部主流兼容方案的成败经验，并设计出一套**兼顾高兼容度、零存档腐败与透明性能归因**的 `hotcoco-compat` 兼容架构。

---

## 一、双重兼容断崖（MC 26.2 + Folia）

面向 Minecraft 26.2 的多线程核心面临**两道叠加断崖**：
1. **Paper 26.1+ 平台断崖（与多线程无关）**：强制 Java 25；Paper 彻底移除运行期 Spigot→Mojang 映射器，任何使用旧 Spigot 映射名或带版本号 CraftBukkit 包名（`v1_XX_RX`）的反射插件在单线程 Paper 26.2 上也无法加载；此外，`26.2` 年份版本号导致旧版 `PaperLib` 版本解析失败并错误回退至已移除的同步 `Entity#teleport`（实测引发 `WorldEdit#3007`、`PlotSquared#4906` 崩溃）。
2. **Folia 区域多线程断崖**：Folia 源码中静态提取出 **1,162 个区域锁定 API 方法**，彻底移除单一主线程，并硬性拦截未声明 `folia-supported: true` 的插件。

---

## 二、Folia 26.2 失效与危险 API 全量清单

| API 子系统 | Folia 26.2 实际表现 | 根因与隐藏陷阱 |
| :--- | :--- | :--- |
| **`BukkitScheduler` / `BukkitRunnable`** | **全部抛 `UnsupportedOperationException`**（连 `runTaskAsynchronously` 也不例外！） | `CraftScheduler.handle()` 无条件抛异常，连插件内置 `bStats` 异步定时任务也直接炸服。另 Folia `RegionScheduler#runDelayed` 传入 `delay <= 0` 会抛 `IllegalArgumentException`（与 Bukkit `0L` 下刻执行不兼容）；`Entity#retireScheduler()` 在区块卸载时立即取消排队的清理任务（导致 `MythicMobs#10188` 内存泄漏）。 |
| **跨区同步世界/方块/区块/实体读写** | 触发 `TickThread.ensureTickThread` 抛 `IllegalStateException` | `World#getBlockAt`、`getChunkAt`、`Chunk#load`、`World#getEntities`、`getNearbyEntities` 只要越出当前区域所有权即炸；`GlobalRegionScheduler` 不拥有任何区块与实体（`Folia#184` `won't fix`）。 |
| **`Bukkit.getOnlinePlayers()` 与 `Player` 陷阱** | **静默数据竞态（极度危险！）** | **CanvasMC 文档披露关键内幕**：Folia 出于内部引擎原因**刻意未对 `Player` 对象施加严格线程检查**！插件遍历在线玩家并修改背包/血量/状态时往往不报错，而是静默刷物品、掉数据或在数分钟后随机崩溃。 |
| **传送、传送门与重生** | `Entity#teleport` 永久移除抛异常；`PlayerTeleportEvent` / `PlayerChangedWorldEvent` 大量漏触发（`#490`, `#546`） | 实体刻中途直接调 `teleportAsync` 会导致实体提前移除并引发 `World mismatch` 崩服（`#554`）；登录/登出/移动事件中传送直接破坏客户端；同步读跨区重生点 `getRespawnLocation` 违规。 |
| **事件总线（`PluginManager#callEvent`）** | 所有事件在各自区域线程**并发同步派发** | 4 类失效：① 监听器修改跨区方块/实体报错；② 同一 `@EventHandler` 被多核并发回调导致插件内部 `HashMap`/`ArrayList` 爆 CME 或数据损坏；③ 无法异步挂起等待其他区域返回结果后再 `setCancelled(true)`；④ 异步/Netty 线程误发同步自定义事件报错。 |
| **Scoreboards / Teams / BossBars** | `ScoreboardManager` 破损/抛异常；`/scoreboard`, `/team`, `/bossbar` 禁用 | 全局共享可变状态缺乏区域隔离（社区只能改用每玩家数据包计分板如 `TAB`/`scoreboard-library`）。 |
| **Inventories / `InventoryView`** | 跨区 `/invsee` 与共享 GUI 存在静默竞态与刷物风险 | `AbstractContainerMenu` 与 `NonNullList` 槽位无锁；容器所在区块卸载时远程观察者触发线程异常（`OpenInv#399`）。 |
| **`Bukkit#createWorld` / `unloadWorld`** | `CraftServer#createWorld` 抛 `UnsupportedOperationException`（`#134`） | 卸载必须排空在途传送、锁定登录中玩家、发放每区域卸载票据并停止区块执行器。 |
| **命令与插件生命周期** | `/reload`、`reloadData()` 禁掉；RCON/控制台跨区选择器受限；**`onDisable()` 在 `TickRegionScheduler` 停机后才执行（`#353`）** | 插件关服清理无法调度 `RegionScheduler`/`EntityScheduler` 任务。 |
| **Conversations / Maps / Structures / World PDC** | Conversations 报错且在 26.2 标为 `@Deprecated(forRemoval = true)`；Maps 并发读写损坏成 `"unknown map"`（`#399`）；`Structure#place` 跨区失败；**`World#getPersistentDataContainer()` 非线程安全** | `CraftPersistentDataContainer` 底层是普通 `HashMap`，多区域同时写世界 PDC 会引发 CME 或静默丢 NBT。 |

---

## 三、2026 年底主流插件兼容现状抽样审计

| 插件 | 2026.12 Folia 现状 | 核心兼容障碍与行业经验 |
| :--- | :--- | :--- |
| **PacketEvents / ViaVersion / LuckPerms / TAB / FancyNpcs / GrimAC / CoreProtect** | **原生兼容** | 集中在 Netty 管道层、异步存储层或已彻底迁移至 `EntityScheduler`/数据包模型。 |
| **ProtocolLib** | 5.4+ 标记兼容 | 自身可启动，但下游插件若在 Netty 包监听器内直接操作 Bukkit 世界/实体仍会崩。 |
| **WorldEdit / WorldGuard** | 实验性部分兼容（7.4.x / 7.0.19+） | WorldEdit 拒绝跨区操作（`RegionOperationException`）；**FAWE 彻底不可用**（自定义异步改区块引擎与 Folia 冲突）。 |
| **Citizens / MythicMobs / Towny / Residence** | 已适配但仍有边界坑 | Citizens 依赖真实 NMS 实体与跨区区块查找偶发 `getChunkAt` 越权；MythicMobs 在区块卸载触发 `retireScheduler()` 导致内存泄漏（`#10188`）。 |
| **EssentialsX / Vault / ItemsAdder / Slimefun / ModelEngine** | **原生不兼容或极残缺** | EssentialsX 大量 `BukkitScheduler` + 非线程安全 `UserMap` + 跨区命令；Vault 2022 停更（需用 **VaultUnlocked** 替代）；Slimefun 货运/能源网天然跨任意区块图；ItemsAdder/ModelEngine 重度绑定 NMS/ProtocolLib（社区多换 **BetterModel**）。 |

---

## 四、2024–2026 现有兼容架构横向评测

| 方案 | 技术机制 | 优点 | 致命短板 / 血泪教训 |
| :--- | :--- | :--- | :--- |
| **Folia 官方 + `FoliaLib`** | 四大显式调度器 + 强制源码改造 | 零数据竞态、极致多核扩展 | 旧插件生态兼容近乎为零，插件作者迁移成本高 |
| **ShreddedPaper** | 固定 `8×8` 区块网格 + `3×3` 邻域互斥锁 + **保留全局 `Server thread` 刻屏障** | 保留 `BukkitScheduler`/计分板，部分老插件能跑；高密度 500 假人测得 **18.28 TPS（对比 Folia 4.40 TPS）** | 越出 3×3 锁范围仍崩溃传播至主线程（`#46`）；并发事件仍会让非线程安全插件（ItemsAdder `#20`）报错；插件若在持区域锁时加 `synchronized` 易引发 **AB-BA 死锁锁死全服** |
| **CanvasMC** | Paper 直系 Folia 增强版（80+ 修复） | 补齐了 `createWorld`/`unloadWorldAsync`、线程安全 Scoreboards/Waypoints、`getRespawnLocationAsync()`、Affinity 调度器 | 坚持严格 Folia 契约，不提供旧 `BukkitScheduler` 兼容 |
| **Turnleaf（离线 AOT 字节码改写）** | 离线 ASM 扫描 1,162 处调用 + 注入 `FoliaLib` + 静态分析替换 `HashMap`→`ConcurrentHashMap` + 可选 AI 修复 | 实测 Modrinth 抽样 31/37 干净启动（~89% 启动率，含 EssentialsX/ItemsAdder） | **能启动 ≠ 并发安全**：把 void 调用改成异步投递破坏因果顺序、延迟取消事件无效；换 `ConcurrentHashMap` 救不了复合 check-then-act 事务 |
| **FoliaForAll / UniversalFolia（运行期 `-javaagent`）** | 注入代理将所有同步任务扔进 `GlobalRegionScheduler`，异步任务按 `1t=50ms` 换算 | 轻量工具插件容易跑起来 | **致命误路由**：GlobalRegion 不拥有任何区块与实体，凡读写方块/实体立刻崩溃，改 unchecked `Player` 则静默竞态；TPS 下降时 `50ms` 换算漂移 |
| **NVFolia / DirtyFolia / LightingLuminol `disable async catcher`** | 混用平行世界刻或直接关掉线程安全校验 | 表面兼容率高 | **生产禁区**：关掉校验直接导致区块调色板损坏、刷物品与无法追溯的内存破坏 |

---

## 五、HotcocoServerCore 三层分级兼容引擎设计（`hotcoco-compat`）

HotcocoServerCore 坚决拒绝“关闭线程检查”和“盲目全塞 GlobalRegion”的伪兼容，将所有 API 兼容问题拆解为 **Tier A / B / C 三层治理**：

### Tier A：核心层原生安全补齐（零死锁、零开销、100% 线程安全）
1. **完整桥接异步 `BukkitScheduler`**：将所有 `runTask*Asynchronously` / `scheduleAsync*` / `BukkitRunnable` 异步接口无损路由至 `AsyncScheduler`，兼容任务 ID 取消与关服等待；所有延迟调度自动将 `delay <= 0` 钳位为 `1`，终结 `IllegalArgumentException` 陷阱。
2. **补齐 Folia 缺失的全局/系统级 API（借鉴 CanvasMC 最佳实践）**：
   - 安全实现运行期 `createWorld` 与 `unloadWorldAsync`（世界登录阶段锁 + 在途传送扫描 + 每区域卸载票据）。
   - 重写线程安全 **Scoreboards / Teams / BossBars**：后端维护并发状态机，按玩家通过各自 `EntityScheduler` 派发数据包增量。
   - 加固 **Map 持久化锁**（按 map ID 细粒度锁 + 自动保存，`Folia#399`）、**World PDC `ReadWriteLock`**、以及共享 CraftBukkit 静态缓存并发化。
   - 新增 **`ServerPreShutdownEvent`**：在停止 `TickRegionScheduler` **之前**触发，彻底解决 `Folia#353` 插件关服无法清理世界的问题。
   - 补全 **`PlayerTeleportEvent` / `PlayerChangedWorldEvent`**、提供 `getRespawnLocationAsync()`、并用 `AsyncChatEvent` 兼容层温和承接已废弃的 `Conversation` API；修复 26.x 版本字符串探测兼容性，避免旧库误回退。
3. **堵住 Folia 的 Unchecked `Player` 静默竞态漏洞**：在开发/测试与严格模式下开启 `Player` 写操作区域归属检查，宁可早暴露错误也不放任静默刷物。

### Tier B：有界并发原语与类加载期安全字节码桥接（可配置、带延迟遥测）
1. **规范顺序多区域尝试锁（Canonical-Order Multi-Region Try-Lock）**：
   - 用于跨区 `Structure#place`、WorldEdit 多区选区、跨区只读方块查询与 `/invsee` 容器同步。
   - 严格按 `(worldUUID, regionId)` 字典序执行 `tryLock`（超时 1–2ms），**严禁任何正在 tick 的区域线程阻塞等待另一区域**（从根源杜绝 AB-BA 死锁）；抢锁失败则升级至下述安全点屏障。
2. **有预算的刻边界安全点屏障（Budgeted Tick-Boundary Safe-Point Barrier）**：
   - 在 `BARRIER_SYNC` 模式下天然复用每刻同步间隙；在 `INDEPENDENT_ASYNC` 模式下于 `tryMarkTicking` 边界暂停新区域起刻、待活跃区域完刻后单线程安全执行排队的全局同步任务（如 `World#getEntities()` 全服快照、旧同步 `callSyncMethod`、同步 `unloadWorld`）。
   - **硬性阿姆达尔定律护栏**：单刻屏障预算超阈值（如 `>5ms`）即记录告警并将停顿耗时精准归因到具体插件名展示给服主。
3. **内置 `PluginClassLoader` 加载期 ASM 桥接（无需外部 `-javaagent`）**：
   - 仅针对**已证明安全的无返回值/实体绑定调用**（如忽略返回值的 `Entity#teleport` → `teleportAsync`、`openInventory`/`closeInventory`、`addPotionEffect`、`setScoreboard`）做自动重写，优先走零开销 `isOwnedByCurrentRegion()` 快路径。绝不对带返回值的跨区读取注入阻塞 `.join()`！

### Tier C：插件自有非线程安全状态的静态体检与三模式隔离
针对旧插件自身 `HashMap`/`ArrayList`/复合经济事务的竞态，在插件加载时运行 **`hotcoco-compat` 字节码静态审计器**，生成启动体检报告并分配执行隔离模式（支持服主在 `hotcoco-compat.yml` 手动覆写）：

1. **硬拦截层（Hard-Reject）**：检测到已失效的 Spigot 映射 NMS / `v1_XX_RX` 反射，或绕过 API 强改区块内部结构的冲突引擎（如旧 FAWE）→ 启动期立即给出清晰 26.2 升级提示并拒载。
2. **Mode 1 — `NATIVE_PARALLEL`**（声明 `folia-supported: true` 或通过审计）：全速多核并发执行，开启严格 `TickThread`（含 `Player`）检查。
3. **Mode 2 — `EVENT_SERIALIZED`**（纯逻辑/权限/经济类未适配旧插件）：为其事件监听器与命令执行器套上**插件级重入串行锁**（严禁嵌套反向申请区域锁），防止多核并发回调砸坏插件自身 `HashMap`，同时不影响其他区域与插件并行。
4. **Mode 3 — `GLOBAL_BARRIER_LEGACY`**（重度遗留插件，如老版 EssentialsX / Slimefun 附属）：将其 `BukkitScheduler` 同步任务、命令及跨区事件监听器统一定向至**刻边界安全点屏障**执行，获得与单线程 Paper 100% 等价的数据安全性——明确以“透明可见的并行度让渡”换取“绝不崩服、绝不坏档”。
