# 02. 原版红石与技术向特性全量审计（Paper & Folia vs. Minecraft 26.2）

> **目标**：彻底查清“为什么 Paper 和 Folia 会破坏原版红石与生电机器”，精确区分**源码级 Bug**、**默认配置破坏**与**多线程数学边界**，为 `hotcoco-redstone` 和 `hotcoco-scheduler` 提供可验证的工程修复方案。

---

## 一、严重度分级总览

| 级别 | 定义 | 代表性根因 |
| :---: | :--- | :--- |
| **S0 — 架构/数学根因** | 在 Folia“独立区域时钟 + 无刻屏障”模型下无法根除，必须改变同步机制或强制区域合并 | `redstoneTime` 与 `globalGameTime` 撕裂；跨维传送门与末影珍珠加载器异步失步（`#198`/`#318`/`#469`）；大范围连续机器被迫合并成单线程；包处理脱离 FIFO（`#531`）；Starlight 永久消除光照抑制 |
| **S1 — 严重代码级破坏** | 无条件或因活跃源码 Bug 破坏核心红石/技术机器 | **Folia `ver/26.2.x` 源码实测未修复 Bug**：`LevelChunkTicks.offsetTicks()` 合并时将所有 `TickPriority` 清零重置为 `NORMAL`；Folia Patch `0004` 25 格边界静默截断更新；CraftBukkit 推迟 `Entity.handlePortal()` 至 `postTick()`；Paper `BlockPhysicsEvent` 破坏同刻门更新（`Paper#12114`）；`Folia#470` 音符盒失效；`Folia#545` 环境属性跨维错读 |
| **S2 — 高危默认配置破坏** | Paper/Spigot 开箱即用的默认配置破坏原版技术玩法（大多可配回，但默认即坏） | `allow-piston-duplication: false`（篡改活塞推块移除顺序）、`allow-headless-pistons: false`、`allow-permanent-block-break-exploits: false`、`spigot.yml` `max-tnt-per-tick: 100`、`entity-activation-range`、`merge-radius`、`delay-chunk-unloads-by: 10s`、`per-player-mob-spawns: true`、`hopper.cooldown-when-full: true` |
| **S3 — 微妙微刻/引擎差异** | 影响极限生电、BUD、RNG 操纵或火把燃尽边缘逻辑 | Alternate Current/EigenCraft 更新顺序差异（`Paper#7852`）；Aikar `0031-Optimize-Hoppers` 1.12 AABB 与 `setChanged()` 抑制；共享实体 `RandomSource`；Spigot 捕获 `StackOverflowError`；Folia 合并 `redstoneUpdateInfos` 未排序及拆分丢弃 `blockEvents` |

---

## 二、Vanilla 26.2 原版单线程微刻模型与 1.21.2 → 26.2 机制演进

### 2.1 原版 `ServerLevel.tick()` 严格子刻顺序（每刻 `1gt = 50ms`，所有维度锁步推进）
1. **世界边界 / 天气 / 昼夜 / `gameTime++`**
2. **计划方块刻（`blockTicks` — `LevelTicks<Block>`）**：严格按 `(triggerTick ASC, TickPriority ASC [-3..+3], subTickOrder ASC)` 排序执行。
   - **二极管优先级是 0-tick、中继器锁存与脉冲链确定性的基石**：
     - `EXTREMELY_HIGH (-3)`：面向另一二极管的中继器
     - `VERY_HIGH (-2)`：熄灭中的中继器
     - `HIGH (-1)`：点亮中的中继器；面向另一二极管的比较器
     - `NORMAL (0)`：侦测器、红石火把、活塞、发射器、合成器等
   - 通过 `CollectingNeighborUpdater` 执行（上限 `max-chained-neighbor-updates = 1,000,000`）：**NC 邻居更新**固定按 `[WEST, EAST, DOWN, UP, NORTH, SOUTH]`；**PP 形状更新（`updateShape`）**独立触发侦测器与墙/楼梯/红石粉连接。
