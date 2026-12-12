# 03. Bukkit / Spigot / Paper 插件 API 兼容矩阵与 R2 安全架构（ADR-004 重写版）

> **R2 重大修订说明**：首轮方案因包含“类加载期 ASM 自动异步改写传送/背包/药水/计分板”“逐插件重入锁包裹同步回调”“旧监听器送刻尾屏障”“`BukkitScheduler` 按 50ms 换算/钳位为 1”及“`tryLock(1–2ms)`”而被 **GPT 6.3 Astra** 退回（🔴 ADR-004）。本版已彻底删除全部破坏同步语义或引入死锁环的设计，全面转向**“严格所有权校验 + 合法能力原生补齐 + 非阻塞预声明协调 + 静态审计与失败关闭”**的安全兼容模型。

---

## 一、双重兼容断崖与 Folia 26.2 失效 API 盘点

Minecraft `26.2` + Folia 存在两道独立断崖：
1. **Paper 26.1+ 平台断崖**：Java 25 强制、运行期 Spigot→Mojang 映射器永久移除（旧 Spigot-NMS 及 `v1_XX_RX` 插件在单线程 Paper 26.2 亦拒载）、`26.2` 年份版本号导致未更新的 `PaperLib` 误回退至同步 `Entity#teleport`。
2. **Folia 区域多线程断崖**：Folia 源码含约 **1,162 个区域锁定 API 方法**，且存在以下实测风险点：
   - **`BukkitScheduler`**：同步与异步方法均抛 `UnsupportedOperationException`；**关键语义差**——`BukkitScheduler` 以**服务器逻辑刻**计时，而 Folia `AsyncScheduler` 独立于 tick、以 `TimeUnit` 墙钟计时！
   - **同步 `Entity#teleport`**：Paper 26.2 `Entity.java`（L219–290）返回 `boolean`，`teleportAsync` 返回 `CompletableFuture<Boolean>`；Folia `CraftEntity`（L2222–2227）与 `CraftPlayer`（L3146–3152）的同步实现无条件抛异常——**哪怕当前线程已经持有该实体所在区域，原同步方法也不会自动恢复可用**！
   - **`CraftPlayer.getHandle()` 所有权检查缺口（Paper patch L3118–3124）**：Folia 未对 `Player` 施加完整线程归属检查，导致遍历 `Bukkit.getOnlinePlayers()` 修改玩家状态/背包时出现静默竞态与刷物风险。
   - **缺失的全局/系统级 API**：Scoreboards/Teams、`createWorld`/`unloadWorld`（`#134`）、`PlayerTeleportEvent`/`PlayerChangedWorldEvent` 漏发（`#490`/`#546`）、`onDisable()` 晚于区域时钟停机（`#353`）、Map 并发与持有者生命周期（`#399`/`#540`）、`World#getPersistentDataContainer()` 普通 `HashMap` 竞态、跨区 `Structure#place` 与 `Conversations`（26.2 已 `@Deprecated(forRemoval = true)`）。

---

## 二、为什么首轮“透明自动兼容”方案在数学上不成立（已否决的反例）

我们在 R2 明确写死三条**永久禁止触碰的伪兼容反例**：

| 被否决的伪兼容思路 | 最短破坏反例 | 造成后果 |
| :--- | :--- | :--- |
| **反例 1：ASM 自动把 `teleport`/`openInventory`/`addPotionEffect`/`closeInventory`/`setScoreboard` 改为异步延迟执行** | `player.teleport(dest); Location loc = player.getLocation(); chargeAndSpawnParticles(loc);`（即便调用点用 `POP` 丢弃了 `teleport` 返回值！） | 后续读到旧坐标、取消/异常顺序错乱、扣费与传送脱节；且 `openInventory(Inventory)` 与 `addPotionEffect` 本身带返回值，真正 `void` 的 `closeInventory`/`setScoreboard` 也有可观察顺序，静态扫描无法排除别名、回调与外部插件观察。 |
| **反例 2：用逐插件 `ReentrantLock` 包裹同步事件监听器（原 `EVENT_SERIALIZED`）** | **AB–BA 死锁环**：区域线程 `R1` 进入插件 `A`（持 `lockA`）并同步派发事件给插件 `B`（等 `lockB`）；同时 `R2` 进入 `B`（持 `lockB`）并同步派发给 `A`（等 `lockA`）。 | 重入锁只保护同一线程，**无需插件主动越区写方块即可锁死全服**！ |
| **反例 3：把遗留插件的可取消/可改写同步事件送往刻尾安全点屏障（原 `GLOBAL_BARRIER_LEGACY`）** | **同步事件与屏障死锁环**：`R1` 在刻 `T` 触发 `BlockBreakEvent` 并等待刻尾兼容队列返回 `isCancelled()`，而刻尾提交者必须等待 `R1` 完成刻 `T`；若 `R1` 不等直接返回，则领地保护的取消动作晚于方块破坏提交！ | 要么全服死锁，要么领地保护/反作弊静默失效！ |

