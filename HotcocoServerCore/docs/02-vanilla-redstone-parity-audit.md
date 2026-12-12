# 02. 原版红石与技术向特性全量审计（Paper & Folia vs. Minecraft 26.2 · Round 2 定稿版）

> **Round 2 补强说明**：本版已并入 **GPT 6.3 Astra Round 2** 新增的 `TickHandoffProbe.java` 实测数据（253 次辅助断言、12 次优先级变化、2 次限额=1 错序、存档解包 `subTickOrder` 重编号 `42 → -1` 现象），并在 §4.1 补齐 **Phase 0D 四项新增准出判据**（内存合并、迁移后新队首回调、预算耗尽与持久化双套断言、真实拓扑覆盖要求）。

---

## 一、严重度分级总览

| 级别 | 定义 | 代表性根因与当前证据状态 |
| :---: | :--- | :--- |
| **S0 — 架构/并发边界** | 与区域独立时钟、跨区所有权及并发非确定性直接耦合，须定义明确契约边界与适用范围 | `redstoneTime` 与 `globalGameTime` 偏移；跨区同刻因果无法由事后刻尾提交补回；大连通机器合并为单区执行；全局锁步尾延迟传播；Starlight 消除光照抑制 |
| **S1 — 已证实源码级缺陷** | 直接破坏核心红石/技术向机制或阻断自动化验证 | **已双探针真实 JAR 复现**：`LevelChunkTicks.offsetTicks()` 非零偏移清空 6/7 档 `TickPriority` 并在预算 1 下反转 `HIGH`/`NORMAL` 出队序；Folia `GameTestServer.tickServer()` 抛异常且未注册 `/test`/`/tick`；CraftBukkit 推迟非玩家 `Entity.handlePortal()` 至 `postTick()`；Paper `BlockPhysicsEvent` 破坏同刻门更新（`Paper#12114`）；`Folia#470`/`#531`/`#545` |
| **S2 — 配置默认与作用域差异** | Paper/Spigot 开箱默认值偏离原版技术向行为（须逐项按版本、作用域与边界值验证，禁止盲目全套强覆） | `max-entity-collisions`（默认 `8`，**`0` 会提前退出，无限须对照 `2147483647`**）、`max-tnt-per-tick: 100`、`entity-activation-range`、`merge-radius`、`delay-chunk-unloads-by: 10s`、`per-player-mob-spawns: true`、`hopper.cooldown-when-full: true`、全局 `unsupported-settings`（无法天然按世界隔离） |
| **S3 — 边缘微刻/引擎差异** | 影响特定红石电路、火把燃尽、边界更新或 RNG 操纵 | `redstoneUpdateInfos` 合并尾插堵住队首清理；`split()` 无目标映射时不转交 `blockEvents`；Alternate Current/EigenCraft 更新顺序差异；Paper `0031-Optimize-Hoppers`；共享实体 `RandomSource`；`AtomicLong` `subTickCount` 跨线程分配次序交错 |

---

## 二、Vanilla 26.2 单线程执行模型

在原版 `MinecraftServer` 中：
- **入站数据包处理**：`MinecraftServer.processPacketsAndTick()` **可在 `tickServer()` 之前处理排队数据包**，而非 `ServerLevel.tick()` 的固定末阶段。重放输入顺序须区分“网络到达 → 逻辑入队点 → 单连接序号 → 同域跨玩家执行顺序”（`Folia#531` 不要求全服每个包竞争单一全局序号锁）。
- **`tickChildren()` 内依次推进 `ServerLevel.tick()`**：世界边界/天气/昼夜/`gameTime` → 计划方块刻（`blockTicks`，经 `CollectingNeighborUpdater` 执行 NC `[W,E,D,U,N,S]` 与 PP `updateShape()`）→ 计划流体刻（`fluidTicks`）→ 袭击/刷怪/随机刻 → 方块事件队列（`runBlockEvents`，活塞 B36/音符盒/箱子/钟/刷怪笼）→ 实体刻（`entityTickList`，含 `baseTick()`/`AbstractMinecart.tick()` 内 `handlePortal()`）→ 方块实体刻（`blockEntityTickers`，含 B36 落地、漏斗、幽匿、强效硫磺方块实体等）。
- **计划刻排序差异**：原版容器内 `DRAIN_ORDER` 与到期容器间 `INTRA_TICK_DRAIN_ORDER` 不同；修复计划刻须覆盖逾期刻与执行预算耗尽，严禁重排全服统一 `subTickOrder` 序号。

---

## 三、Paper / Spigot / CraftBukkit 层面差异与配置对照

### 3.1 源码级差异与安全修复红线
1. **`BlockPhysicsEvent` 旁路红线**：Paper `NeighborUpdater.java.patch`（`5d4f9bd0` L9–25）明确检查事件取消；`Paper#12114` 确认其影响同刻门更新。**严禁以世界策略绕过已注册监听器**——仅在**有效监听器集合为空且注册版本号一致**时允许旁路；有监听器必须正常派发。
2. **`PistonBaseBlock` / `Entity.handlePortal()` / `0031-Optimize-Hoppers`**：分别涉及推块旧位移除序、非玩家传送门触发子刻阶段、1.12 简化漏斗 AABB 与 `setChanged()` 时机；均须独立分支逐项对照原版 26.2 实测。
3. **红石粉实现与其余差异**：`VANILLA`（默认）、`EIGENCRAFT`、`ALTERNATE_CURRENT`（须每区域/线程独立 `WireHandler`，关注 `Paper#7852`）；共享实体 `RandomSource`；Starlight 消除光照抑制。