3. **计划流体刻（`fluidTicks`）**
4. **袭击、区块刷怪与随机刻（`ServerChunkCache.tickChunks`）**
5. **方块事件队列（`runBlockEvents` — 去重 FIFO `ObjectLinkedOpenHashSet<BlockEventData>`）**：处理**活塞伸出/收回（B36 移动方块转换与 0-tick 瞬推）**、音符盒、箱子开关、钟、刷怪笼。
6. **实体刻（`entityTickList`）**：含点燃 TNT、下落方块、矿车、掉落物、末影珍珠、生物 AI，以及在 `baseTick()` / `AbstractMinecart.tick()` **内部立即执行 `Entity.handlePortal()`**。
7. **方块实体刻（`blockEntityTickers`）**：B36 `PistonMovingBlockEntity` 落地完成（校验 `lastTicked == gameTime`）、漏斗传输、幽匿感测体、阳光探测器、合成器、信标。
8. **玩家网络包队列**：原版按网络到达全局 FIFO 顺序排空。

### 2.2 影响 26.2 核心的关键 Mojang 演进（1.21.2 → 26.2）
- **1.21.2**：引入实验性红石更新顺序（`ExperimentalRedstoneWireEvaluator`，至 26.2 仍为可选实验数据包而非默认，但它提供了关键的 `RedstoneWireBlock.evaluator` 可插拔接口）；引入 **末影珍珠区块加载**（等级 31 实体刻票据，跨维生效，下线卸载/上线重载）；矿车/船传送门冷却缩短至 `10gt`、投射物 `2gt`；修复绊线刷线（`MC-59471`）。
- **1.21.5 → 1.21.6**：下界传送门区块加载票据重启持久化；随机刻扩展至所有已加载区块（含珍珠/传送门加载区）；1.21.6 回滚了 1.21.5 破坏矿车/船传送门加载器的碰撞箱改动（`MC-295395`）。
- **1.21.9（重大里程碑）**：**彻底移除永久出生点区块（`spawnChunkRadius` 删除）**，维度常加载完全依赖 `/forceload`、传送门加载器与末影珍珠加载器！同时新增 **置物架（Shelf，比较器 3 位二进制掩码 `0–7`）** 与 **铜傀儡（自动分拣铜箱→木箱，氧化雕像 4 种比较器输出）**。
- **26.1 → 26.2**：Mojang 在 **`26.2-pre-1` 修复了 26.1 出现的 EID 实体 ID 溢出更新抑制**（原版 26.2 仅剩更新跳过与 OOM 抑制）；新增 **硫磺魔方**（吸收 TNT 可被红石/火焰/发射器点燃 6s 或爆炸引燃 0.75–3s、发射器交互换块/剪块、可乘矿车）与 **强效硫磺间歇泉**（喷发起止触发幽匿感测体游戏事件）。

---

## 三、Paper / Spigot / CraftBukkit 层面破坏原版红石的全量清单

PaperMC 官方文档已明确承认：*"it currently is not possible to get a 100% Vanilla experience in Paper."*

### 3.1 源码级不可配置差异（必须靠核心层补丁消除 — Severity S1/S3）
1. **Bukkit 事件注入改变子刻因果（S1）**：`NeighborUpdater.executeUpdate()` 在每次邻居更新都派发 `BlockPhysicsEvent`；Paper 维护者已在 `Paper#12114` 确认，该事件机制直接破坏**同刻门更新**（即使开启 `skip-tripwire-hook-placement-validation: true` 仍失败）。`TripWireHookBlock` 与 `PistonBaseBlock` 同样注入了同步事件。
   - **修复策略**：引入**零开销无监听器旁路（Zero-Listener Fast-Path）**——当某世界处于 `VANILLA_TECHNICAL` 策略或事件 `HandlerList` 无活跃监听器时，跳过事件对象构造与副作用状态重读。
