# 02. 原版红石与技术向特性全量审计（Paper & Folia vs. Minecraft 26.2 · R2 修订版）

> **R2 修订说明**：本版已按 **GPT 6.3 Astra** 的源码核查与真实 JAR 探针实验结果修正了 7 处关键技术断言（包括实测复现 `offsetTicks()`、修正 `max-entity-collisions` 致命配置错误、撤销按世界策略绕过事件监听器、精准修正 Patch `0004`/末影珍珠/传送门/强效硫磺与原版数据包处理阶段描述，并删除缺乏证明的“P-Complete”“100% 比特等价”表述）。

---

## 一、严重度分级总览

| 级别 | 定义 | 代表性根因与当前证据状态 |
| :---: | :--- | :--- |
| **S0 — 架构/并发边界** | 与区域独立时钟、跨区所有权及并发非确定性直接耦合，必须明确定义契约边界与适用范围 | `redstoneTime` 与 `globalGameTime` 偏移；跨区同刻因果无法由事后刻尾提交补回；大连通机器合并为单区执行；全局锁步下的尾延迟传播；Starlight 消除光照抑制 |
| **S1 — 已证实源码级缺陷** | 直接破坏核心红石/技术向机制或阻断自动化验证 | **已真实 JAR 复现**：`LevelChunkTicks.offsetTicks()` 非零偏移清空 6/7 档 `TickPriority`；Folia `GameTestServer.tickServer()` 抛异常且未注册 `/test`/`/tick`；CraftBukkit 推迟非玩家 `Entity.handlePortal()` 至 `postTick()`；Paper `BlockPhysicsEvent` 破坏同刻门更新（`Paper#12114`）；`Folia#470`/`#531`/`#545` |
| **S2 — 配置默认与作用域差异** | Paper/Spigot 开箱默认值偏离原版技术向行为（须逐项按版本、作用域与边界值验证，禁止盲目全套强覆） | `max-entity-collisions`（默认 `8`，**`0` 会提前退出，无限须对照 `2147483647`**）、`max-tnt-per-tick: 100`、`entity-activation-range`、`merge-radius`、`delay-chunk-unloads-by: 10s`、`per-player-mob-spawns: true`、`hopper.cooldown-when-full: true`、全局 `unsupported-settings`（无法天然按世界隔离） |
| **S3 — 边缘微刻/引擎差异** | 影响特定红石电路、火把燃尽、边界更新或 RNG 操纵 | `redstoneUpdateInfos` 合并尾插堵住队首清理；`split()` 无目标映射时不转交 `blockEvents`；Alternate Current/EigenCraft 更新顺序差异；Paper `0031-Optimize-Hoppers`；共享实体 `RandomSource`；`AtomicLong` `subTickCount` 跨线程分配次序交错 |

---

## 二、Vanilla 26.2 单线程执行模型（按源码修正数据包阶段）

在原版 `MinecraftServer` 中：
- **入站数据包处理（修正首轮描述）**：`MinecraftServer.processPacketsAndTick()` **会在 `tickServer()` 之前处理排队数据包**，而**不是** `ServerLevel.tick()` 的固定末阶段！因此测试输入顺序时，必须严格区分“网络到达 → 逻辑入队点 → 单连接序号 → 同域跨玩家执行顺序”（`Folia#531` 的区域列表顺序问题应在同区域入队队列内按到达序解决，**无需**全服所有数据包竞争同一把全局序号锁）。
- **`tickChildren()` 内按维度依次推进 `ServerLevel.tick()`**：
  1. 世界边界 / 天气 / 昼夜 / `gameTime`
  2. 计划方块刻（`blockTicks` — 按 `(triggerTick, TickPriority [-3..+3], subTickOrder)` 排序，经 `CollectingNeighborUpdater` 执行 NC `[W,E,D,U,N,S]` 与 PP `updateShape()`）
  3. 计划流体刻（`fluidTicks`）
  4. 袭击、区块刷怪与随机刻（`ServerChunkCache.tickChunks`）
  5. 方块事件队列（`runBlockEvents` — 去重 FIFO，处理活塞伸/缩 B36、音符盒、箱子、钟、刷怪笼）
  6. 实体刻（`entityTickList` — 含点燃 TNT、下落方块、矿车、掉落物、末影珍珠及 `baseTick()`/`AbstractMinecart.tick()` 内的 `handlePortal()`）
  7. 方块实体刻（`blockEntityTickers` — B36 落地、漏斗、幽匿感测体、阳光探测器、合成器、26.2 强效硫磺方块实体等）
