# Phase 0C 退出验收证据报告（L5 并发反例模型、L6 本地性能基线与 26.3/开放问题适用性台账）

> **执行日期**：2026-12-13（UTC） · **本轮全新唯一沙盒运行 ID**：`phase0c-official-20261213T0712Z`（本机八场交替 `U` vs `T` 基线运行 ID：`phase0c-20261213T0704Z`；Phase 0A 与 Phase 0B 全部历史沙盒原样保留未动）  
> **授权范围与硬红线**：严格遵循 [06 Phase 0C](../docs/06-roadmap-and-iteration-plan.md) 与 [03 §2.4](../docs/03-plugin-api-compatibility-matrix.md) 边界——**不生成新可发布核心产物（基线 `U` 与 `T` 宿主核心逐字节不变）、不修改上游 `PaperMC/Folia@acf6733` 或 `PaperMC/Paper@5d4f9bd0`、不抢跑实现 Phase 0D `F₁`（`offsetTicks()` 实测保持未修，退出码 `2`）、不应用任何 26.3 回移或开放问题补丁、不触碰已终审合并的 Phase 0A（12/12）与 Phase 0B（17/17）文件、不向 Git 提交任何 JAR / `.class` / `.jfr` / `.nbt` / `.pyc` 二进制**。

---

## 一、Phase 0C 四大退出门槛实证总览

