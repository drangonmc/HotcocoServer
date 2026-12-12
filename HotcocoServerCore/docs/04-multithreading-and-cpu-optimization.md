# 04. 多线程资源调度、硬件压榨与 Tier 1/2/3 优化全景蓝图

> **目标**：定位 Folia 现有线程调度模型的全部实测瓶颈，设计“最灵活的多线程 CPU 资源调配架构”，充分释放 **Java 25 + 现代多核硬件** 潜能，并对整个 Minecraft 生态的成熟优化做出严格的**原版安全性三级分类**。

---

## 一、Folia 现有调度架构与六大实测性能瓶颈

在 `PaperMC/Folia` `ver/26.2.x` 中，区域划分与调度核心参数（经源码实测确认）为：`gridExponent = 4`（每区段 `16×16` 区块 = `256×256` 格）、`emptySectionCreateRadius = 1`、`mergeRadius = 1`、默认调度器 `EDF`、默认静态线程数 `threads = -1`（约按物理核心 80% 静态切分）。

### 六大实测生产瓶颈（均有一手 Issue / 基准佐证）

| # | 瓶颈名称 | 实测影响与证据 | 根因剖析 |
| :---: | :--- | :--- | :--- |
| **1** | **`PoiManager` 全局监视器锁护航**（`Folia#530`, 2026.10–12） | 95 人 / 44 区域线程服上，活跃区域刻时间的 **31–36%** 都在等同一把锁（实际锁内工作仅占 1.3–1.6%，**20:1 锁放大**！） | `PoiManager.sectionsToVillage()`（夜间僵尸 `MoveThroughVillageGoal` 触发占 94%）每次读取都持排他 `synchronized (this.villageDistanceTracker)` 并调用 `propagateUpdates()`，把 44 个核心全串行化！ |
| **2** | **单区域热点坍缩（Single-Region Hotspot）** | 500 假人聚集在 `2000×2000` 区域时，Folia 暴跌至 **4.40 TPS**（甚至低于单线程 Purpur 的 5.25 TPS），其余 15–47 个核心彻底闲置 | `ThreadedRegionizer` 将相距 256–768 格内的玩家全合并进 **1 个单线程区域**；主城/PvP/大型生电基地完全无法享受区域多线程。 |
| **3** | **每世界全局 `ThreadedRegionizer` 锁**（`Folia#291`） | 鞘翅高速飞行、大范围 `/rtp` 或合并拆分时出现 10–400ms 全世界所有区域线程集体停顿 | `addChunk()`、`tryMarkTicking()`、`markNotTicking()` 争抢同一把每世界全局锁（2026 年底 Canvas 社区验证可用每区域锁/`ReentrantAreaLock` 化解）。 |
| **4** | **全局区同步卡死 & 区域线程同步写盘**（`Folia#474`, `#327`） | 全局区冻结 **5–30 秒**（全服 10,000ms+ 延迟尖峰）；单区域下线写盘卡顿最高 **5.26 秒** | `Connection.syncAfterConfigurationChange()` 在全局区无超时调 `syncUninterruptibly()`；`PlayerDataStorage.save()` 在区域线程同步压缩落盘。 |
| **5** | **Folia Netty Flush 合并退化 + 原版 256 项存储 LRU 锁** | 高人数下产生数千倍 `write()`/`sendmsg()` 系统调用风暴；超过 256 区域 RTP 时 `RegionFileStorage` 全局 `synchronized` LRU 缓存命中率暴跌并引发 `fsync` 卡顿 | Folia 移除了原版/Paper 每刻暂停并末尾合并 Flush 的机制（CanvasMC 恢复后显著降 CPU）；原版区块文件句柄表使用 256 上限全局同步 LRU。 |
| **6** | **静态线程池僵化与硬件无感知调度** | 开服/开荒期区块生成饿死、晚间高峰区块生成池闲置而主城满载；跨 AMD CCD（50–70ns Infinity Fabric）或跨 NUMA 迁移引发 **3–8ms MSPT 抖动**；伪共享（False Sharing）实测可致最高 **5.4× 减速** | 传统固定线程池无法随负载动态借调核心；Folia EDF 无线程-区域粘性，未做 P 核绑定、未隔离 SMT 超线程与网卡中断（IRQ）。 |

---

## 二、最灵活的多线程 CPU 资源调配架构设计（`hotcoco-scheduler`）