- **原版计划刻排序补充**：原版容器内 `DRAIN_ORDER` 与到期容器间 `INTRA_TICK_DRAIN_ORDER` 存在区别；任何计划刻修复都必须覆盖逾期刻与单刻执行预算耗尽场景，**严禁重排全服统一 `subTickOrder` 序号**。

---

## 三、Paper / Spigot / CraftBukkit 层面差异与修正后的配置对照

### 3.1 源码级差异与安全修复红线
1. **`BlockPhysicsEvent` 旁路红线（P0 修正！）**：
   - Paper `NeighborUpdater.java.patch`（`5d4f9bd0` L9–25）明确检查事件取消状态；`Paper#12114` 确认该事件逻辑影响同刻门更新。
   - **严禁以“世界处于 `VANILLA_TECHNICAL` 策略”为由绕过已注册监听器**——这会静默吞掉领地保护/反作弊插件的 `setCancelled(true)`！
   - **唯一合法的零开销旁路条件**：**有效监听器集合为空（`HandlerList` 无活跃监听器）且注册版本号一致**；一旦存在任何监听器，必须正常派发。
2. **`PistonBaseBlock` 推块移除顺序**：`allow-piston-duplication: false` 时 Paper 在放 B36 后立即清空旧位并重读状态，偏离原版先全量放 B36 再集中清 `deleteAfterMove` 的顺序。
3. **CraftBukkit 推迟非玩家 `Entity.handlePortal()` 至 `postTick()`**：改变矿车/物品/生物触发传送门的子刻阶段。
4. **Paper `0031-Optimize-Hoppers.patch`**：1.12 简化 AABB 吸物、完整方块上方默认跳容器矿车检测、`setChanged()` 时机差异——建议在独立分支中用 Lithium 风格“库存版本缓存 + 精准失效”替换，并通过 L4 差分验证每刻比较器与吸物一致性。
5. **红石粉实现与其余差异**：`VANILLA`（默认，保留位置相关更新序）、`EIGENCRAFT`、`ALTERNATE_CURRENT`（须每区域/线程独立 `WireHandler`，且注意 `Paper#7852` QC 粘连与中间态侦测器差异）；共享实体 `RandomSource` 影响 RNG 预测；Starlight 消除光照抑制。

### 3.2 Paper / Spigot 配置对照表（P0 修正 `max-entity-collisions` 与全局作用域警告）

> **硬性纪律**：**取消“生电预设一键强覆整套配置”的做法**。每一项开关必须按**实际 26.2 源码行为、配置作用域（全局 vs 每世界）与边界值**逐项测试验证。尤其 `paper-global.yml` 下的 `unsupported-settings` 是**全服全局生效**的，无法天然按世界隔离，高风险复制/破坏机制**不得**随预设在公网多世界服强行全服开启！

| 配置文件 & 作用域 | 参数项 | 默认值 | 原版对照参考值（须逐项 26.2 实测） | 关键源码核验与风险说明 |
| :--- | :--- | :---: | :---: | :--- |
| `paper-world-defaults.yml`（每世界） | `collisions.max-entity-collisions` | `8` | **`2147483647`**（`Integer.MAX_VALUE`） | **P0 修正**：Paper 26.2 `LivingEntity.java.patch`（L1479–1490）写为 `if (this.numCollisions >= max) break;`——**设为 `0` 会直接跳出循环彻底禁用推挤，绝非无限！**须对照 Paper 近原版指南的 `2147483647` 实测。 |
| `spigot.yml`（每世界） | `max-tnt-per-tick` | `100` | `0`（须 26.2 实测确认禁用上限） | 默认 100 会延后大量 TNT 引发世吞/炮台损坏 |
| `spigot.yml`（每世界） | `entity-activation-range` | 16–64 格 | 按实体类别调至视距/不冻结范围 | 默认会冻结远处掉落物水流/冰道、矿车与村民 |
| `spigot.yml`（每世界） | `merge-radius`（`item`/`exp`） | `2.5` / `3.0` | `0.5` / `0.5` | 默认过大导致隔墙/隔蜂蜜块合堆，破坏分类对齐 |
| `paper-world-defaults.yml`（每世界） | `chunks.delay-chunk-unloads-by` | `10s` | `0s` | 延迟卸载 200gt 破坏瞬时卸载与滞留逻辑 |
| `paper-world-defaults.yml`（每世界） | `entities.spawning.per-player-mob-spawns` | `true` | `false` | 开启会按玩家切分刷怪帽，破坏全服伪和平 |
| `paper-world-defaults.yml`（每世界） | `hopper.cooldown-when-full` / `ignore-occluding-blocks` | `true` / `false` | `false` / `true` | 影响满箱漏斗时钟与内嵌漏斗矿车 |
| `paper-world-defaults.yml`（每世界） | `max-arrow-despawn-invulnerability` | `200` | `-1`（须验证源码分支） | 影响气泡柱/活塞箭矢滞留触发器 |
| `paper-global.yml`（**全服全局**） | `misc.catchup-ticks` | `5` | `0` | 补帧连跑多刻会打乱节拍同步 |
| `paper-global.yml`（**全服全局**） | `unsupported-settings.*`（活塞复制、无头活塞、破基岩、末地门刷沙、绊线钩、砂轮超堆叠） | `false` | **仅限服主显式单独确认** | **无法按世界隔离**；严禁由默认预设强制全服开启，须在预检页显式警示风险 |