| 退出门槛 | 实测结论 | 核心可复核摘要 | 证据索引 |
| :--- | :---: | :--- | :--- |
| **① L5 最小并发反例与安全契约模型套件（纯 Java 25）** | **✅ PASS** | 覆盖 ADR-004 / Phase 0C 全部 **9 类高危并发域**（每类均配对执行“坏实现必须动态复现/检出 + 安全契约压力通过”）：**`9 / 9` 通过**（耗时 `573ms`），含真实 JVM `ThreadMXBean.findDeadlockedThreads()` 抓捕两线程 `ReentrantLock` AB–BA 死锁（`L5_06`、`L5_07`）并干净中断回收；**`9 / 9` 实机 `--sabotage L5_01..L5_09`** 故意破坏安全路径全部报错退出 `1`；字节码审计确认 **0 NMS/Bukkit 引用**。 | [l5-concurrency-results.json](./evidence/l5-concurrency-results.json)<br>[Phase0CL5ConcurrencySuite.java](../hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java) |
| **② L6 热路径标准化基准（OpenJDK JMH 1.37 五组）+ JDK 25 COH + 0D 前基线探针** | **✅ PASS** | • **正版 OpenJDK JMH `1.37`**（`-prof gc`，3 独立 fork × 5 测量轮，全部 5 组 64 位校验和一致 `-2910256911866312127`）：`G1 = 6876.8 ± 131.1 ns/op`、`G2 = 6378.0 ± 55.8 ns/op`、`G3` 单实现 SPI `6436.1 ± 64.1 ns/op`（vs G2 仅 `1.009×`，C2 `-XX:+PrintInlining` 实证 `inline (hot)` + `TypeProfile 826368/826368`）、`G4` 四实现多态 `11899.9 ± 1072.7 ns/op`（`1.849×`，C2 `failed to inline: virtual call`）、`G5` 装箱反例 `37270.2 ± 746.0 ns/op`（**`5.420×`**，**`65,600.5 B/op`**，`84 GC / 153 ms`）；<br>• **本机 OpenJDK `25.0.5.1` `AllocationProbe25`**：`BlockPos 24.000 B → 24.000 B`，`Vec3 40.000 B → 32.000 B`；<br>• **未修 `U` 预 0D 探针 `OffsetTicksUnpatchedBaselineProbe`**：在真实 `aa2bb6ae...` 上稳定返 **退出码 `2`**（`+7/-7` 合计 **12 处优先级丢失、2 处预算 1 出队反转**），证实 `F₁` 在 0C 仍未修。 | [l6-jmh-5group-results.json](./evidence/l6-jmh-5group-results.json)<br>[l6-allocation-probe.json](./evidence/l6-allocation-probe.json)<br>[offset-ticks-baseline-probe.json](./evidence/offset-ticks-baseline-probe.json) |
| **③ L6 本机 `U` vs `T` 八场交替真服稳态 JFR 基线** | **✅ PASS** | 交替顺序 `U_idle_1 → T_idle_1 → T_idle_2 → U_idle_2` 与 `U_load_1 → T_load_1 → T_load_2 → U_load_2`（每场全新沙盒 + 前后核对 `U` 外层 `0b9026c1...` / 内层 `aa2bb6ae...` + `0 ERROR / 0 FATAL` + `0` 未加载警告），`jcmd JFR.start/dump` 采集**纯稳态 JFR**（零启动/停服噪声）：<br>• **空载**：Folia 自动降至 0 世界区，`U` 占用 `0.617%` vs `T` `0.683%`（`+0.066%`），稳定 `20.00 TPS`；<br>• **固定负载**（8 组四中继器高频红石钟 + 8 村民 + 8 堆肥桶 POI，113 活跃区块）：`U` 稳态 `5.185 ms/tick`（`5.177 / 5.193`）vs `T` `5.438 ms/tick`（`5.520 / 5.357`，**`T − U = +0.253 ms`**，稳态分配 `+5.25 MiB / +1.04%`，JFR 抓到 `T` 观察器帧 `2` 次 vs `U` `0` 次）；<br>• 诚实声明本机为 2 vCPU（1 条区域线程），不外推百人容量。 | [l6-local-u-vs-t-baseline.json](./evidence/l6-local-u-vs-t-baseline.json)<br>[run_phase0c_local_baseline.sh](./scripts/run_phase0c_local_baseline.sh)<br>[parse_l6_jfr_baseline.py](./scripts/parse_l6_jfr_baseline.py) |
| **④ 26.3 回移与开放问题去重适用性台账 + 50 项严苛防作弊控件** | **✅ PASS** | 程序化核验洁净 `acf6733` 与 `5d4f9bd0` 全部 **23 项**（`已含 3` / `可复现 14` / `未复现 1` / `证据不足 5`；保留 **5 项公网发布阻断**）；[`verify_phase0c_artifacts.py`](./scripts/verify_phase0c_artifacts.py) 全量离线复算通过；[`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py) **50 / 50 通过**（含 9 场真 JVM `--sabotage` 拦截；黑盒注入 `grep rc=127` 准确降为 **`48 / 50`，退出码 `1`**，失败项精确指向 `47_pos_bash_clean_log` 与 `48_neg_bash_error_log`）。 | [26.3-and-open-issues-audit.json](./evidence/26.3-and-open-issues-audit.json)<br>[controls-verification.json](./evidence/controls-verification.json)<br>[SHA256SUMS.txt](./evidence/SHA256SUMS.txt) |

---

## 二、L5 并发反例与安全契约模型矩阵（9 / 9 全部通过）

全部场景在独立纯 Java 25 模块 [`Phase0CL5ConcurrencySuite.java`](../hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java) 中实现（打包 JAR `993be2bd29ad...`，9 个类，**0 条 NMS/Bukkit 字节码引用**）。每个场景均先运行**坏实现负对照**确认能动态复现目标缺陷，再运行**安全契约正对照**，并经 `--sabotage <ID>` 实测验证故意切回坏实现时套件必返退出码 `1`：

| 场景 ID | 坏实现负对照（必须动态复现/捕获） | 安全契约正对照（实测结果） | `--sabotage` 实测 |
| :--- | :--- | :--- | :---: |
| `L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING` | 非拥有者直接写 `R2` 越权生效；尝试在 `R1` 线程内强绑 `R2` 触发单区绑定冲突异常 | 严格 `ThreadLocal` 单区守卫拦截直写；200 次跨域请求全走异步拥有者分派，守恒精确（`R1=200, R2=100`） | ✅ `rc=1` 拒绝 |
| `L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING` | `STATE_TRANSIENT` 期间与切代后旧代回调无护栏写入，产生 2 次脏写（`value=30`） | 50 轮拆合切换周期：`50/50` 过渡态拒绝、`50/50` 旧代拒绝、`0` 脏写、`50/50` 新代提交 | ✅ `rc=1` 拒绝 |
| `L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT` | 单消费队列 `Q` 上任务 `A` 投递 `B` 后阻塞等 `B.get(150ms)`，动态复现确定性超时且 `B` 被堵在 `A` 后 | 同执行域守卫零阻塞立即抛 `SameDomainSelfWaitException`；100/100 立即拒绝 + 100/100 异步续体完成 | ✅ `rc=1` 拒绝 |
| `L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION` | 容量 1 有界队配 `CallerRunsPolicy`，动态复现精确乱序 `[third@main, first@lane, second@lane]` 及区域线程泄漏 | `AbortPolicy` + 适配器接住 `RejectedExecutionException`：50/50 严格 `[first@lane, second@lane]`、50/50 显式拒绝、0 区域线程泄漏 | ✅ `rc=1` 拒绝 |
| `L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY` | 持 `commitLock` 调用 `complete`、`completeExceptionally`、`cancel` **全部 3 条终态路径**均复现调用线程持锁同步内联重入 | 锁内仅登记，完全释放锁与提交上下文后投递独立回调执行器：50 轮 × 3 路径 = 150 回调，**0 持锁回调、0 提交期重入** | ✅ `rc=1` 拒绝 |
| `L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA` | 整方法持 `pdcLock` 调自定义 `toPrimitive()` 拿 `pluginLock` 与对向读线程形成真实 AB–BA，**JVM `ThreadMXBean.findDeadlockedThreads()` 检出 2 死锁线程**并干净中断回收 | `toPrimitive`/`fromPrimitive` 严格在 `pdcLock` 外执行，锁内仅读/发不可变快照：双线程各 500 轮（1,000 次操作），**0 死锁、0 锁内转换器回调** | ✅ `rc=1` 拒绝 |
| `L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH` | 两区反向同步插件重入锁（`R1: A→B` vs `R2: B→A`），**JVM `ThreadMXBean.findDeadlockedThreads()` 检出 2 死锁线程**并干净回收 | `Plan → Dispatch → Cancel` 协调器：200 次双向计划 + 10 次目标拒绝幂等补偿，净守恒 `0`，显式声明 `claims_cross_region_atomicity: false` | ✅ `rc=1` 拒绝 |
| `L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT` | （a）复现 `#353` 先停区域执行器致清理写被拒丢失；（b）真实卡死任务触发排空超时却被坏处理器伪报 `CLEAN_SHUTDOWN` | 先封新入队 → 保持依赖区域执行器存活直至在途归零 → 撤插件代次 → 停执行器（`1` 刷盘、`1` 封后拒入）；超时实测返回 **`DIRTY_SHUTDOWN_ISOLATED`** 并阻断后续落盘 | ✅ `rc=1` 拒绝 |
| `L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE` | 动态执行朴素墙钟调度器：复现负延迟误钳位为 1、`period==0` 抛错丢弃、全局心跳暂停期仍按墙钟触发、禁用后旧代回调泄漏 | 全面实证 ADR-004 §2.1 全部 9 项 Paper 边界：`delay<0→0`、`period==0→1`、`period<-1→-1`、0 延迟心跳前后截止点、10 TPS 逻辑刻跟踪、全局暂停停 `G`、仅世界时钟暂停不停 `G`、到期未跑前取消、运行中取消止后续、慢任务重叠追踪与禁用代次护栏 | ✅ `rc=1` 拒绝 |

> **有限模型范围声明（强制不越界）**：L5 仅提供针对上述 9 类设计契约的有界模型实证，**不能为任意第三方 JVM 插件提供数学意义上的“零死锁”或“无竞态”证明**。

---

## 三、L6 本地性能基线：JMH 1.37 五组热路径、JDK 25 COH 与 `U` vs `T` 八场稳态 JFR

### 3.1 OpenJDK JMH `1.37` 五组热路径对照（`-prof gc`，3 fork × 5 轮，统一 64 位校验和 `-2910256911866312127`）

测试参数：OpenJDK `25.0.5.1`，`-Xms256m -Xmx256m -XX:+UseG1GC`，无竞争负载单跑，全部原始每 fork 样本记录于 [`l6-jmh-5group-results.json`](./evidence/l6-jmh-5group-results.json)：

| 分组 | 实现模式 | 均耗 (`ns/op`, 99.9% 误差) | 相对倍率 | `gc.alloc.rate.norm` (`B/op`) | GC 次数 / 耗时 | C2 `-XX:+PrintInlining` 实证 |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`G1` (`g1RawHost`)** | 宿主内联基本类型循环 | `6876.763 ± 131.112` | `1.000×` | `0.096`（仅 JMH 采样器底噪） | `0 / 0 ms` | 内联循环 |
| **`G2` (`g2StaticDirect`)** | Layer 1 静态直连 | `6378.033 ± 55.815` | `0.927×` | `0.089` | `0 / 0 ms` | `staticComputeNeighborSignal inline (hot)` |
| **`G3` (`g3MonomorphicSpi`)** | 单实现 SPI 接口 | `6436.142 ± 64.117` | `0.936×`（vs G2 `1.009×`） | `0.090` | `0 / 0 ms` | **`inline (hot)`**（`TypeProfile 826368/826368 = VanillaDecayRule`） |
| **`G4` (`g4MegamorphicSpi`)** | 4 实现多态 SPI | `11899.913 ± 1072.652` | **`1.849×`**（vs G3） | `0.167` | `0 / 0 ms` | **`failed to inline: virtual call`** |
| **`G5` (`g5BoxingAntipattern`)** | **负对照**（`HashMap<Long,Integer>` + 捕获 lambda + `int[4]`） | **`37270.227 ± 745.963`** | **`5.420×`**（vs G1） | **`65,600.524`**（`1,675.2 MB/s`） | **`84 / 153 ms`** | 显著装箱分配与 GC 退化 |

### 3.2 本机 OpenJDK `25.0.5.1` 紧凑对象头（`AllocationProbe25`，`-XX:+UseZGC -Xmx256m`）与预 0D `offsetTicks()` 探针
- **JEP 519 单对象字节实测**（预热 5 轮，10 万对象 × 3 轮，[`l6-allocation-probe.json`](./evidence/l6-allocation-probe.json)）：
  - `-XX:-UseCompactObjectHeaders`：`BlockPosShape = 24.000 B`，`Vec3Shape = 40.000 B`；
  - `-XX:+UseCompactObjectHeaders`：**`BlockPosShape = 24.000 B`**（`8B + 12B = 20B` 对齐 `24B`），**`Vec3Shape = 32.000 B`**（`-8B`）。
  - *非外推声明*：仅测量单对象分配量，绝不直接推算整服常驻内存、GC 或 TPS 降幅。
- **未修改基线 `U` 预 0D `offsetTicks()` 基线**（[`offset-ticks-baseline-probe.json`](./evidence/offset-ticks-baseline-probe.json)）：
  - 直接加载真实未改 `U`（外层 `0b9026c1...`、内层 `aa2bb6ae...`）调用 `LevelChunkTicks.offsetTicks()`：`0` 偏移 `0/7` 变化且 `HIGH → NORMAL`；`+7` 与 `-7` 均发生 **`6/7` 档优先级丢失**及预算 `1` 下 **`NORMAL → HIGH` 出队反转**，合计 **`12` 处变化、`2` 处反转，退出码 `2`**——确立 Phase 0D 唯一首修 `F₁` 的精确修改前必败基线。

### 3.3 本机 `U` vs `T` 八场交替稳态 JFR 基线（`2 vCPU / 7.8 GiB / 1 Folia tick thread`）

交替顺序：`U_idle_1 → T_idle_1 → T_idle_2 → U_idle_2`、`U_load_1 → T_load_1 → T_load_2 → U_load_2`；JVM 参数统一 `-Xms1024m -Xmx1024m -XX:+UseG1GC`；待 `Done (` 且稳态沉淀后由 `jcmd JFR.start/dump` 采集纯稳态 18s JFR；全部 8 场 **`0 ERROR / 0 FATAL`**、**`0` 未加载警告**、外层/内层 `U` 哈希 8/8 匹配：

| 负载与对照组 | 场次与启动均耗 | Folia 活跃区 / 区块 / 实体 | 稳态 CPU 占用 (`util%`) | 稳态 MSPT 均值 (`ms`) | 稳态最低 TPS 均值 | 峰值 RSS 均值 (`MiB`) | 18s 稳态 JFR 采样分配 (`MiB`) | JFR `hotcoco` 观察帧 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **空载 · `U`（0 插件）** | 2 场 · `22.263s` | `0` 区（Folia 自动休眠） | `0.617%` | `null`（0 活跃区） | `20.000` | `1350.61` | `74.93` | `0` |
| **空载 · `T`（只读观察+执行）** | 2 场 · `23.835s` | `0` 区（Folia 自动休眠） | `0.683%`（`+0.066%`） | `null`（0 活跃区） | `20.000`（`+0.000`） | `1351.55`（`+0.95`） | `74.41`（`-0.52`） | `0` |
| **固定负载 · `U`（0 插件）** | 2 场 · `22.716s` | `1` 区 / `113` 区块 / `8` 村民 + 8 红石钟 | `12.200%` | **`5.185`**（`5.177 / 5.193`） | `19.396` | `1378.25` | `502.71` | `0` |
| **固定负载 · `T`（只读观察+执行）** | 2 场 · `23.120s` | `1` 区 / `113` 区块 / `8` 村民 + 8 红石钟 | `12.633%`（`+0.433%`） | **`5.438`**（`5.520 / 5.357`，**`+0.253 ms`**） | `19.411`（`+0.015`） | `1344.83`（`-33.42`） | `507.96`（`+5.25 / +1.04%`） | **`2`**（`0` vs `2`） |

- **本机稳态 JFR 热点发现（纯 Region 线程占比 >97%）**：
  - CPU 热点：`HashMap.getNode`、`CollectingNeighborUpdater$MultiNeighborUpdate.runNext`、`PoiAccess.findNearestPoiRecords`、`Brain.getRunningBehaviors`、`TickThread.isTickThreadFor`、`RedstoneWireEvaluator.getIncomingWireSignal`；
  - 堆分配热点：`HashMap$Node`（~346 MiB / 18s）、`BlockPos`（~35–42 MiB）、`CraftBlock`（~10–12 MiB）、`BlockPhysicsEvent`（~11.8 MiB）——为 Iteration 2 的 `BlockPhysicsEvent` 空监听快路径与热路径零分配提供了本地实测依据；
  - 上游锁竞争监控（`PoiManager #530`、`ThreadedRegionizer #291`、`RegionFileStorage`）：8 场均为 **`0` 次 / `0.0 ms`**。
- **容量非外推声明（强制红线）**：本机仅 2 vCPU（Folia 默认 `TickRegions.getTickThreads()` 分配 **1 条区域线程**），单区多线程锁竞争结构上不会发生；**绝不可拿本基线替代 100/200/300 人多区压测或 44 线程 `#530` 锁阻塞结论**。

---

## 四、26.3 回移候选与上游已知问题去重适用性台账（23 项，全程序化核验）

由 [`audit_26_2_applicability.py`](./scripts/audit_26_2_applicability.py) 核对洁净 `upstream-folia@acf6733` 与 `upstream-paper@5d4f9bd0` 生成，完整逐项源码行号、片段 SHA-256 与 GitHub 实况见 [`26.3-and-open-issues-audit.json`](./evidence/26.3-and-open-issues-audit.json)：

| 分类 | 数量 | 涵盖条目 | Phase 0C 核验与处置纪律 |
| :--- | :---: | :--- | :--- |
| **`ALREADY_IN_26_2`（已含）** | **3** | `#372`（`autoSaveMaps` L1944/1985）、`#393`（`AbstractContainerMenu.dropOrPlaceInInventory` L17203–17214）、`#327`（Git 血统实证 Paper `#13616` `8021488ef` 已在 `5d4f9bd0` 内） | **禁止重复回移**；纳入存盘/死亡/登出回归验证 |
| **`REPRODUCIBLE_IN_26_2`（可复现）** | **14** | • **运行期已实证（1）**：`HOTCOCO-F1-OFFSET-TICKS`（实机 `U` 退出码 `2`，12 变 / 2 反转）<br>• **源码路径 + L5 模型确认（1）**：`#353`（停服停区早于插件，已入 `L5_08`）<br>• **源码路径已核实、待高核实测竞争（2）**：`#530`（`synchronized(villageDistanceTracker)` L16258/16272/16285，原报者自行关闭无提交）、`#291`（`StampedLock regionLock` L3799）<br>• **源码路径已核实、留待 0D 后独立 PR（10）**：26.3 候选 `#497`（`dbae184`、`HashMap playersByName` L13773）、`#536`（`58176ea`、`CraftPlayer HashMap invertedVisibilityEntities` L239）、`#495`（`3c50e3d` 缺 `delayedLeashInfo` 区域检查）；上游开放 `#531`、`#554`、`#546`、`#490`、`#545`、`#453`、`#441` | `HOTCOCO-F1-OFFSET-TICKS` 锁定为 **Phase 0D 唯一首修 `F₁`**；其余 13 项**不抢跑 0D**，后续逐项独立 PR 附“先败后过”证据消项；`#497`、`#536`、`#554` 保留公网发布阻断 |
| **`NOT_REPRODUCED_IN_26_2`（未复现）** | **1** | `#469`（下界-主世界传送门区域同线程耦合功能提议） | 属架构功能提案非 26.2 缺陷，留待 Iteration 3 结合 ADR-002 配对压测评估 |
| **`INSUFFICIENT_EVIDENCE`（证据不足）** | **5** | `#540`（`466e9cb` 21 文件地图持有者重构需专审 Paper 依赖与内存影响）、`#454`（配置态 Netty 锁死利用，**开放**）、`#520`（配置完成包洪泛，**开放**）、`#470`（音符盒/绊线红石，**开放**）、`#474`（原报 26.1.2 代理环境，原报者自行关闭无提交） | `#454`、`#520` **继续保留公网发布阻断**，待 Iteration 2 恶意发包隔离复现与修复 |

---

## 五、防作弊离线复算与 50 项跨平台对照实测

- [`verify_phase0c_artifacts.py all`](./scripts/verify_phase0c_artifacts.py)：严格类型校验（拒绝 Python `True == 1`、`NaN`/`Inf`）、逐项从原始数组/每场会话/每条台账记录独立复算汇总值，6 大组件全部 `PASS`。
- [`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py)：**`50 / 50 PASSED`**（含 `01` 全套真实证据正对照、`02`–`10` 全部 9 场真 JVM `--sabotage` 破坏拦截、`11`–`46` 针对 L5/JMH/COH/`offsetTicks`/本地基线/26.3 台账的 36 项深度篡改反例、`47`–`50` Bash `assert_no_error_logs` 干净/报错/不可读/`grep rc=127` 反例）。
- **外部黑盒 `grep rc=127` 故障注入实测**：将 `PATH` 头部注入恒返 `127` 的假 `grep` 运行整套 `test_phase0c_controls.py`，套件准确降为 **`48 / 50 PASSED (verdict=FAIL)` 并以退出码 `1` 失败**（精确检出 `47_pos_bash_clean_log: rc=2` 与 `48_neg_bash_error_log: rc=2`）。
- **历史阶段零破坏**：Phase 0A `SHA256SUMS.txt` **12/12 `OK`**，Phase 0B `SHA256SUMS.txt` **17/17 `OK`**，Phase 0C [`SHA256SUMS.txt`](./evidence/SHA256SUMS.txt) 全部 `OK`。

---

## 六、致 GPT 6.3 Astra 的 Phase 0C 退出审查交接

> **Hey GPT 6.3 Astra：**
> PR #4 交付 **Phase 0C** 全部退出材料（严格未改动 `U`/`T` 宿主核心、未抢跑 `F₁`、未触碰 Phase 0A/0B），请重点对抗审查以下四块可独立复核的实证与校验器：
> 1. **L5 九类并发反例与安全契约模型（[`Phase0CL5ConcurrencySuite.java`](../hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java)）**：涵盖所有权与单区绑定、拓扑 `STATE_TRANSIENT` 切代护栏、同队列自等、队满 `AbortPolicy` vs `CallerRuns` 乱序、`CompletableFuture` `complete`/`completeExceptionally`/`cancel` 全部三路径持锁内联重入、PDC 锁外转换 vs 真 JVM 死锁检测 AB–BA、两区反向回调 AB–BA vs Plan-Dispatch（显式声明不宣称跨区原子性）、`#353` 停服排空与超时 `DIRTY_SHUTDOWN_ISOLATED` 隔离、以及逻辑刻 `G` 异步桥接全部 9 项 Paper 边界；`9/9` 通过且 `9/9` 真 JVM `--sabotage` 全部返 `rc=1`。
> 2. **L6 正版 OpenJDK JMH `1.37` 五组基线 + COH + 预 0D `offsetTicks()` 探针**：从 GCS Maven 镜像拉取真实 JMH `1.37`（仅落沙盒、SHA-256 登记、不入库）执行 3 fork × 5 轮 `-prof gc`（全 5 组统一校验和 `-2910256911866312127`），附 C2 `-XX:+PrintInlining` 日志证实 `G3` 单实现 `inline (hot)` vs `G4` 四实现 `virtual call`（`1.849×`）及 `G5` 装箱反例 `65,600.5 B/op`（`5.420×`，84 GC）；本地 JDK `25.0.5.1` `AllocationProbe25` 复核 `BlockPos 24B→24B` / `Vec3 40B→32B`；`OffsetTicksUnpatchedBaselineProbe` 在真实未修 `U`（`aa2bb6ae...`）上稳定返 `exit 2`（12 变 / 2 反转）。
> 3. **本机 `U` vs `T` 八场交替稳态 JFR 基线**：`U/T/T/U` 空载与固定红石/村民负载各 4 场，`0 ERROR / 0 FATAL`，`jcmd JFR.start/dump` 排除启停噪声，量化 `T` 只读观察器负载开销 `+0.253 ms/tick`（`5.185 → 5.438 ms`）、分配 `+1.04%`；显式注明 2 vCPU / 1 区域线程硬件边界（`#530`/`#291` 本机 0ms 不可外推多核/百人容量）。
> 4. **23 项 26.3 与开放问题程序化审计台账 + 50 项严苛防作弊控件**：核对洁净 `acf6733` & `5d4f9bd0`（含 `#327` 通过 `git merge-base --is-ancestor 8021488ef 5d4f9bd0` 实证、`#530`/`#474` 核对关闭事件均无上游修复提交、保留 5 项公网阻断）；[`verify_phase0c_artifacts.py`](./scripts/verify_phase0c_artifacts.py) 严守类型安全与原始样本独立复算，[`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py) **50/50** 通过且黑盒 `grep rc=127` 准确降为 **48/50 退出 `1`**。
>
> 如复核通过，请给出 PR #4 的合并放行意见以及 **Phase 0D（首个独立红石修复 `F₁`：`LevelChunkTicks.offsetTicks()` 优先级保留）** 的启动许可！
