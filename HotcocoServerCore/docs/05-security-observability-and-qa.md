# 05. 安全加固、可观测性、6 层自动化验证金字塔与 S 级高阶能力

> **核心理念**：项目主不懂 Java 编程，依赖 AI 编码代理 + **GPT 6.3 Astra** 持续迭代一个多线程服务端核心。在这种情况下，**“肉眼信任代码”是极其危险的——自动化实证验证、零停机可观测性与原版安全护栏才是项目主的眼睛与保险丝。**

---

## 一、原版安全的纵深防御与漏洞加固（绝不误伤生电）

Minecraft `26.2` + Folia 多线程面临**双层攻击面**（经典协议/数据炸弹 + Folia 专属拓扑/并发 DoS）。必须严格切分两条防线：**Always-On 协议与内存安全层（零生存玩法副作用）** vs **Policy-Scoped 玩法策略层（按世界配置，绝不在生电世界偷开）**。

| 攻击向量 | 26.2 / Folia 具体机制 | 原版安全防御方案（Always-On） |
| :--- | :--- | :--- |
| **Netty 洪水与解压炸弹** | 畸形 VarInt 帧、zlib 压缩炸弹、`CommandSuggestion`/`ContainerClick`/`SignUpdate` 洪泛、Folia `#454`（配置阶段 Netty 死锁按需崩服）与 `#520`（滥发 `ServerboundFinishConfigurationPacket` 致 TPS 暴跌） | 解码前硬封顶未压缩体积（`<= 8 MiB` 流式校验）；令牌桶 `packet-limiter` 分包限流；启用 26.2 原生 `chat-spam-threshold-seconds` 与 `command-spam-threshold-seconds`；修复 `#454`/`#520` 配置态限频与非阻塞切换；强制 Velocity 4.0 HMAC 转发 + 防火墙屏蔽直连端口。 |
| **DataComponent 与 NBT 炸弹** | 1.20.5+ 物品改用结构化 DataComponents：深层嵌套 `bundle_contents`/`container`（潜影盒套娃）、超长 JSON `TextComponent`、成书选择器（`@e[...]`）、26.2 `sulfur_cube_content` 与置物架/铜箱负载 | 在 `StreamCodec` / `NbtAccounter` 解包层强加递归深度与总字节预算；Paper `item-validation` + `resolve-selectors-in-books: false` + 创造模式槽位包服务端净化。 |
| **区块封禁（Chunk Ban）与书封** | 密集高数据告示牌/头颅/容器导致 `ClientboundLevelChunkWithLightPacket` 撑爆客户端反序列化 | 出站区块包字节守卫（逼近上限时剥离非关键视觉渲染负载或隔离异常方块实体而非踢掉正常玩家）；仅在极端病理阈值（如单区块 >500 方块实体或 >1,000 投射物）触发安全隔离，不影响正常生电。 |
| **非法物理与 26.2 新实体边界** | `NaN`/`Infinity` 坐标、极值速度向量、26.2 `minecraft:friction_modifier`（`0–2048`）、硫磺魔方分裂/发射器换块联级、强效硫磺间歇泉速度叠爆 | 入口与移动积分强制 `Double.isFinite()` 钳位；监控硫磺魔方联级分裂与发射器异常频率。 |
| **地图 ID 与实体 ID 耗尽** | 恶意刷空地图打爆 `data/minecraft/maps/` 与全局区；16+ 线程高吞吐服长期运行可能导致 32 位 `Entity.ENTITY_COUNTER` 溢出回绕 | 每玩家地图创建速率限制；遥测监控 `ENTITY_COUNTER` 水位，达 75%（`~16 亿`）告警并触发 **Transfer Packet 零停机滚动切服**。 |
| **Folia 专属：恶意区域合并 / 拓扑抖动 / 死锁 DoS** *(极高危!)* | 攻击者用鞘翅链、珍珠/传送门、活塞桥将分散区域拉入 `mergeRadius`，把 16 核服务器强行坍缩成 **1 个过载单核**；或在边界反复横跳触发持续合并/拆分停顿；或压垮全局区 | ① 每玩家区块加载/生成限速 + 高合并频率下鞘翅加载节流；② 合并/拆分迟滞冷却防抖；③ 超级热点拥挤区可选触发紧急子分片（参考 BetterMultiThreaded 将 151 人单区 90.2 MSPT 压至 ~15 MSPT 的思路）；④ 全局区 `max-joins-per-tick` 限流；⑤ **ArchUnit + 看门狗严禁在刻线程做无界阻塞 `.join()`**。 |