### 3.2 Paper / Spigot 配置对照表（禁止整套默认强覆，须逐项按 26.2 源码实测）

| 配置文件 & 作用域 | 参数项 | 默认值 | 原版对照参考值（须逐项实测） | 源码核验与风险说明 |
| :--- | :--- | :---: | :---: | :--- |
| `paper-world-defaults.yml`（每世界） | `collisions.max-entity-collisions` | `8` | **`2147483647`** | Paper `LivingEntity.java.patch`（L1479–1490）遇 `numCollisions >= max` 立即 `break`，**设 `0` 会提前退出禁用推挤** |
| `spigot.yml`（每世界） | `max-tnt-per-tick` | `100` | `0`（须 26.2 实测确认语义） | 默认 100 延后大量 TNT |
| `spigot.yml`（每世界） | `entity-activation-range` | 16–64 格 | 按类别调至不冻结范围 | 默认冻结远处掉落物/矿车/村民 |
| `spigot.yml`（每世界） | `merge-radius`（`item`/`exp`） | `2.5` / `3.0` | `0.5` / `0.5` | 默认过大导致隔墙合堆 |
| `paper-world-defaults.yml`（每世界） | `chunks.delay-chunk-unloads-by` | `10s` | `0s` | 延迟卸载 200gt |
| `paper-world-defaults.yml`（每世界） | `entities.spawning.per-player-mob-spawns` | `true` | `false` | 影响全服刷怪上限/伪和平 |
| `paper-world-defaults.yml`（每世界） | `hopper.cooldown-when-full` / `ignore-occluding-blocks` | `true` / `false` | `false` / `true` | 影响满箱时钟与内嵌漏斗矿车 |
| `paper-world-defaults.yml`（每世界） | `max-arrow-despawn-invulnerability` | `200` | `-1`（须验源码分支） | 影响气泡柱/活塞箭矢触发器 |
| `paper-global.yml`（**全服全局**） | `misc.catchup-ticks` | `5` | `0` | 补帧连跑多刻 |
| `paper-global.yml`（**全服全局**） | `unsupported-settings.*` | `false` | **仅限服主显式单独确认** | **无法按世界隔离**，高风险行为不得随预设强制全服开启 |

---

## 四、Folia `ver/26.2.x` 源码实测与 Phase 0D 四项准出判据

### 4.1 【已双探针复现 · Phase 0D 唯一首修 `F₁`】`LevelChunkTicks.offsetTicks()` 优先级丢失
- **源码定位**：`0001-Region-Threading-Base.patch` L20071–20083 调用 4 参数 `ScheduledTick` 构造器，丢弃 `entry.priority()`。
- **两轮真实 JAR 探针实测**（OpenJDK 25.0.4+7 + 未修改 Folia 26.2 build 7 `14b7fee`）：
  - `OffsetProbe.java`（单队列）与 `TickHandoffProbe.java`（真实 `LevelTicks.merge → split → tick(budget=1) → pack/unpack`）：
    - `Δ = 0`：优先级变化 **`0/7`**，限额 `1` 时出队序为 **`high (T=100) → normal (T=101)`**；
    - `Δ = +7`：优先级变化 **`6/7`**，限额 `1` 时出队序反转为 **`normal (T=107) → high (T=108)`**；
    - `Δ = -7`：优先级变化 **`6/7`**，限额 `1` 时出队序反转为 **`normal (T=93) → high (T=94)`**；
    - 累计 `aux_checks = 253`、`priority_changes = 12`、`order_mismatches = 2`，探针按预期返回失败码 **`2`**（修复后须返回 **`0`** 且两项差异均为 `0`）。
  - **关键持久化发现（两组独立实验）**：
    - *单元素保存实验*：内存迁移中 `subTickOrder` 保持不变（如 `42`），在时钟 `90` 保存为剩余延迟 `10`，以 `500` 解包后触发刻为 `510`，单元素 `subTickOrder` 被重建为 `-1`；
    - *双同优先级重编号实验*：时钟 `100` 下两个同优先级项（触发刻 `106`，剩余延迟 `6`）与一个逾期项（触发刻 `97`）打包后以 `900` 解包，逾期项为 `897`，两个同优先级项在 `906` 仍保持 `early → late` 相对顺序但子序号被重排为 `-3`/`-2`。
    - 因此 **0D 绝不可要求 `subTickOrder` 跨保存绝对值相同**，而应校验剩余延迟、优先级与同容器相对顺序！