---

## 四、Folia `ver/26.2.x`（`acf6733`）源码实测与精准修正清单

### 4.1 【已实证复现 · Phase 0D 首个独立修复】`LevelChunkTicks.offsetTicks()` 优先级丢失
- **源码位置**：`0001-Region-Threading-Base.patch` L20071–20083，调用了 4 参数 `ScheduledTick` 构造器，丢弃 `entry.priority()`。
- **真实 JAR 复现结果**（Microsoft OpenJDK 25.0.4 + Folia 26.2 build 7 `14b7fee`，`OffsetProbe.java`）：
  - `offset = 0`：**0/7** 改变，同刻 `HIGH` vs `NORMAL` 出队序为 **`high, normal`**；
  - `offset = +7`：**6/7** 档错误退化为 `NORMAL`，同刻出队序反转为 **`normal, high`**；
  - `offset = -7`：**6/7** 档错误退化为 `NORMAL`，同刻出队序反转为 **`normal, high`**。
- **完整修复与验证要求**：
  - 改用 5 参数构造器保留原 `entry.priority()` 与 `entry.subTickOrder()`；
  - 同步核对 `LevelTicks` 的 `nextTickForContainer`（L20108–20125）、重复调度去重、区块卸载再读，以及**方块刻与流体刻两条路径**；
  - 覆盖 0 / 正 / 负偏移、全部 7 档优先级、同刻序、逾期刻与执行预算耗尽，并补真实区域合并/拆分与重启联测。

### 4.2 火把燃尽历史、拆分事件与 Patch `0004` 边界守卫（精准修订）
1. **火把燃尽历史（`redstoneUpdateInfos`）**：`RegionizedWorldData.merge()`（L3011–3020）将偏移后的记录直接尾插至 `ArrayDeque`，而 `RedstoneTorchBlock`（L18380–18391）仅从队首清理。**具体反例**：当前时刻 `100`，队首为 `98`，合并尾插一条偏移后为 `30` 的旧项，过期项 `30` 会被队首 `98` 长期挡住无法清理，引发异常燃尽！
   - **修复**：合并时按偏移后时间戳做**稳定归并排序**，并专项测试 `60 / 61` 刻燃尽临界值。
2. **区域拆分 `blockEvents`（L3078–3089）**：源码仅在目标映射 `into == null` 时不转交。须区分**“暂时无主”与“真正卸载”**，先与原版 26.2 卸载行为对照，**严禁无条件在新世界实例中重放旧方块事件**。
3. **Patch `0004` 更新守卫（修正首轮“25 格内必丢”的过宽表述！）**：
   - 经逐行核验 `0004-Prevent-block-updates-in-non-loaded-or-non-owned-chu.patch`（L93–132）与 `TickThread.isTickThreadFor`（Paper patch L64–71、L125–151）：守卫将“目标区块是否已加载”与“以目标为中心 `±25` 方块换算出的区块范围内所有 section 是否同属当前区域”**分开判定**，并非附近任意未加载区块就必然丢弃（绊线另有 `4` 格路径）。
   - **修复策略**：**绝不可直接删除守卫**（否则直接跨区竞态崩溃）；应记录目标坐标、归属范围与拒发原因，覆盖正负坐标、24/25/26 格临界、已加载异主与同主未加载四种组合，并证明用例真实触发了区域分界（普通区块线不保证产生区域分界）。

### 4.3 强效硫磺（26.2）与幽匿时钟关系（修正首轮绝对化表述）
- **源码核验（Folia 26.2 build 7）**：`PotentSulfurBlockEntity` 多处读取的是 `getGameTime()`（非红石快照，L17780–17791）；幽匿振动候选选择亦读取 `getGameTime()`，振动传播按倒计时逐刻递减，而 `SculkSensorBlock` 的激活与冷却经 `scheduleTick` 推进（红石时间，L17825–17840）。
- **严谨结论**：**出现两种时钟差并不自动证明每一次喷发都会产生错误**。必须在 L4 中分周期/持续喷发、低 TPS、暂停、区域合并与重启场景，同步记录喷发起止、游戏事件、振动到达、信号边沿、冷却、两种时钟及实体冲量，以实测数据定位首次偏差。