2. **`PistonBaseBlock` 移除顺序被篡改（S1）**：当 `allow-piston-duplication: false` 时，Paper 在放置 `MOVING_PISTON` 后立即重读原位并写 `AIR`（而非原版先全量放置 B36 再在 `deleteAfterMove` 循环清除），不仅禁掉 TNT/地毯/铁轨复制机，还会破坏依赖推块期间读旧状态的精密活塞装置。
3. **CraftBukkit 将非玩家 `Entity.handlePortal()` 推迟至 `postTick()`（S1）**：导致矿车、掉落物、生物、下落方块在错误的微刻阶段触发传送门，破坏精密矿车传送门加载器与 0-tick 传送门农场（LeavesMC 通过 `0112-Vanilla-portal-handle.patch` 还原）。
4. **Aikar `0031-Optimize-Hoppers.patch`（S2/S3）**：使用 1.12 简化 AABB 替代原版 2-Voxel 漏斗吸物碗形判定；上方为完整方块时默认跳过容器矿车检测（`Paper#5141`）；先调 `setChanged()` 且原地修改物品堆叠数量、屏蔽中间比较器通知。
   - **修复策略**：完全移除 Paper 的非原版漏斗补丁，**替换为 Lithium 风格的“库存版本号缓存 + 精准失效休眠（`LithiumStackList`）”**——既快又保持 100% 原版吸物与比较器时序！
5. **红石粉替换算法差异（S3）**：
   - `VANILLA`：最多 42 次方块更新 + 22 次形状更新，依赖 `HashSet` 坐标哈希产生位置相关性（`MC-11193`）。
   - `EIGENCRAFT`：快 3–5 倍，消除位置相关性但改变红石粉交叉口更新顺序。
   - `ALTERNATE_CURRENT`：快 10–30 倍，但破坏位置相关机器、触发 QC 活塞粘连不收回（`Paper#7852`）、破坏中间信号强度侦测器与部分 TNT 复制机时序；且 Paper 原生把单一 `WireHandler` 挂在 `ServerLevel` 上，多线程外部调用存在竞态（必须像 Folia/RedstoneRegions 那样按区域/线程隔离）。
   - **修复策略**：`VANILLA_TECHNICAL` 模式默认 **`VANILLA`**，并保留 1.21.2 `RedstoneWireEvaluator` 按区域/区块可插拔接口（允许在大型非精密区手动切换线程隔离版 EigenCraft / Alternate Current）。
6. **其他源码差异**：共享实体 `RandomSource` 破坏 RNG 操纵（须恢复每实体独立种子选项）；Spigot 在 `NeighborUpdater` 吞掉 `StackOverflowError`；Starlight 高速光照引擎永久消除依赖光照卡顿的“光照抑制（Light Suppression）”。

### 3.2 Paper / Spigot 开箱即坏的默认配置清单（Severity S2）
在 HotcocoServerCore 的 **`VANILLA_TECHNICAL` 默认策略模板** 中，以下全部参数必须强制覆盖为原版精确值：