- **Phase 0D 必须全部通过的四项准出判据**：
  1. **内存合并**：严格区分区域 `currentTick` 偏移与红石时间差（L2949–2984），令 `Δ = 目标红石时钟 − 来源红石时钟`；仅移动来源队列 `trigger` 一次，保留 `type`、`pos`、`priority`、`subTickOrder` 与剩余延迟；覆盖同刻同优先级、多容器、负坐标、空队列、连续两次偏移及已存在的目标队列。
  2. **索引、去重与迁移后新队首回调**：核对容器与 `nextTickForContainer` 索引（L20108–20157）同步移交；按静止点查有效目标下一触发时间、清空后索引与去重释放；验证旧对象已失去执行权（不能只断言旧 Map 为空）；**合并及拆分后分别向目标容器插入更早的新队首，验证回调（L20169–20180）正确更新新拥有者的队列，且旧区无第二次触发！**
  3. **预算耗尽与持久化两套断言**：区分 `DRAIN_ORDER` 与 `INTRA_TICK_DRAIN_ORDER`；测逾期项与每刻预算 `1`，确认余项不饿死、不重复；保存再读按**剩余延迟、优先级、同容器可观察顺序与合法引用**比较，确认待解包相对延迟不被重复偏移，且不断言 `subTickOrder` 跨重启绝对数字相同。
  4. **真实拓扑实测**：精确 `0 / +7 / -7 × 七档` 放在可控队列层；真实世界为**方块与流体分别建独立用例**，留存源/目标世代、实际 `Δ`（正负方向分别命中非零偏移，无法稳定命中精确值时记录覆盖缺口）、合并/拆分事件、到期轨迹与磁盘重启读回；**仅经过两个区块或未发生实际所有权转移的运行不得计为通过**。

### 4.2 火把燃尽历史、拆分事件与 Patch `0004` 边界守卫
1. **火把燃尽历史（`redstoneUpdateInfos`，0D 之后独立 PR 修复）**：`merge()`（L3011–3020）偏移后尾插遇 `RedstoneTorchBlock`（L18380–18391）只从队首清理，如当前 `100`、队首 `98`、尾插 `30` 会挡住过期清理。改为按偏移后时间戳稳定归并排序，测 `60/61` 刻临界。
2. **拆分 `blockEvents`（L3078–3089）**：仅在 `into == null` 时不转交；区分暂时无主与真正卸载，对照原版卸载行为，禁止无条件在新世界实例重放旧事件。
3. **Patch `0004` 更新守卫（L93–132 & Paper patch L64–71, L125–151）**：将目标是否已加载与 `±25` 方块换算区块范围内 section 是否同属当前区**分开判定**（绊线另有 4 格路径）。**严禁直接删守卫**；记录目标、归属范围与失败原因，覆盖正负坐标、24/25/26 格、已加载异主与同主未加载，且须证明真实触发了区域分界。

### 4.3 强效硫磺（26.2）、末影珍珠与下界传送门（精确源码边界）
- **强效硫磺**：Folia 26.2 build 7 `PotentSulfurBlockEntity` 多处读 `getGameTime()` 快照（L17780–17791），振动选择读 `getGameTime()`、传播倒计时递减、`SculkSensorBlock` 激活/冷却用 `scheduleTick`（红石时间，L17825–17840）。时钟差不自动证明每次必错；分周期/持续喷发、低 TPS、暂停、合并与重启定位首次偏差。
- **末影珍珠**：Folia 移除了玩家登记（L16804–16816），但 **Moonrise 仍按实体 ID 维护 `ENDER_PEARL_TICKER`（L179–254）**，不能断言生存区块加载全部失效；须拆分在线、登出、死亡、重启、票据等级与寿命逐项实测。
- **下界传送门**：原版 `NetherPortalBlock#getExitPortal` 查不到出口时调用 `PortalForcer.createPortal` 本身未限定仅玩家（`canCreatePortal` 系 Paper/CraftBukkit 条件，L91–105），不能无依据一刀切禁掉非玩家建门；按玩家/物品/矿车 × 已有门/无门 × 跨维双向 × 登出/死亡/重启建立对照矩阵。对于 `#469` 跨维积压，无论是否同线程均需**移出前预留容量/票据/操作号 + 上游显式背压 + 单所有者单终态幂等**。

---

## 五、多线程同步边界与实验性屏障架构（ADR-002）

- **移除无证明表述**：不宣称“P-Complete”或“100% 比特等价”，改以**具名用例 + 支持条件 + 反例**表达；承认共享 RNG、全局配额、插件状态与 `AtomicLong` `subTickCount`（L17809–17814）造成的隐式依赖。
- **保留 `STATE_TRANSIENT` 与独立时钟基线**：0A 维持上游默认调度；全局锁步作为默认关闭的实验原型（另行评审），严禁删除 `STATE_TRANSIENT`，涵盖 `runTasks` 执行权（L5508–5528），落实“封口 → 移交 → 发布”协议与时钟原点统一（重设 `redstoneTime = 1` 起点差并保留可暂停/变速 `world_clock`）。明确全局屏障不能事后补回区域 B 在刻 `T` 内已错过的消费观察，也不能在刻尾追回刷怪配额的当刻副作用；待 100/200/300 人配对压测后再决断默认模式与是否立项局部屏障。