### 2.1 三级动态弹性 CPU 预算控制器（彻底超越静态线程池）
Minecraft 负载高度非平稳（跑图开荒时 ChunkGen 吃 70% CPU，高峰团战时 Region Tick + Entity Tracker + Netty 吃 85% CPU）。`hotcoco-scheduler` 采用**两级硬件分层 + 水位弹性控制器**：

1. **Tier 1 — 硬实时亲和度区域执行器（Pinned P-Cores）**：
   - 借鉴并演进 **CanvasMC `AFFINITY` 调度器**：单原子 `scheduleLock`（杜绝早期 Folia Beta 调度器的死锁/丢任务灾难）+ 每工作线程本地队列 + **粘性区域-线程亲和度** + 仅当区域逾期超过 `stealThresholdMillis`（默认 `3ms`）才跨线程窃取。
   - **中途任务排空（Mid-Tick Task Drain）**：区域提前完成刻任务（如 50ms 仅用 18ms）后，不盲目空转也不立即休眠——先排空本区中途任务（保留 `runTasksBufferMillis = 0.1ms` 截止缓冲），若剩余预算 `>5ms` 且无下一紧迫区域，临时向**热点子并行队列**借出算力！
   - **硬件拓扑感知绑定**：在 Linux（6.6+ **EEVDF** 调度器）下通过 `net.openhft:affinity` 将区域线程独占绑定至**非超线程兄弟的物理 P 核**（同一 AMD CCD 内优先聚集），并**强制留出 ≥50% 逻辑 CPU（SMT 兄弟线程 + E 核）**给 GC、Netty、区块生成与 I/O，规避核心争抢与 NIC IRQ 干扰。
2. **Tier 2 — 水位驱动弹性共享池（Unpinned Cores / SMT / E-Cores）**：
   - 统一托管 ChunkGen（C2ME 风格无中心调度器并行生成）、子区域后置并行广播、异步寻路、异步刷怪预计算与区块压缩。
   - **闭环反馈调配**：每 20 刻采样一次全服 `p95 Region MSPT` 与线程就绪延迟：
     - `p95 MSPT < 25ms`：自动放宽 ChunkGen / 世界预生成并发度至高水位，吃满全部闲置核心；
     - `25ms ≤ p95 MSPT < 35ms`：平衡分配，优先保障实体追踪与网络压缩；
     - `p95 MSPT ≥ 35ms`：自动向下压低 ChunkGen 与非关键异步任务并发配额，将全部 CPU 带宽与 L3 缓存让渡给活跃游戏区域和 GC！
3. **伪共享防御**：对所有热点每线程/每区域计数器（TPS 统计、任务队列头尾指针、区块持有者状态）应用 `@Contended` 或显式 **128 字节缓存行填充** + `LongAdder`，并用 Linux `perf c2c` 验证零缓存行乒乓。

### 2.2 破解单区域热点：子区域并行可行性矩阵（严守原版语义边界）

当 100+ 玩家挤入同一热点区域（主城/活动/红石基地）时，严禁盲目并发修改方块与红石，而是将单区域 50ms 刻拆分为 **确定性模拟主循环 + 后置只读快照 Fork-Join 并行阶段**：

| 热点区域子系统 | 能否在不破坏原版语义下并行？ | 安全实现方式与预期收益 |
| :--- | :---: | :--- |
| **实体追踪可见性与数据包拼装** | **可以（Tier 1）** | 实体刻结束后基于不可变位置/元数据快照并行计算 $O(P^2)$ 玩家可见性与发包队列（契合 MC 26.4 官方拆分方向），高人数主城立降 **30–50% MSPT**（兼容模式保护 Citizens 类插件）。 |
| **网络序列化、原生压缩加密与广播共享** | **可以（Tier 1）** | 恢复每区域刻 Netty Flush 暂停/恢复合并；对多玩家相同广播包执行**单次序列化+压缩进引用计数 `ByteBuf`** 再无锁扇出，降低 **10–25% 区域 CPU**。 |
| **无状态光照传播** | **可以（Tier 1）** | 沿用 Starlight/ScalableLux 无状态机制，区块生成期全并行，运行期保证下一刻刷怪前可见。 |
| **刷怪上限与候选区块预计算** | **基本可以（Tier 1–2）** | 异步读取快照统计刷怪帽与合法坐标，同步回主区域线程 `addFreshEntity`（极限生电农场可关，因有 1gt 刷怪帽滞后）。 |
| **A* 寻路与目标感知扫描** | **部分可以（Tier 2）** | 基于只读方块快照异步算路径并在下刻交付，村庄交易厅/僵尸围城降 **10–30%**（1gt 反应延迟，需 `CALLER_RUNS` 背压防队满 OOM）。 |
| **核心实体移动/漏斗/红石更新** | **否（同区块内不可）** | 严格顺序状态机；若多区块超大集群持续超载（如 >40 人且 >22 MSPT），可作为非生电 `SURVIVAL_SCALE` 模式的紧急逃生舱启用 **ShreddedPaper 式 3×3 空间锁子分片**。 |