---

## 三、`hotcoco-compat` R2 三层安全架构设计

### 3.1 Tier A：语义等价的原生安全补齐（保留原有契约，严堵所有权漏洞）
1. **精确逻辑刻语义的异步 `BukkitScheduler` 桥接（P0 修正）**：
   - 仅桥接 `BukkitScheduler` / `BukkitRunnable` 的**异步任务接口**，**严格保留服务器逻辑刻（tick）计时源**——由逻辑刻时钟判定到期后，才将实际工作投递给 `AsyncScheduler` 执行器。
   - **禁止统一按 `1 tick = 50ms` 换算**，也**禁止把所有非正延迟无脑钳位为 `1`**；完整覆盖 `10 TPS` 降速、刻暂停、0 延迟、重复任务、取消与停服等待回归测试。
2. **原生线程安全补齐缺失系统 API**：
   - **运行期世界管理**：安全实现 `createWorld` 与 `unloadWorldAsync`（世界登录阶段锁 + 在途传送扫描 + 每区域卸载票据，纳入与区域拓扑同一协议）。
   - **线程安全 Scoreboards / Teams / BossBars**：后端维护并发不可变/增量状态，按玩家经各自 `EntityScheduler` 顺序派发协议更新。
   - **并发存储与生命周期加固**：按 map ID 加固 `DimensionDataStorage`（结合 `#540` 独立审计）、`World#getPersistentDataContainer()` 加并发锁、共享 CraftBukkit 缓存并发化、在 `TickRegionScheduler` 停机**之前**触发 `ServerPreShutdownEvent`（修 `#353`）、补齐 `PlayerTeleportEvent`/`PlayerChangedWorldEvent` 与 `getRespawnLocationAsync()`。
3. **补齐所有权检查红线**：在插件调用前后全程维持所有权断言，重点堵住 **`CraftPlayer.getHandle()` 检查缺口**——玩家、背包、容器必须由拥有者操作；线程互斥绝不自动授予区域权限，全局区域绝不自动拥有世界状态。

### 3.2 Tier B：静态审计 + 空初始白名单 + 非阻塞预声明协调器（P0 重写）
1. **ASM 静态启动审计（自动异步改写白名单初始为空！）**：
   - 保留类加载/启动期 ASM 静态分析，用于在**启动前预检报告**中精准列明：失效的 Spigot-NMS/`v1_XX_RX` 引用、1,162 处区域锁 API 调用点、同步 `BukkitScheduler` 与 `Entity#teleport` 调用点。
   - **透明异步改写默认彻底关闭（初始白名单 = 空集合）**；扫描缺口、反射、动态生成类与插件自建外部线程一律标注为 **`UNKNOWN`**，**严禁由“未扫到风险”自动升级并发权限**；同时明确声明静态扫描器不具备隔离恶意 JVM 插件的安全沙箱能力。
   - **未来条目进入白名单的极严门槛**（须全部满足并人工/Astra 逐条审批）：固定插件 SHA-256 哈希 + 版本 + 调用点 + 完整方法描述符；保持同步/异常/顺序语义（或原契约已明确允许延迟/丢弃/合并的通知）；不可变参数、撤销规则、正反对照轨迹与服主显式授权缺一不可。
   - 指导插件作者采用**显式异步流程**：先检查合法操作阶段（必要时退出当前实体遍历或同步事件栈）→ 拥有者发起 `teleportAsync` → 成功后在 `EntityScheduler` 重新取得现有实体并复验会话与目的地再执行后效；取消/异常/退出/实体退役/重复完成各走单一终态，扣费或补偿仅发生一次，绝不假设回调自带所有权（以 `Folia#554` 为回归用例）。