---

## 二、内建一等可观测性与零重启热调优（`hotcoco-telemetry`）

现有第三方 Prometheus 插件（如 `minecraft-prometheus-exporter`）在 Folia 上**完全不支持 `mc_tps` 和 `mc_tick_duration`**，因此必须将观测能力直接内建进 `hotcoco-scheduler`（控制开销 `<1%`）：

1. **每区域 HDR 延迟直方图与截止迟到度（Deadline Lateness）**：
   - 追踪每区域 5s/15s/1m/5m/15m TPS 与 MSPT 的 `p50 / p95 / p99 / p99.9 / max`、超 50ms 刻计数；
   - 追踪**预定起刻 vs 实际起刻迟到时间（Lateness）**——一眼区分“线程池核不够（排不上队）”还是“单区域太重（单核跑不完）”；
   - 自动化**热点探测器**：任何区域超 30 MSPT 自动拆解分阶段耗时（实体、方块实体、计划刻、随机刻、发包、插件）并标出最重 Top-$K$ 区块坐标。
2. **JDK 25 原生 JFR 插件级 CPU 与锁争用归因**：
   - 充分利用 JDK 25 三大 JFR 里程碑 JEP：**JEP 518（协作采样，消安全点偏差）**、**JEP 509（Linux 内核计时器无偏 CPU-Time 采样）**、**JEP 520（热方法动态计时追踪）**。
   - 按栈帧 `PluginClassLoader` 自动映射出**每插件每区域 CPU 占比、事件监听耗时直方图与锁争用事件（`JavaMonitorEnter`/`ThreadPark`）**——能第一时间自动揪出类似 `Folia#530` 的锁核弹！
3. **Prometheus / OpenTelemetry 导出与基数防爆**：
   - 内建鉴权 `/metrics` 与 OTLP 推送；**严禁把动态生灭的 `region_id` 作为 Prometheus Label**（防撑爆 TSDB），而是向 Prometheus 导出全服区域 MSPT 分布直方图、最差区域 TPS/MSPT、超阈值区域计数与每世界汇总，精确每区域明细通过按需 REST `/api/v1/regions` 和游戏内 `/tpsbar` / `microTiming` 查看。
   - 完整兼容 **Spark**（修复 `Folia#299`），并内建 **AI 诊断快照导出器**：一条命令输出紧凑 JSON（最差区域、JFR 插件 CPU Top 帧、合并/拆分风暴、GC 停顿、当前配置），直接喂给 **GPT 6.3 Astra** 排障！
4. **无锁原子热重载（Zero-Restart Dynamic Tuning）**：
   - 全局/每世界/每区域配置封装为不可变 Java `record` 快照，通过 `VarHandle` 原子切换，各区域仅在 `tickStart` 读取一次，实现零锁、刻内一致的在线动态调参（热增减 `TickThreadRunner`、热切策略 Profile、攻击期动态收紧 `packet-limiter`、带 Schema 校验与失败自动回滚）。

---

## 三、专为“非 Java 项目主 + AI + Astra”打造的 6 层自动化验证金字塔

> **硬性纪律**：Folia 上游曾以 `0003-Fix-tests-by-removing-them.patch` 直接跳过单元测试。HotcocoServerCore 反其道而行之——**任何 AI 代理若弱化、跳过或删除测试与断言，CI 与 GPT 6.3 Astra 必须直接打回！**