---

## 三、Java 25 LTS 与现代底层技术栈深度压榨

MC 26.2 强制要求 **Java 25**，为 HotcocoServerCore 解锁了旧时代核心无法企及的原生性能红利：

1. **JEP 519 紧凑对象头（`-XX:+UseCompactObjectHeaders`）— 重要辟谣！**
   - 将 HotSpot 对象头从 12–16 字节压缩至 **8 字节**（`BlockPos` 24B→16B 省 33%，`Vec3` 40B→32B 省 20%，`HashMap$Node`/`NBT` 全面省 8B），实测 **堆内存下降 10–23%、CPU 下降最高 8%、GC 次数减少 15%**。
   - **关键核实**：网络上不少二手博客误传其不兼容 ZGC；经 **JEP 450/519 原文与 2026 年 C2ME 实测**确认，**紧凑对象头 100% 兼容分代 ZGC（且 ZGC 是唯一支持 >8 TB 堆仍启用 COH 的回收器）**！
2. **50ms 严格预算下的 Java 25 垃圾回收器选型**：
   - **大中型多线程服（≥12–16 GB RAM，≥8 核）**：首选 **分代 ZGC**（`-XX:+UseZGC -XX:+UseCompactObjectHeaders -XX:+AlwaysPreTouch`，注意 JDK 24 JEP 490 后分代已是唯一 ZGC，**严禁传 `-XX:+ZGenerational`**，也**严禁套用旧 Aikar G1 参数**如 `MaxTenuringThreshold=1`！保留 25–40% 堆余量防 `ZAllocationStall`，STW 停顿 **<0.2–1ms**）。
   - **中大型内存敏感服（8–24 GB RAM）**：可选 **分代 Shenandoah（JEP 521，JDK 25 转正）**（`-XX:+UseShenandoahGC -XX:ShenandoahGCMode=generational`，支持 `CompressedOops` 比 ZGC 省内存，停顿 **1–5ms**，需用 Temurin/Corretto/Zulu 非 Oracle JDK）。
   - **小型服（<10 GB RAM，≤4 核）**：G1GC + COH + `-XX:MaxGCPauseMillis=30`。
3. **虚拟线程（JEP 444 + JEP 491 解除 `synchronized` 钉死）与 `ScopedValue`（JEP 506）**：
   - **该用场景**：Mojang 皮肤/登录认证 HTTPS、异步聊天/Webhook、异步数据库/Redis、**异步玩家存档写盘（根治 `Folia#327` 5.26s 卡顿）**（需配合信号量连接池防压垮 DB）。
   - **绝对禁用场景**：**绝不用于区域刻线程、区块生成或 Netty EventLoop**——会破坏 P 核亲和度、饿死公共 carrier 池、搞乱 `ThreadLocal` 缓冲池并破坏 `TickThread` 断言。
4. **Vector API SIMD（JEP 508）**：借鉴 **VectorX** 实测经验，对 `DensityFunctions`、`SimpleBitStorage`、`PalettedContainer`、`CanyonWorldCarver` 及地图 RGB 调色板启用 AVX2/AVX-512/NEON 向量化——**100% 原版等价且端到端世界生成提速 ~1.33×（内核提速 5–12×）**。
5. **FFM（JEP 454）+ 原生 `libdeflate`/OpenSSL + Netty 4.2 `io_uring`**：
   - 将 PaperMC 2026 年底拆出的 **`PaperMC/crumple`**（`libdeflate` 压缩快 2–5× + OpenSSL AES-NI 硬件加密）推进至零拷贝 **FFM `MemorySegment`**，彻底摆脱 JNI 固定开销与 JEP 472/498 `Unsafe` 告警。
   - 升级 **Netty 4.2.21+**，默认启用 `AdaptiveByteBufAllocator` 降低堆外碎片，Linux 6.6+ 环境提供经安全加固的 **`io_uring` 传输层**（规避 2026 年 12 月旧版 `IoUringBufferRing` CVE，容器受限时无缝回退 `epoll`）。
6. **Project Leyden AOT 缓存（JEP 514/515）**：`-XX:AOTCache=server.aot` 持久化类链接与 JIT 预热配置，消除重启后前 5 分钟的冷启动卡顿（提速 15–51%，必须与 COH 参数匹配录制）。