2. **非阻塞预声明多区域协调器（取代 `tryLock(1–2ms)`！）**：
   - **核心铁律**：区域线程、全局线程、网络线程、提交线程**均不得等待彼此的 `Future`、锁、屏障或阻塞 I/O**（`ReentrantLock.tryLock(1–2ms)` 仍属于阻塞等待，正式废弃！）。
   - 确需跨多区执行的**内核封闭操作**（如跨区结构操作），必须交给**当前不持有任何区域执行权的独立协调任务**：
     1. 预先声明完整目标区域集合；
     2. 按 `(世界实例, 拓扑世代, 区域稳定键)` 严格字典序执行**一次非阻塞尝试获取**；
     3. 任一获取失败即**立即全部释放**并按上限重排；
     4. 全部取齐后复验拓扑世代、世界卸载态与权限；
     5. 仅执行封闭内核逻辑，**严禁嵌套动态扩锁，严禁在持锁状态下完成可能内联触发回调的 `CompletableFuture`**！

### 3.3 Tier C：四类执行分类与失败关闭政策（P0 重写）

取消原“逐插件嵌套锁”与“全量同步监听器进刻尾屏障”，改按**可验证并发契约**划分为四类：

| 执行分类 | 适用对象 | 严格执行约束 |
| :--- | :--- | :--- |
| **1. `NATIVE_PARALLEL`** | 显式声明 `folia-supported: true`（或 `hotcoco-supported: true`）且通过预检的插件 | 全速区域并发执行；所有调用前后保持严格 `TickThread` 检查（含 `CraftPlayer` 补全检查），保护监听器在原动作提交前同步裁决。 |
| **2. `DEFERRED_ISOLATED_QUEUE`** | **仅限**明确可接受延迟的只读通知或独立状态命令（绝不含可取消/可改写同步事件！） | 按共享状态与同步调用依赖合并为**单一有界串行队列**（覆盖其命令、任务、服务、回调与生命周期）；队列**只传递不可变数据**，严禁携带活世界/实体对象，严禁跨队列互等；允许同上下文内语义明确且深度有界的同步调用；若插件自建线程、调用同步经济/权限查询或存在未知服务依赖，则**不提供此保证**。 |
| **3. `BARRIER_MAINTENANCE_ONLY`** | **仅限**预审过的只读全局快照、批量提交与生命周期维护操作 | 预算与准入在**入队前与开始前**强制控制（明确承认 5ms 告警无法安全抢占任意运行中的 Java 代码）；严禁把实时同步事件栈搬到未来执行。 |
| **4. `FAIL_CLOSED_REJECTED`（默认兜底）** | 老 Spigot-NMS 插件、强依赖全服单线程同步事件/世界状态的遗留插件、扫描结果为 `UNKNOWN` 且无法纳入安全契约的插件 | **启动预检直接明确拒载**并向项目主展示清晰中文原因与推荐替代方案（例如 Vault→VaultUnlocked、ModelEngine→BetterModel、或部署独立兼容子服）。**未知插件严禁仅靠配置文件覆写越权放行！** |

### 3.4 针对兼容层的 L5 对抗并发测试红线
在 L5 并发验证中必须内置以下专项对抗用例：两区域反向触发自定义事件、监听器内再嵌套触发监听器、有界队列满载拒入与背压、同步完成 `CompletableFuture` 回调重入、实体 `retireScheduler()` 与关服相撞。断言无等待环、取消严格早于提交、每个操作恰有一个终态且失败显式可见——同时**实事求是声明**：Lincheck、jcstress 与看门狗仅提供有限模型与场景覆盖，**不能为任意第三方插件代码证明数学意义上的“零死锁”**。