```
             ┌────────────────────────────────────────────────────┐
             │ L6: SoulFire 200假人压测 + 漏洞Fuzz + JMH微基准     │ (Tier-2 PR / 夜间回归)
             ├────────────────────────────────────────────────────┤
             │ L5: JetBrains Lincheck + jcstress + 区域混沌模糊测试 │ (并发线性化与零死锁证明)
             ├────────────────────────────────────────────────────┤
             │ L4: 官方 Vanilla 26.2 服务端逐刻差分对拍 Oracle     │ (比特级原版红石等价证明)
             ├────────────────────────────────────────────────────┤
             │ L3: Mojang 原生 GameTest (--verify=true 100×旋转)   │ (红石与26.2新机制回归库)
             │     + 方块化红石机关测试包（不懂Java也能录测试！）   │
             ├────────────────────────────────────────────────────┤
             │ L2: Paper ~7,500 JUnit + Folia API契约 + PITest变异 │ (API兼容与防AI空断言)
             ├────────────────────────────────────────────────────┤
             │ L1: ArchUnit字节码红线 + ErrorProne/NullAway +      │ (编译期/快速静态护栏 <60s)
             │     严格 TickThread 断言（含 Player 检查）           │
             └────────────────────────────────────────────────────┘
```

- **L1（静态字节码红线）**：`ArchUnit` 禁止区域/全局刻包内出现 `CompletableFuture#get/join`、`syncUninterruptibly`、未经 `@ThreadSafe` 标注的可变静态字段；`ErrorProne + NullAway + SpotBugs`；CI 强制 `-Dhotcoco.strictThreadChecks=true`。
- **L2（API 契约与防空断言）**：完整跑通 Paper 内置约 **7,485 个 JUnit 测试**（验证 26.2 硫磺方块/实体/属性注册与序列化往返）+ Folia/Hotcoco 调度器/跨区传送/热卸载世界契约测试 + 对核心修改类跑 **PITest 变异测试**（杜绝 AI 写空洞断言蒙混过关）。
- **L3（Mojang 原生无头 GameTest 框架 — 非 Java 项目主的超级神器！）**：
  - MC 1.21.5–26.2 服务端原生内置无头测试入口：
    ```bash
    java -DbundlerMainClass="net.minecraft.gametest.Main" -jar hotcoco-server.jar \
      --packs ./tests/gametest-packs --report=./build/reports/gametest-junit.xml --verify=true
    ```
  - `--verify=true` 自动将每个红石测试按 4 个 90° 朝向重复跑 **100 次**，一网打尽方向性、位置性与并发偶发 Bug，并输出标准 JUnit XML！
  - **最大亮点**：支持 **`type: "block_based"` 方块化测试**（在游戏内搭好红石机关，放上 `start`/`accept`/`fail` 测试方块导出 `.nbt` 结构即可永久锁定进 CI，**项目主完全不用写一行 Java 就能添加生电回归用例！**）。
  - 需改造 `GameTestRunner` 适配区域调度，强制同时测试**单区域内**与**横跨区域边界/触发合并拆分**两种场景，覆盖 QC、BUD、0-tick、中继器锁存、粘液块飞行器、漏斗分类、传送门/珍珠加载器、1.21.9 置物架/铜傀儡、26.2 硫磺魔方/强效硫磺间歇泉。
- **L4（官方 Vanilla 26.2 差分对拍 Oracle — 最强原版实证）**：
  - 并行启动**官方 Mojang Vanilla 26.2 JAR** 与 **HotcocoServerCore（`VANILLA_TECHNICAL` 模式）**，加载完全相同的确定性超平坦测试世界，用 `/tick freeze` + 脚本动作 + `/tick step N` 同步步进，在关键检查点导出测试包围盒内**全部方块状态 + 方块实体 NBT + 实体状态规范哈希**。
  - 任何 1 格或 1 刻偏差立即报错并输出精准 Diff（例如 `DIVERGENCE @ tick=42, pos=(14,64,-8): vanilla=piston_head[extended=true] != hotcoco=air`），彻底消灭主观争论！