---

## 四、生态成熟优化总表：严格的 Tier 1 / Tier 2 / Tier 3 原版安全分级

HotcocoServerCore 制定铁律：**绝不为了跑分悄悄开启破坏生电与原版玩法的优化！**

### Tier 1：100% 原版等价（零玩法/红石差异 — 全模式默认开启）
- **修复 Folia 锁与 I/O 阻塞**：`PoiManager` 读写分离/快照消除 31–36% 锁阻塞（`#530`）；`ThreadedRegionizer` 每区域/`ReentrantAreaLock` 锁（`#291`）；`syncAfterConfigurationChange` 超时异步化（`#474`）；按 UUID 串行化的虚拟线程异步玩家存盘（`#327`）；无锁 `ConcurrentHashMap` / 分片 LRU 替换原版 256 项同步 `RegionFileStorage`。
- **调度与硬件**：Canvas 风格 `AFFINITY` 调度器 + 中途任务排空 + P 核绑定 + 水位弹性控制器 + `@Contended`/128B 消除伪共享。
- **JVM 与内存**：JDK 25 JEP 519 紧凑对象头、分代 ZGC/Shenandoah、Leyden AOT、**FerriteCore `FastMap`** 压缩方块状态邻接表与 `BlockStateCache` 去重。
- **区块与光照**：Moonrise/C2ME 风格无中心调度器高并发区块生成（C2ME 在 26.2 上可达 Paper 的 **8.3×** 生成吞吐）+ Starlight/ScalableLux 无状态光照 + VectorX SIMD 地形密度/位存储/地图调色板。
- **网络**：`PaperMC/crumple`（`libdeflate` + OpenSSL AES-NI）+ 恢复每刻 Netty Flush 合并 + 广播包单次序列化共享 `ByteBuf` + Netty 4.2 `AdaptiveByteBufAllocator` / 加固 `io_uring`。
- **引擎算法**：**Lithium `LithiumStackList`** 漏斗库存版本缓存与方块实体休眠（100% 原版替代 Aikar 漏斗补丁）、`ChunkAwareBlockCollisionSweeper`、`VoxelShapeSimpleCube`、快速爆炸/流体 BFS、**VMP 区域索引映射（$O(1)$ 邻近玩家查找）**、**SparklyPaper 活跃集合 `EntityScheduler#executeTick`**（1.5 万实体下 CPU 从 **7.70% 暴降至 0.02%**！）、批索引移除（`MC-117075`）、后置只读快照并行实体追踪。

### Tier 2：近原版 / 存在细微可观测边界（默认关闭于 `VANILLA_TECHNICAL`，按需开启于 `SURVIVAL_SCALE`）
- **红石加速引擎**：`EIGENCRAFT`（快 3–5×）与线程隔离版 `ALTERNATE_CURRENT`（快 2–14×，按区块/区域可切换，但改变红石粉更新顺序）。
- **异步 AI/刷怪预计算**：异步刷怪计数（1gt 刷怪帽滞后）、异步 A* 寻路与目标搜索（1gt 反应延迟，需严格背压）。
- **拥挤区域逃生舱与包过滤**：ShreddedPaper 式 3×3 锁子区域分片（非确定性跨区执行序）、远距粒子与冗余速度包过滤（Canvas）、单实体最大追踪人数上限（主城破 $O(P^2)$ 悬崖）、满箱漏斗轮询节流、实体碰撞上限（`max-entity-collisions`）。
- **替代区块存储**：BufferedLinear (`.b_linear`) 或带 Hamming ECC + 256B CoW 块的故障隔离格式（如 LeafAnvil 思路）——**严禁使用原始 `.linear` v1/v2（单字节损坏即毁整整 1,024 个区块）**。

### Tier 3：破坏原版机制（**永久默认关闭**，仅放于显式 `non-vanilla` 命名空间）
- **DAB（Dynamic Activation of Brain）**与 **Spigot EAR 实体激活范围**（导致远处村民溺水、铁机/刷怪塔/掉落物水道停摆）。
- **村民去智化（Villager Lobotomize）**、跳阶段催熟农作物、全局替换原版 `RandomSource` 为 `Xoroshiro128PlusPlus`（破坏史莱姆区块与种子 RNG 一致性）。
- 缩减 `simulation-distance` / 刷怪频率/刷怪上限、投射物超时强制清除 / `max-loads-per-projectile`（摧毁末影珍珠炮与远程轨道炮）、禁盔甲架刻与猫坐箱子检测。