| 配置文件 | 参数项 | Paper/Spigot 默认值 | 原版技术向正确值 | 默认值造成的破坏 |
| :--- | :--- | :---: | :---: | :--- |
| `paper-global.yml` | `unsupported-settings.allow-piston-duplication` | `false` | `true` | 破坏 TNT/铁轨/地毯复制与原版活塞移除顺序 |
| `paper-global.yml` | `allow-headless-pistons` / `allow-permanent-block-break-exploits` / `allow-unsafe-end-portal-teleportation` / `skip-tripwire-hook-placement-validation` / `allow-grindstone-overstacking` | 全部 `false` | 全部 `true` | 破坏无头活塞、破基岩/末地门框、刷沙机、绊线钩复制、超堆叠分类机 |
| `paper-global.yml` | `misc.catchup-ticks` | `5` | `0` | 卡顿后连跑多刻，打乱节拍同步与音符盒/手动输入时序 |
| `paper-world-defaults.yml` | `chunks.delay-chunk-unloads-by` | `10s` | `0s` | 延迟卸载 200gt，破坏瞬时卸载器、伪和平开关与滞留卸载 |
| `paper-world-defaults.yml` | `entities.spawning.per-player-mob-spawns` | `true` | `false` | 破坏全服刷怪上限与伪和平（Mob Switch） |
| `paper-world-defaults.yml` | `entities.spawning.count-all-mobs-for-spawning` | `false` | `true` | 命名/刷怪笼生物计数偏离原版 |
| `paper-world-defaults.yml` | `max-arrow-despawn-invulnerability` | `200` | `-1` | 破坏气泡柱/活塞箭矢无线红石触发器（`Paper#13640`） |
| `paper-world-defaults.yml` | `collisions.max-entity-collisions` | `8` | `0`（不限） | 破坏实体挤压农场、矿车堆叠、TNT 炮弹对齐 |
| `paper-world-defaults.yml` | `hopper.cooldown-when-full` / `ignore-occluding-blocks` | `true` / `false` | `false` / `true` | 破坏漏斗时钟/满箱解锁时序与内嵌漏斗矿车 |
| `spigot.yml` | `max-tnt-per-tick` | `100` | `0`（不限） | **毁灭性**：世吞/采石机/轨道炮超 100 TNT 被强行延后炸毁机器（`Paper#13022`） |
| `spigot.yml` | `entity-activation-range`（EAR） | 16–64 格 | `∞`（全实体刻区块） | **毁灭性**：范围外掉落物 `inactiveTick()` 不移动不走水道/冰道，远处矿车/铁机村民/传送带全冻死 |
| `spigot.yml` | `merge-radius`（`item` / `exp`） | `2.5` / `3.0` | `0.5` / `0.5` | 隔墙/隔玻璃板/隔蜂蜜块合并掉落物，摧毁精密分类与物品对齐器 |

---

## 四、Folia `ver/26.2.x` 专属红石破坏全量审计（源码实测铁证）

通过对 `PaperMC/Folia`（`ver/26.2.x`）补丁文件的直接代码审查，我们定位到 **5 类核心破损**：

### 4.1 【实测未修复高危 Bug — S1】`LevelChunkTicks.offsetTicks()` 区域合并时清空全部 `TickPriority`！
直接摘自 `PaperMC/Folia` `ver/26.2.x` `0001-Region-Threading-Base.patch`（`LevelChunkTicks.java`，第 20071–20083 行）：
```java
public void offsetTicks(final long offset) {
    if (offset == 0 || this.tickQueue.isEmpty()) {
        return;
    }
    final ScheduledTick<T>[] queue = this.tickQueue.toArray(new ScheduledTick[0]);
    this.tickQueue.clear();
    for (final ScheduledTick<T> entry : queue) {
        final ScheduledTick<T> newEntry = new ScheduledTick<>(
            entry.type(), entry.pos(), entry.triggerTick() + offset, entry.subTickOrder()
        ); // BUG: 调用了 4 参数构造器，将 entry.priority() 静默重置为 TickPriority.NORMAL!
        this.tickQueue.add(newEntry);
    }
}
```
- **致命后果**：只要两个 `redstoneTime` 不同的区域发生合并，被合并区域内所有排队中的中继器（`EXTREMELY_HIGH`/`VERY_HIGH`/`HIGH`）与比较器（`HIGH`）优先级**全部退化为 `NORMAL`**！合并当刻即出现信号反转、锁存器解锁、0-tick 脉冲链炸毁与状态机永久卡死。
- **修复**：必须改用 5 参数构造器传入 `entry.priority()`，并规范重算 `subTickOrder`（或在 `BARRIER_SYNC` 模式下彻底免除 `offsetTicks` 偏移）。