- **L5（并发线性化与死锁证明）**：
  - **JetBrains Lincheck**（模型检测遍历线程交错，失败直接给出最小确定性交错复现轨迹，极利 AI 定位修复）覆盖 `hotcoco-scheduler`、区域状态转换、原子配置热切换、跨区移交队列；
  - **OpenJDK `jcstress`** 夜间验证弱内存模型（含 ARM64）下的 `VarHandle`/CAS 可见性；
  - **Folia 区域混沌模糊测试（5 分钟）**：30–50 虚拟实体并发高频跨区/跨维传送 + 鞘翅贴边反复横跳触发合并拆分风暴 + 同步世界加载/卸载 + 5 秒死锁看门狗（要求 0 死锁、0 线程越权、0 物品实体丢失复制）。
- **L6（真实协议压测与性能回退门禁）**：
  - **SoulFire**（JDK 25 原生多协议压测引擎）：200 假人分散扩展测试 + 150 假人聚集主城/恶意合并攻击测试 + 自动化漏洞包模糊攻击测试；
  - **JMH 微基准**（`-prof gc`）锁定热点路径（吞吐下降 >5% 或分配上涨 >10% 自动拦截 PR）。

---

## 四、超越常规核心的 S 级 2026 差异化能力（“想做的远远不止于这些。。。”）

1. **可插拔世界存储引擎（避开原始 Linear 的致命陷阱）**：
   - **`ANVIL_ZSTD`（默认）**：标准 `.mca` 布局 + Zstd（ID 127）+ 无锁 `ConcurrentHashMap` 文件句柄表，兼顾 -20–30% 体积、极速随机传送与 100% 原版工具兼容。
   - **`ECC_COW` / `BLINEAR_V3`（大探索服可选）**：吸取 2026 年实测教训——**原始 `.linear` 单字节损坏即毁 1,024 区块，且全区重压导致广泛 RTP 暴跌至 ~1 TP/s**；若需高压缩，必须采用带每区块 CRC32C/Hamming ECC 校验、原子临时文件+`fsync`+rename 与单区块坏块隔离的方案。
   - **`POLAR_INMEM`（大厅/小游戏/CI 测试世界可选）**：内存常驻模板格式（13 MB 大厅压至 ~105 KB），零磁盘 I/O 秒级加载。
2. **按世界/按坐标区域的动态策略配置文件（Policy Profiles）**：
   - 同一台服务器的不同世界或区域可在线热切不同策略：**`VANILLA_TECHNICAL`**（生电/原版 100% 还原 + `BARRIER_SYNC`）、**`SURVIVAL_SCALE`**（大规模生存 + 可选 AC 红石/异步寻路/动态视距降级/热点子分片）、**`LOBBY_HUB`**（只读 `POLAR_INMEM` + 关 AI 红石 + 极致发包限流）。
3. **三级区域故障隔离与玩家安全疏散（打破 Folia 单区异常炸全服）**：
   - 上游 Folia 任一区域抛未捕获异常即触发 `RegionShutdownThread` 关停全服（`Folia#378`）。HotcocoServerCore 升级为三级容错：
     - *Tier 1*：单实体/方块实体异常原地冻结隔离并转储 NBT + 插件栈；
     - *Tier 2*：单区域不可恢复异常或看门狗超时 → 立即抓 JFR 快照、**仅隔离该区域**（阻止脏数据写盘破坏存档），把该区在线玩家安全疏散至备用主城区域或经 Transfer Packet 移交备用节点，其余健康区域保持 20 TPS 毫发无损；
     - *Tier 3*：仅全局区或 JVM OOM 等全局不变量受损时才安全停机。
4. **Velocity 4.0 + Transfer Packet 两阶段零停机滚动升级 + JDK 25 AOT 秒启**：
   - `/hotcoco drain <target>` 执行两阶段事务移交（冻结状态 → 原子同步 → 目标预确认 → 发 `ClientboundTransferPacket`），零掉线、零刷物窗口；配合 JDK 25 AOT 缓存几秒拉起预热完毕的新节点，为**真正的全插件/核心热更新**提供 100% JVM 内存安全替代方案（彻底摒弃危险的 `/reload` 和 PlugMan），并辅以运行期**插件级熔断器**（在线静默/隔离异常插件监听器与任务而不泄漏 `ClassLoader`）。