### 4.4 末影珍珠与下界传送门区块加载器（修正首轮过强断言）
1. **末影珍珠加载器（修正！）**：Folia 确实移除了 `ThrownEnderpearl` 中的玩家登记逻辑（L16804–16816，影响玩家登出/重登联动），**但 Moonrise 仍按实体 ID 维护 `ENDER_PEARL_TICKER` 区块票据（L179–254）**。因此**不能断言 26.2 Folia 已彻底失去全部生存区块加载机制**！必须按场景拆分实测：在线持久加载、玩家登出、玩家死亡、重启持久化、票据等级与寿命。
2. **下界传送门与非玩家建门（修正！）**：`Folia#198` 维护者已区分“传送门加载票据存在”与“跨区异步传送延迟”；同时经 `javap` 与 Paper `NetherPortalBlock.java.patch`（L91–105）核验，**原版 `getExitPortal` 查不到出口时调用 `PortalForcer.createPortal` 本身并未限定仅限玩家**（`canCreatePortal` 过滤是 CraftBukkit/Paper 注入的条件），因此“一刀切禁掉所有非玩家建门”缺乏原版依据！应按**玩家/物品/矿车 × 已有门/无门 × 跨维双向 × 登出/死亡/重启**建立完整对照矩阵并与原版 26.2 逐项对拍。
3. **跨维正反馈积压（`Folia#469`）**：注意 `#469` 仅为社区功能提议；即使两维度时钟一致或放同一线程，只要上游生产率长期大于下游消费率，队列依然会增长。根本解是**源端移出前预留目标容量、票据与操作号，限定数量/字节/在途年龄/每刻消费量，并在目标不足时向源端施加显式背压**（每操作单一有效所有者、单一终态、重复完成幂等）。

---

## 五、多线程同步边界与实验性屏障架构（R2 严谨版）

### 5.1 明确删除无证明表述，改用“具名用例 + 支持条件”
首轮文档中的“P-Complete”“100% 比特等价”缺乏形式化证明，已正式移除。多线程下存在的真实隐式耦合包括：共享 `RandomSource`、全局刷怪配额、插件状态，以及 `AtomicLong` `subTickCount`（L17809–17814，虽提供唯一序号但分配先后受线程交错影响）。
- **刷怪配额与同刻副作用**：在刻尾统一结算无法追回本刻内已经发生的刷怪/交互副作用，只能在原观察点裁决或预先分配可用额度。
- **全局屏障的局限**：若区域 A 在刻 `T` 产生跨区移交，而区域 B 在并行期间已执行完 `T` 的消费阶段，刻尾统一提交**无法补回 B 在刻 `T` 内的观察**！因此必须区分：
  - *同刻双向可见契约*（须在同一区域/同一执行域内串行，禁止事后补发到 `T+1`）；
  - *允许 `T+1` 可见的移交*（方可走有界信箱在刻间提交）。

### 5.2 同步模型演进路径（响应 ADR-002 与 Astra §1–§2）
1. **默认基线保留上游独立时钟**；先将全局锁步（`BARRIER_SYNC`）作为**默认关闭的实验原型**实现与压测。
2. **严禁删除 `STATE_TRANSIENT`**：保持 Folia 四项区域不变量与延迟合并语义，并涵盖 `runTasks` 执行权（L5508–5524）。屏障提交严格走三阶段协议：**封口**（停止向旧世代发执行权，工作线程到点即归还执行器，禁止 `R > W` 占线程等未调度区域）→ **移交**（确认写入者归零，确定序迁移拓扑/计划刻/事件/火把/实体/票据/未完成传送，提交期禁插件/网络/磁盘/同步加载/内联 Future）→ **发布**（统一发布点切换，旧句柄失效，超时且旧线程仍可写时立即停写或停进程恢复一致检查点）。
3. **时钟原点对齐**：显式统一世界恢复、新区创建（修正 `redstoneTime = 1` 起点差）、暂停、空闲唤醒与拆合的时间基准，并独立保留 26.1+ 可暂停/变速的 `world_clock`。
4. **局部子集群屏障的准入门槛**：当前仅先记录因果边（边界物理、已知双向门、珍珠归属、乘客链、全局配额、同步插件调用）的最大连通分量、寿命与合并频率，**不提前改写调度器**；待 100/200/300 人配对回放压测证明慢区与健康区长期隔离且停等占主导后，再决定是否启动分域原型。