### 4.2 【实测源码 Bug — S1/S3】火把燃尽队列乱序、区域拆分丢失方块事件与 25 格边界静默截断
1. **`RegionizedWorldData.merge()` 火把燃尽队列乱序**：`from.redstoneUpdateInfos` 偏移后直接追加到 `into.redstoneUpdateInfos`（`ArrayDeque`）尾部而未按时间戳归并排序，导致红石火把头部过期清理卡住并引发误燃尽。
2. **`RegionizedWorldData.split()` 静默丢弃活塞/音符盒事件**：源码注释直言 *"So if it unloads, I guess it's just lost."*，拆分卸载边界上的待执行 `blockEvents` 被直接抛弃。
3. **Folia Patch `0004` 静默 25 格边界截断**：直接核验 `0004-Prevent-block-updates-in-non-loaded-or-non-owned-chu.patch`，`CollectingNeighborUpdater`、`RedStoneWireBlock`、`PoweredRailBlock` 均使用 `TickThread.isTickThreadFor(level, pos, 25)`，而 `TripWireBlock`/`TripWireHookBlock` 使用半径 `4`——任何靠近未拥有/未加载区块 **25 格内** 的红石线、瞬时铁轨、侦测器链与绊线更新都会被**静默吞掉**。
4. **已知 2026 回归**：`Folia#470` 导致音符盒不响应红石与右键调音；`Folia#531` 按区域实体列表顺序而非网络到达 FIFO 排空玩家数据包，破坏精准红石输入同步；`Folia#441` 跨区传送丢弃实体动量。

### 4.3 `redstoneTime` 与 `globalGameTime` 撕裂（S0）
Folia 将原版单一 `gameTime` 拆成 4 个时钟，导致同一区域内：
- 红石计划刻、火把燃尽、漏斗、活塞 B36、阳光探测器使用每区域 `redstoneTime`；
- 而 **幽匿感测体（`VibrationSystem`）、村民 Brain 记忆/日程、昼夜光照周期、命令方块** 仍读 `globalGameTime`！
- **26.2 新增受害者**：**强效硫磺间歇泉**方块刻跑在 `redstoneTime`，但其激发的**幽匿感测体**振动冷却跑在 `globalGameTime`——只要区域 TPS 跌破 20，两者立即失步！

### 4.4 1.21.9 移除出生点区块 + Folia 破坏双加载器 = 26.2 零原版常加载手段（S0 致命组合）
- **下界传送门加载器失效（`Folia#198`, `#469`）**：三阶段跨区异步传送导致可变多刻延迟；Folia 还刻意改为**允许非玩家实体（掉落物/矿车/生物）在目标维度生成新出口传送门**（严重违背原版）；高产跨维农场在主世界卡顿时下界仍以 20 TPS 疯狂灌入实体，引发指数级正反馈堆积直至崩服（`#469`）。
- **末影珍珠加载器被刻意阉割（`Folia#318`, `#333`）**：`ver/26.2.x` 直接删除了 `ThrownEnderpearl` 中的 `registerEnderPearl`/`deregisterEnderPearl`，玩家下线/上线与跨区珍珠加载彻底瘫痪。
- **叠加效应**：Mojang 在 1.21.9 删除永久出生点区块的前提正是传送门与珍珠加载器可用；Folia 同时废掉这两者后，MC 26.2 生存玩家失去了全部原版区块加载机制！

### 4.5 大型连续机器的并行坍缩悖论（S0）
直接验证 `ver/26.2.x` 配置：`gridExponent = 4`（每区段 `16×16` 区块 = `256×256` 格），叠加 `emptySectionCreateRadius = 1` + `mergeRadius = 1`。任何相距 256–768 格内的已加载区块都会被强行合并为同一个区域——因此 512×512 世吞、万格瞬时红石线、大型连续铁路网会被合并成 **1 个巨型单线程区域**，吃不到任何多核红利。

---

## 五、多线程与 100% 原版红石的数学边界及 Hotcoco 架构解法

### 5.1 数学边界判定

| 维度 | 可证明 100% 原版等价（可并行） | 数学上不可能脱离合并/屏障并行 |
| :--- | :--- | :--- |
| **空间隔离度** | **因果不交的空间孤岛**（玩家、红石、实体、加载票据无跨边界交互），只要时钟锁步、不丢优先级、保持原版更新算法，并行结果**按比特完全一致** | **单连通红石网络/瞬时线/0-tick 链/世吞**（严格顺序状态机，属于 P-Complete 问题）：强行拆给两线程必然破坏 NC/PP/B36/坐标哈希因果顺序，**必须合并在同一线程串行执行** |
| **时间与跨维联动** | 区块 I/O、地形生成、无状态光照（除光照抑制外）、网络加解密压缩（入站包保持到达 FIFO 队列） | **`redstoneTime == globalGameTime`、精确传送门加载器、跨维农场背压、全局刷怪上限与伪和平、跨区末影珍珠归属**——必须通过**刻屏障（Tick Barrier）**或**传送门耦合区域组**协调 |
| **性能漏洞机制** | 可通过显式可选项模拟部分更新抑制规则（如 Leaves/Carpet 风格） | **光照抑制（Light Suppression）与 OOM 崩服抑制**本质上是利用原版低性能或致命崩溃，与高性能多线程天然互斥 |

### 5.2 HotcocoServerCore 的核心红石架构解法

1. **剥离 Paper/CraftBukkit 破坏层（所有模式收益）**：
   - 在 `VANILLA_TECHNICAL` 策略下：启用无监听器事件旁路、恢复原版 `PistonBaseBlock` 移除顺序、恢复 `Entity.handlePortal()` 原版时机、用 Lithium 风格库存版本缓存替代 Aikar 漏斗补丁、恢复原版每实体 `RandomSource`、一键应用原版技术向配置预设。
2. **修复全部 Folia 26.2 源码级红石 Bug**：
   - 修复 `LevelChunkTicks.offsetTicks()` 保留 `TickPriority` 与 `subTickOrder`；归并排序 `redstoneUpdateInfos`；安全保留边界 `blockEvents`；改造 Patch `0004`（用精确区域边界扩展/合并触发替代 25 格盲目丢弃）；修复 `Folia#470` 音符盒、`#531` 玩家包按到达 FIFO 排序、`#441` 传送保动量、`#545` 跨维环境属性线程安全。
3. **双模式区域同步引擎（破解 S0 终极矛盾）**：
   - **`BARRIER_SYNC` 模式（技术向/生电服默认）**：
     - 阶段 1：所有互不交叠的动态空间区域在 `hotcoco-scheduler` 上**并行执行同一逻辑刻 `T`**（消除 `redstoneTime`/`globalGameTime` 撕裂与 `offsetTicks` 风险，保证全服时钟统一）。
     - 阶段 2（轻量刻屏障后）：按确定性规范顺序执行**跨区/跨维传送门与末影珍珠移交**（禁止非玩家实体乱建出口门，**100% 恢复 26.2 传送门加载器、跨维农场背压与末影珍珠下线卸载/上线重载**！），并执行全局刷怪上限快照结算。
     - 阶段 3：同步推进至 `T+1`。
   - **`INDEPENDENT_ASYNC` 模式（超大型休闲分散服可选）**：
     - 保持 Folia 独立区域时钟以换取极端孤立卡顿免疫，同时提供 **`Portal-Coupled Region Groups`（传送门耦合区域组）** 将互联的主世界↔下界传送门区域绑定至同一时钟域，消除 `#469` 正反馈崩服，并支持按区块动态切换线程隔离版 `RedstoneWireEvaluator`（Vanilla / EigenCraft / Alternate Current）。
4. **内建微刻诊断与原版对拍验证**：
   - 内建类似 Carpet-TIS-Addition 的 `microTiming` 区域安全子刻追踪器，并在 CI 中与**官方 Vanilla 26.2 JAR** 逐刻比对全部经典红石及 26.2 硫磺魔方/强效硫磺机关（见 [05-security-observability-and-qa.md](./05-security-observability-and-qa.md)）。
