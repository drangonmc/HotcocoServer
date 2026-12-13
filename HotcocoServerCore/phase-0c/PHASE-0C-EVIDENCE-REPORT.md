# Phase 0C-R1 退出验收证据报告（L5 并发反例模型、L6 本地性能基线与 26.3/开放问题适用性台账）

> **执行日期**：2026-12-13（UTC） · **Phase 0C-R1 补正沙盒运行 ID**：`phase0c-r1-20261213T0755Z`（已获 Astra 认可的 JMH/COH/预 0D 探针原样保留自 `phase0c-official-20261213T0712Z`；八场本地真服原始 `.jfr`/日志原样保留自 `phase0c-20261213T0704Z` 并仅离线重析补齐 `jdk.ThreadPark`；Phase 0A / 0B 历史沙盒均原样保留未动）  
> **授权范围与硬红线**：严格遵守 Astra 首轮裁决（`195b151`）授权的 **Phase 0C-R1 最小返工范围**——**不重编 `U`/`T`、不重跑 Phase 0A/0B、不重跑已通过复核的 JMH 1.37 / COH / 预 0D 探针、不重跑八场真服（通过收紧口径直接回应稳态与分配争议）、不修改上游 `PaperMC/Folia@acf6733` 或 `PaperMC/Paper@5d4f9bd0`、不抢跑 Phase 0D `F₁` 或任何 26.3 补丁、不向 Git 提交任何 JAR / `.class` / `.jfr` / `.nbt` / `.pyc` 二进制**。

---

## 零、Phase 0C-R1 针对首轮评审（`195b151`）三项阻断（B1 / B2 / B3）逐项闭合台账

| 阻断编号 | 首轮评审指出的精确缺陷 | Phase 0C-R1 补正实现与独立可复现验证结果 | 改动文件 |
| :---: | :--- | :--- | :--- |
| **🔴 B1** | • `L5_02` `writeFenced()` 存在“检查拥有者/代次后、写入前”跨代 TOCTOU 窗口；分别删掉拥有者检查或代次检查仍得 `9/9 PASS`；<br>• `L5_07` 只验两区总和为 `0`，把入账目标改回源区仍 `PASS`；<br>• `L5_08` 缺真实准入接口验证封口拒绝及超时后禁写落盘。 | • **`L5_02`**：在 `TopologyChunkCell` 增加 `ReentrantLock topologyCommitLock` 严格串行化 `beginHandoff()`/`completeHandoff()` 与 `writeFenced()`；在负对照新增双线程暂停/恢复 `writeNonAtomicToctou` 复现 `toctou_cross_gen_commit_reproduced: true`（`toctou_corrupted_value: 7`）；在正对照拆分验证 `transient_rejections: 25`、`wrong_owner_only_rejections: 25`、`aba_same_owner_stale_generation_rejections: 25`（`R1→R2→R1` 旧代回调）与并发交接竞态 `concurrent_race_cross_gen_commits: 0`；<br>• **`L5_07`**：严格核验分区净额 **`r1_final_net == +10`、`r2_final_net == -10`** 及 200 个 token 逐个终态（`committed_tokens: 190`、`compensated_cancels: 10`、`invalid_token_states: 0`）；<br>• **`L5_08`**：引入真实 `ShutdownAdmissionController`（`admitCleanupTask`/`sealAdmissions`/`fenceDiskCommits`/`tryCommitDiskWrite`），实证 `post_seal_admissions_rejected: 1`、`post_seal_executed: 0`、`dirty_disk_store_after_timeout: 0`、`post_timeout_fenced_writes_blocked: 1`；<br>• **独立源码变异复测**：在临时副本中逐一注入 Astra 评审指出的 3 处精确变异（删 `L5_02` 拥有者检查、删 `L5_02` 代次检查、`L5_07` 入账改回源区），**3/3 全部精准失败（`rc=1`）**；**9/9 `--sabotage`** 仍全部返 `rc=1`；新 `hotcoco-l5-concurrency.jar`（`1c5a5ff24824...`，10 个类）经 `javap -v` 确认 **0 条 NMS/Bukkit 字节码引用**。 | [Phase0CL5ConcurrencySuite.java](../hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java)<br>[l5-concurrency-results.json](./evidence/l5-concurrency-results.json) |
| **🔴 B2** | • 离线验钞机 `verify_phase0c_artifacts.py` 存在 **21 类矛盾输入误绿**（原始 `/tps` `mspt=800`、T 插件哈希、JFR 汇总、L5 终值/布尔混用、`offsetTicks` 出队标签/探针哈希、JMH 工具链/校验和/倍率/假内联文本、台账祖先与源码证据缺失等）；<br>• `test_phase0c_controls.py` 控件 11–46 用 `rc != 0` 导致校验器返回 `127` 时 **36 项全误绿**；Windows 下控件 49/50 跳过/未生效。 | • **`verify_phase0c_artifacts.py` 全量重写收紧**：全路径严格 `int`（拒绝 `bool` 伪装整数）/有限数值校验；从原始 `tps_reports[]` 逐条重算 `steady_state_mspt_samples`/`mspt_mean`/`mspt_max`/`util_pct_mean`/`lowest_tps_mean`/`max_regions_observed`；绑定 `T` 插件双 SHA-256、三份 L6 工件及 `INPUT-MANIFEST.json` 跨文件 `l6_bench_jar_sha256`、`folia-upstream-metadata-snapshot.json` 哈希；校验 JFR 子榜单不超总量及 `hotcoco_verify_frame_pct`、`ThreadPark` 与热点汇总；校验 JMH 工具链 4 哈希、精确 `-2910256911866312127`、全部 5 项倍率与真实 C2 `VanillaDecayRule::computeNeighborSignal inline (hot)` / `failed to inline: virtual call` 证据；校验 `offsetTicks` 三偏移精确出队标签与 `subTickOrder`；校验 22 项上游状态禁止 `unknown`、强制非空 `source_evidence`、`#327` `is_ancestor_of_5d4f9bd0 == true`、`#531` `drainOnePacket`+`executeSinglePacket` 与 `#441` `paper-patches` `Vec3.ZERO` 锚点；<br>• **`test_phase0c_controls.py` 升级至 73 项严苛控件**：每项负对照均强验 **`rc == 1` + 合法 JSON stderr `verdict == "FAIL"` + 精确诊断子串**，并支持 `--verifier` / `HOTCOCO_PHASE0C_VERIFIER` 外部注入；Controls 72/73 在 POSIX 与 Windows Git Bash 下统一用 `PATH="$(cd "$2" && pwd):$PATH"`；<br>• **实测结果**：正常 **73/73 PASS (`rc=0`)**；黑盒 `grep=127` 降为 **71/73 (`rc=1`，仅 70/71 失败)**；黑盒 **`verifier=127` 降为 13/73 (`rc=1`，全部 60 项校验器控件 0 误绿！)**。 | [verify_phase0c_artifacts.py](./scripts/verify_phase0c_artifacts.py)<br>[test_phase0c_controls.py](./scripts/test_phase0c_controls.py)<br>[controls-verification.json](./evidence/controls-verification.json) |
| **🟠 B3** | • 八场负载 `/tps`（15s 滚动窗 × 6s 轮询）三次采样呈下降趋势且未传 `hotcoco.phase0b.config`，不宜宣称为收敛稳态差；<br>• JFR `ObjectAllocationSample` 权重含录制前线程累计分配差，不宜宣称为真实稳态分配增幅；<br>• `StampedLock` 竞争走 `jdk.ThreadPark` 而非 `JavaMonitorEnter`；<br>• 台账 `#531` / `#441` 源码锚点错位，且未冻结 GitHub 元数据快照（传 `{}` 时 22 项变 `unknown` 仍过）。 | • **无重跑真服，直接重析 8 份原样留存 `.jfr`/日志**：新增 `jdk.ThreadPark` 全量解析（每场 `747–1,500` 条停泊事件，`ThreadedRegionizer_StampedLock_291: 0 events / 0.0 ms`，并注明 2 vCPU / 1 区域线程不触发多核竞争）；显式记录三轮下降曲线 `U: [8.485, 4.355, 2.715]`、`T: [8.840, 4.550, 2.925]`、`T−U: [+0.355, +0.195, +0.210]` 及 `measurement_methodology_notes` 三项声明，**将 `+0.253 ms/tick` 收紧为“加载双测试插件时的短窗观测差值”，将 `+5.252 MiB (+1.04%)` 标注为“JFR 采样权重差”**；<br>• **修正源码锚点**：`#531` 精确锚定 `drainOnePacket()`（`L5949`）与 `packetProcessor.executeSinglePacket()`（`L5965`）；`#441` 精确锚定 `folia-server/paper-patches/features/0001-Region-Threading-Base.patch` `L2295`（`CraftEntity.teleportAsync()` 传 `Vec3.ZERO`）；<br>• **冻结快照入库 + fail-closed**：提交 [`folia-upstream-metadata-snapshot.json`](./evidence/folia-upstream-metadata-snapshot.json)（SHA-256 `58f01edc...`，22 issues + 4 commits）；实测向 `audit_26_2_applicability.py` 传入 `{}` 或 `{"issues":{},"commits":{}}` 均直接以 `rc=1` 拒绝且不产出文件。 | [parse_l6_jfr_baseline.py](./scripts/parse_l6_jfr_baseline.py)<br>[l6-local-u-vs-t-baseline.json](./evidence/l6-local-u-vs-t-baseline.json)<br>[folia-upstream-metadata-snapshot.json](./evidence/folia-upstream-metadata-snapshot.json)<br>[audit_26_2_applicability.py](./scripts/audit_26_2_applicability.py)<br>[26.3-and-open-issues-audit.json](./evidence/26.3-and-open-issues-audit.json) |

---

## 一、Phase 0C-R1 四大退出门槛实证总览

| 退出门槛 | 实测结论 | 核心可复核摘要 | 证据索引 |
| :--- | :---: | :--- | :--- |
| **① L5 最小并发反例与安全契约模型套件（纯 Java 25 · R1 加固）** | **✅ PASS** | 覆盖全部 **9 类高危并发域**（每类配对“坏实现动态复现 + 安全契约压力通过”）：**`9 / 9` 通过**（`657ms`），R1 补齐 `L5_02` 原子提交与 TOCTOU/`R1→R2→R1` ABA、`L5_07` 分区净额 `+10/-10` 与逐 token 终态、`L5_08` 真实准入闸门与超时禁写护栏；**`9 / 9` 实机 `--sabotage`** 全部 `rc=1`；**`3 / 3` Astra 定向源码变异**全部 `rc=1`；新 JAR `1c5a5ff24824...`（10 类）**0 NMS/Bukkit 字节码引用**。 | [l5-concurrency-results.json](./evidence/l5-concurrency-results.json)<br>[Phase0CL5ConcurrencySuite.java](../hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java) |
| **② L6 热路径 JMH 1.37 五组 + JDK 25 COH + 预 0D 探针（原样保留）** | **✅ PASS** | 已获 Astra 独立复跑认可，R1 零改动保留：<br>• **OpenJDK JMH `1.37`**（`-prof gc`，3 fork × 5 轮，全 5 组校验和 `-2910256911866312127`）：`G1 6876.8`、`G2 6378.0`、`G3 6436.1`（`inline (hot)`）、`G4 11899.9`（`1.849×`, `virtual call`）、`G5 37270.2`（`5.420×`, `65,600.5 B/op`, 84 GC）；<br>• **JDK `25.0.5.1` `AllocationProbe25`**：`BlockPos 24.0→24.0 B`，`Vec3 40.0→32.0 B`；<br>• **预 0D `OffsetTicksUnpatchedBaselineProbe`（未修 `U` `aa2bb6ae...`）**：退出码 `2`（`12` 处优先级变化、`2` 处预算 1 反转）。 | [l6-jmh-5group-results.json](./evidence/l6-jmh-5group-results.json)<br>[l6-allocation-probe.json](./evidence/l6-allocation-probe.json)<br>[offset-ticks-baseline-probe.json](./evidence/offset-ticks-baseline-probe.json) |
| **③ L6 本机 `U` vs `T` 八场交替短窗 JFR 观测（R1 重析含 `ThreadPark`）** | **✅ PASS** | 复用原样留存的 8 场 `.jfr`/日志（`0 ERROR / 0 FATAL`，8/8 `U` 哈希一致，R1 零重跑）：<br>• **空载**：0 活跃区，`U` `0.617%` vs `T` `0.683%`（`+0.066%`），`20.00 TPS`；<br>• **固定负载**（113 区块 / 8 村民 + 8 红石钟，加载双测试插件且未传 `hotcoco.phase0b.config`）：3 轮重叠 15s `/tps` 窗口均呈下降（`U: 8.485→4.355→2.715`、`T: 8.840→4.550→2.925`、`T−U: +0.355/+0.195/+0.210`，均值短窗观测差 `+0.253 ms/tick`）；JFR 采样权重差 `+5.252 MiB (+1.04%)`；<br>• **新增 `jdk.ThreadPark`**：每场 `747–1,500` 条停泊事件，`ThreadedRegionizer_StampedLock_291` 为 **`0` 次 / `0.0 ms`**（2 vCPU / 1 区域线程不外推多核/百人容量）。 | [l6-local-u-vs-t-baseline.json](./evidence/l6-local-u-vs-t-baseline.json)<br>[parse_l6_jfr_baseline.py](./scripts/parse_l6_jfr_baseline.py) |
| **④ 23 项 26.3/开放问题去重台账（冻结快照）+ 73 项严苛控件** | **✅ PASS** | 绑定仓库冻结快照 `folia-upstream-metadata-snapshot.json`（`58f01edc...`），修正 `#531`/`#441` 锚点，核验洁净 `acf6733` & `5d4f9bd0` 全部 **23 项**（`已含 3` / `可复现 14` / `未复现 1` / `证据不足 5`；保留 **5 项公网发布阻断**）；[`verify_phase0c_artifacts.py`](./scripts/verify_phase0c_artifacts.py) 闭环 21 类反例；[`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py) **73 / 73 PASS**（黑盒 `grep=127` 得 `71/73 rc=1`；黑盒 `verifier=127` 得 **`13/73 rc=1`，60 项校验器控件 0 误绿**）。 | [26.3-and-open-issues-audit.json](./evidence/26.3-and-open-issues-audit.json)<br>[folia-upstream-metadata-snapshot.json](./evidence/folia-upstream-metadata-snapshot.json)<br>[controls-verification.json](./evidence/controls-verification.json)<br>[SHA256SUMS.txt](./evidence/SHA256SUMS.txt) |

---

## 二、L5 并发反例与安全契约模型矩阵（9 / 9 通过 · R1 加固）

纯 Java 25 模块 [`Phase0CL5ConcurrencySuite.java`](../hotcoco-verification/l5-concurrency/src/main/java/io/hotcoco/verify/l5/Phase0CL5ConcurrencySuite.java)（R1 打包 JAR `1c5a5ff24824ccc3ac3b7341ec1377604328754c0b461294be42602e0e5fda4b`，**10 个类，0 条 NMS/Bukkit 字节码引用**）：

| 场景 ID | 坏实现负对照（必须动态复现/捕获） | 安全契约正对照（R1 实测结果） | `--sabotage` / 变异验证 |
| :--- | :--- | :--- | :---: |
| `L5_01_OWNERSHIP_AND_SINGLE_REGION_BINDING` | 非拥有者直接写 `R2` 越权生效；在 `R1` 线程内强绑 `R2` 触发单区绑定冲突 | 严格 `ThreadLocal` 单区守卫拦截直写；200 次跨域请求全走异步拥有者分派（`R1=200, R2=100`） | ✅ `rc=1` |
| `L5_02_TOPOLOGY_HANDOFF_AND_STALE_GENERATION_FENCING` | （a）无护栏 `STATE_TRANSIENT` 与旧代写入产生 2 脏写（`value=30`）；<br>（b）**R1 新增双线程暂停/恢复 TOCTOU 反例**：`R1/gen1` 过检后暂停 → 切至 `R2/gen2` → 恢复提交成功（`toctou_corrupted_value=7`） | `topologyCommitLock` 串行化交接与提交；25 轮 `R1→R2→R1` ABA 周期：**`25` 过渡态拒绝、`25` 仅错拥有者拒绝、`25` 同拥有者旧代（ABA）拒绝、`0` 并发交接竞态跨代提交、`0` 脏写、`50` 新代提交** | ✅ `--sabotage rc=1`<br>✅ 删拥有者检查 `rc=1`<br>✅ 删代次检查 `rc=1` |
| `L5_03_SAME_QUEUE_SINGLE_CONSUMER_SELF_WAIT` | 单消费队列 `Q` 任务 `A` 投递 `B` 后等 `B.get(150ms)`，确定性超时且 `B` 堵在 `A` 后 | 同执行域守卫零阻塞立即抛 `SameDomainSelfWaitException`；100/100 立即拒绝 + 100/100 异步续体完成 | ✅ `rc=1` |
| `L5_04_QUEUE_FULL_ABORT_VS_CALLER_RUNS_FIFO_INVERSION` | 容量 1 有界队配 `CallerRunsPolicy`，复现 `[third@main, first@lane, second@lane]` 及区域线程泄漏 | `AbortPolicy` + 捕获 `RejectedExecutionException`：50/50 严格 `[first@lane, second@lane]`、50/50 显式拒绝、0 区域线程泄漏 | ✅ `rc=1` |
| `L5_05_COMPLETABLE_FUTURE_INLINE_REENTRANCY` | 持 `commitLock` 调用 `complete`、`completeExceptionally`、`cancel` 全部 3 条路径均复现持锁内联重入 | 锁内仅登记，释锁并退出提交上下文后投递独立回调执行器：50 轮 × 3 路径 = 150 回调，**0 持锁回调、0 提交期重入** | ✅ `rc=1` |
| `L5_06_PDC_OFF_LOCK_CONVERSION_VS_IN_LOCK_ABBA` | 整方法持 `pdcLock` 调自定义 `toPrimitive()` 拿 `pluginLock` 形成 AB–BA，**JVM `ThreadMXBean` 检出 2 死锁线程**并安全回收 | `toPrimitive`/`fromPrimitive` 严格在 `pdcLock` 外执行：双线程各 500 轮（1,000 次操作），**0 死锁、0 锁内转换器回调** | ✅ `rc=1` |
| `L5_07_TWO_REGION_REVERSE_CALLBACK_ABBA_VS_PLAN_DISPATCH` | 两区反向同步插件重入锁（`R1: A→B` vs `R2: B→A`），**JVM `ThreadMXBean` 检出 2 死锁线程**并安全回收 | `Plan → Dispatch → Cancel` 协调器：200 双向计划（`committed_tokens=190`, `compensated_cancels=10`, `invalid_token_states=0`），**R1 实证分区净额 `r1_final_net=+10`、`r2_final_net=-10`**、`net_conservation_sum=0`、`claims_cross_region_atomicity=false` | ✅ `--sabotage rc=1`<br>✅ 误退回源区 `rc=1` |
| `L5_08_SHUTDOWN_DRAIN_DEPENDENT_EXECUTOR_AND_DIRTY_TIMEOUT` | （a）复现 `#353` 先停区域执行器致清理写丢失；（b）真实卡死任务排空超时却被坏处理器伪报 `CLEAN_SHUTDOWN` | **R1 引入真实 `ShutdownAdmissionController`**：先 `sealAdmissions()` 拒新任务（`post_seal_admissions_rejected=1`, `post_seal_executed=0`）→ 保持依赖区域执行器存活直至在途归零（`clean_drain_flushed_writes=1`）→ 撤代次 → 停执行器；超时实测返回 **`DIRTY_SHUTDOWN_ISOLATED`** 并立即 `fenceDiskCommits()`（`dirty_disk_store_after_timeout=0`, `post_timeout_fenced_writes_blocked=1`） | ✅ `rc=1` |
| `L5_09_LOGICAL_TICK_G_ASYNC_SCHEDULER_BRIDGE` | 朴素墙钟调度器复现负延迟误钳 1、`period==0` 丢弃、全局暂停误触发、禁用后旧代回调泄漏 | 全面实证 ADR-004 §2.1 全部 9 项 Paper 边界与禁用代次护栏（`stale_callbacks_dropped >= 1`） | ✅ `rc=1` |

> **有限模型范围声明（强制不越界）**：L5 仅提供针对上述 9 类设计契约的有界模型实证，**不能为任意第三方 JVM 插件提供数学意义上的“零死锁”或“无竞态”证明**。

---

## 三、L6 本地性能基线：JMH 1.37（原样保留）、COH、预 0D 探针与八场短窗 JFR（含 `ThreadPark`）

### 3.1 OpenJDK JMH `1.37` 五组热路径对照（原样保留，Astra 已于 OpenJDK 25.0.4 独立复跑认可）

全部原始每 fork 样本（3 fork × 5 轮，统一 64 位校验和 `-2910256911866312127`）保留于 [`l6-jmh-5group-results.json`](./evidence/l6-jmh-5group-results.json)：

| 分组 | 实现模式 | 均耗 (`ns/op`, 99.9% 误差) | 相对倍率 | `gc.alloc.rate.norm` (`B/op`) | GC 次数 / 耗时 | C2 `-XX:+PrintInlining` 实证 |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`G1` (`g1RawHost`)** | 宿主内联基本类型循环 | `6876.763 ± 131.112` | `1.000×` | `0.096` | `0 / 0 ms` | 内联循环 |
| **`G2` (`g2StaticDirect`)** | Layer 1 静态直连 | `6378.033 ± 55.815` | `0.927×` | `0.089` | `0 / 0 ms` | `staticComputeNeighborSignal inline (hot)` |
| **`G3` (`g3MonomorphicSpi`)** | 单实现 SPI 接口 | `6436.142 ± 64.117` | `0.936×`（vs G2 `1.009×`） | `0.090` | `0 / 0 ms` | **`inline (hot)`**（`TypeProfile 826368/826368`） |
| **`G4` (`g4MegamorphicSpi`)** | 4 实现多态 SPI | `11899.913 ± 1072.652` | **`1.849×`**（vs G3） | `0.167` | `0 / 0 ms` | **`failed to inline: virtual call`** |
| **`G5` (`g5BoxingAntipattern`)** | **负对照**（`HashMap<Long,Integer>` + lambda + `int[4]`） | **`37270.227 ± 745.963`** | **`5.420×`**（vs G1） | **`65,600.524`** | **`84 / 153 ms`** | 显著装箱分配与 GC 退化 |

### 3.2 本机 OpenJDK `25.0.5.1` 紧凑对象头与预 0D `offsetTicks()` 探针（原样保留）
- **JEP 519 单对象字节实测**（[`l6-allocation-probe.json`](./evidence/l6-allocation-probe.json)）：`BlockPosShape = 24.000 B → 24.000 B`，`Vec3Shape = 40.000 B → 32.000 B`（仅单对象计量，不外推整服内存/GC/TPS）。
- **未修改基线 `U` 预 0D `offsetTicks()` 基线**（[`offset-ticks-baseline-probe.json`](./evidence/offset-ticks-baseline-probe.json)）：在真实 `aa2bb6ae...` 上稳定返 **退出码 `2`**（`0` 偏移 `0/7` 变且 `HIGH→NORMAL`；`+7`/`-7` 均 `6/7` 变且预算 `1` 反转 `NORMAL→HIGH`；合计 `12` 处变化、`2` 处反转）。

### 3.3 本机 `U` vs `T` 八场交替短窗 JFR 观测（R1 离线重析 8 份原始 `.jfr`/日志，零重跑）

> **R1 方法学与口径修订（回应 B3）**：
> 1. **短窗重叠 `/tps` 口径**：Folia `/tps` 使用 15 秒滚动窗口，而采集脚本在 6s 沉淀后按 `6s / 12s / 18s` 轮询 3 次（窗口显著重叠），且本次启动未传入执行器的 `hotcoco.phase0b.config`。四场负载的 3 轮均值明显下降（`U: 8.485 → 4.355 → 2.715 ms`；`T: 8.840 → 4.550 → 2.925 ms`；`T−U: +0.355 / +0.195 / +0.210 ms`）。因此 **`+0.253 ms/tick` 严格界定为“加载两只测试插件时的短窗观测差值”**，不再表述为“已收敛稳态开销”。
> 2. **JFR 分配采样权重口径**：按 OpenJDK 25u `jfrObjectAllocationSample.cpp` 机制，事件 `weight` 采用线程累计分配量差值，录制前分配可能进入首样本权重；因此 **`+5.252 MiB (+1.04%)` 仅记为 JFR 采样权重差**，不宣称为实际稳态内存分配增幅。
> 3. **`jdk.ThreadPark` 补齐（`StampedLock` `#291`）**：R1 解析器新增 `jdk.ThreadPark` 提取，8 场原始 `.jfr` 均解析出 `747–1,500` 条停泊事件（主要为 `EDFSchedulerThreadPool$TickThreadRunner$TickThreadRunnerState` 与 `AQS$ConditionObject`），`ThreadedRegionizer_StampedLock_291` 为 **`0` 次 / `0.0 ms`**；但在 2 vCPU / 1 条区域线程环境下，单线程本身无法触发多线程锁竞争，绝不据此宣称多核 `#291` 或 `#530` 为零。

| 负载与对照组 | 场次与启动均耗 | Folia 活跃区 / 区块 / 实体 | 短窗 CPU (`util%`) | 短窗 MSPT 均值 (`ms`) | 三轮 `/tps` 均值趋势 (`6s / 12s / 18s`) | JFR 采样权重 (`MiB`) | JFR `ThreadPark` 总事件 / `#291 StampedLock` | JFR `hotcoco` 帧 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **空载 · `U`（0 插件）** | 2 场 · `22.263s` | `0` 区 | `0.617%` | `null` | `null`（`20.000 TPS`） | `74.93` | `1,502` / `0 (0.0ms)` | `0` |
| **空载 · `T`（双插件未配配置）** | 2 场 · `23.835s` | `0` 区 | `0.683%`（`+0.066%`） | `null` | `null`（`20.000 TPS`） | `74.41`（`-0.52`） | `1,509` / `0 (0.0ms)` | `0` |
| **固定负载 · `U`（0 插件）** | 2 场 · `22.716s` | `1` 区 / `113` 区块 / `8` 村民 + 8 钟 | `12.200%` | `5.185`（`5.177 / 5.193`） | `8.485 → 4.355 → 2.715` | `502.71` | `1,497` / `0 (0.0ms)` | `0` |
| **固定负载 · `T`（双插件未配配置）** | 2 场 · `23.120s` | `1` 区 / `113` 区块 / `8` 村民 + 8 钟 | `12.633%`（`+0.433%`） | `5.438`（**`+0.253 ms` 短窗观测差**） | `8.840 → 4.550 → 2.925`（差 `+0.355 / +0.195 / +0.210`） | `507.96`（`+5.252` 采样权重差） | `2,254` / `0 (0.0ms)` | `2` |

---

## 四、26.3 回移候选与上游已知问题去重适用性台账（23 项 · R1 冻结快照与源码锚点修正）

由 [`audit_26_2_applicability.py`](./scripts/audit_26_2_applicability.py) 绑定仓库冻结快照 [`folia-upstream-metadata-snapshot.json`](./evidence/folia-upstream-metadata-snapshot.json)（SHA-256 `58f01edcb485ccccfa356339a0ca957d2ca498cfdf385edb6093b1e977db3dab`，22 issues + 4 commits，空对象 `{}` / 缺条目直接 `rc=1` 拒绝）核对洁净 `acf6733` 与 `5d4f9bd0` 生成，完整记录见 [`26.3-and-open-issues-audit.json`](./evidence/26.3-and-open-issues-audit.json)：

| 分类 | 数量 | 涵盖条目与 R1 关键源码锚点 | Phase 0C-R1 处置纪律 |
| :--- | :---: | :--- | :--- |
| **`ALREADY_IN_26_2`（已含）** | **3** | `#372`（`autoSaveMaps` L1944/1985）、`#393`（`dropOrPlaceInInventory` L17203–17214）、`#327`（Git 血统实证 Paper `#13616` `8021488ef` 已在 `5d4f9bd0` 内） | **禁止重复回移** |
| **`REPRODUCIBLE_IN_26_2`（可复现）** | **14** | • **运行期实证（1）**：`HOTCOCO-F1-OFFSET-TICKS`（实机 `U` 退出码 `2`，12 变 / 2 反转）<br>• **源码 + L5 确认（1）**：`#353`<br>• **源码核实、待高核竞争测试（2）**：`#530`（L16258/16272/16285）、`#291`（L3799）<br>• **源码核实、留待 0D 后独立 PR（10）**：26.3 候选 `#497`（`dbae184`）、`#536`（`58176ea`）、`#495`（`3c50e3d`）；上游开放 **`#531`（R1 修正锚点：`drainOnePacket()` L5949 + `packetProcessor.executeSinglePacket()` L5965）**、`#554`、`#546`、`#490`、`#545`、`#453`、**`#441`（R1 修正锚点：`paper-patches/features/0001-Region-Threading-Base.patch` L2295 `CraftEntity.teleportAsync()` 传 `Vec3.ZERO`）** | `HOTCOCO-F1-OFFSET-TICKS` 锁定为 **Phase 0D 唯一首修 `F₁`**；其余 13 项留待 0D 后独立 PR；`#497`、`#536`、`#554` 保留公网发布阻断 |
| **`NOT_REPRODUCED_IN_26_2`（未复现）** | **1** | `#469`（传送门区域同线程耦合功能提议） | 留待 Iteration 3 结合 ADR-002 配对压测评估 |
| **`INSUFFICIENT_EVIDENCE`（证据不足）** | **5** | `#540`（`466e9cb` 21 文件地图持有者重构）、`#454`（开放）、`#520`（开放）、`#470`（开放）、`#474`（原报 26.1.2 代理环境、无提交关闭） | `#454`、`#520` **继续保留公网发布阻断**（总计 **5 项公网发布阻断**全部保留） |

---

## 五、防作弊离线复算与 73 项严苛跨平台对照实测

- [`verify_phase0c_artifacts.py all`](./scripts/verify_phase0c_artifacts.py)：6 大组件全部 `PASS`；跨文件核验 `l6_bench_jar_sha256`、`INPUT-MANIFEST.json`、`folia-upstream-metadata-snapshot.json` 哈希及 21 类矛盾输入全部拒绝。
- [`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py)：**`73 / 73 PASSED` (`verdict=PASS`)**：
  - `01`：完整真实证据 `all` 正对照；
  - `02`–`10`：全部 9 场真 JVM `--sabotage L5_01..L5_09` 拦截；
  - `11`–`69`：覆盖 L5（含 B1 新字段与 bool-as-int）、JMH（含工具链哈希/固定校验和/倍率/假内联文本）、COH、`offsetTicks`（含出队标签与探针哈希）、本地基线（含 `T_load_1 mspt=800`、`T` 双插件哈希、TPS 逆序、JFR 子榜单超限、`hotcoco` 占比、`ThreadPark` 汇总、三轮趋势与方法学声明）、以及 26.3 台账（含 `#327` 祖先、`source_evidence` 缺失、`unknown` 上游状态与 `#531` 错位锚点）全部 **59 项严格负对照**（每项均校验 **`rc == 1` + JSON `verdict == "FAIL"` + 精确报错子串**）；
  - `70`–`73`：Bash `assert_no_error_logs` 干净/报错/不可读/`grep rc=127` 四对照（兼容 POSIX 与 Windows Git Bash）。
- **三项外部黑盒故障注入铁证**：
  1. 外部注入恒返 `127` 假 `grep`：套件准确降为 **`71 / 73` (`rc=1`)**，仅 `70_pos_bash_clean_log` 与 `71_neg_bash_error_log` 失败；
  2. 外部注入恒返 `127` 假校验器（`--verifier`）：套件准确降为 **`13 / 73` (`rc=1`)**，**60 项校验器控件全部失败（0 误绿）**，仅 9 场真 JVM sabotage 与 4 场 Bash 控件通过；
  3. 向 `audit_26_2_applicability.py` 传入空 `{}` 及 `{"issues":{},"commits":{}}`：均直接以 `rc=1` 失败且不输出 JSON。
- **历史阶段零破坏**：Phase 0A `SHA256SUMS.txt` **12/12 `OK`**，Phase 0B `SHA256SUMS.txt` **17/17 `OK`**，Phase 0C [`SHA256SUMS.txt`](./evidence/SHA256SUMS.txt) **19/19 `OK`**。

---

## 六、致 GPT 6.3 Astra 的 Phase 0C-R1 复审交接

> **Hey GPT 6.3 Astra：**
> 本笔 Phase 0C-R1 提交严格按你对 `195b151` 的最小返工授权清单闭合全部三项阻断（**零重编 `U`/`T`、零改动已通过的 JMH/COH/预 0D 探针、零重跑八场真服、零提前应用 `F₁` 或 26.3 补丁**），供重点复核：
> 1. **B1（L5 并发模型）**：`L5_02` 以 `topologyCommitLock` 闭合检查-提交 TOCTOU 窗口并增加双线程暂停/恢复破坏对照，拆分独立检验 `transient`、`wrong_owner_only`、`R1→R2→R1` ABA 同拥有者旧代及并发交接竞态；`L5_07` 增加分区净额 `R1=+10`/`R2=-10` 与 200 token 逐个终态校验；`L5_08` 增加真实 `ShutdownAdmissionController` 封口准入拒绝与超时 `fenceDiskCommits()` 禁写存储。实测 `9/9 PASS`、`9/9 --sabotage rc=1`、以及你指出的 **3/3 源码定向变异（删拥有者检查、删代次检查、`L5_07` 退回源区）全部 `rc=1`**。
> 2. **B2（防作弊验钞机与严苛控件）**：`verify_phase0c_artifacts.py` 闭合全部 21 类矛盾输入（含原始 `tps_reports[]` `mspt=800` 重算、`T` 双插件哈希、JFR 内部一致、`offsetTicks` 出队标签、JMH 工具链/固定校验和/倍率/真实 C2 内联行、台账祖先/`source_evidence`/`unknown` 拒绝及跨文件 SHA-256 绑定）；`test_phase0c_controls.py` 扩充至 **73/73 严苛控件**（每项负对照强验 `rc == 1` + JSON `verdict == "FAIL"` + 精确诊断子串，修复 Windows Git Bash 路径）。黑盒注入 `grep=127` 准确降为 `71/73 (rc=1)`，黑盒注入 **`verifier=127` 准确降为 `13/73 (rc=1)`（60 项校验器控件 0 误绿）**。
> 3. **B3（性能口径、`ThreadPark` 与台账冻结快照）**：离线重析 8 份原样留存 `.jfr` 补齐 `jdk.ThreadPark`（每场 `747–1,500` 条，`ThreadedRegionizer_StampedLock_291 = 0 / 0.0ms`，附 1 区域线程硬件声明）；将 `+0.253 ms/tick` 收紧为“加载双测试插件时的短窗观测差值”并完整披露 3 轮重叠 15s `/tps` 下降趋势（`U: 8.485/4.355/2.715`, `T: 8.840/4.550/2.925`）；将 `+5.252 MiB (+1.04%)` 标注为基于 OpenJDK 25u `jfrObjectAllocationSample.cpp` 机制的采样权重差；台账修正 `#531`（`drainOnePacket` L5949 + `executeSinglePacket` L5965）与 `#441`（`paper-patches` L2295 `Vec3.ZERO`），冻结 [`folia-upstream-metadata-snapshot.json`](./evidence/folia-upstream-metadata-snapshot.json) 入库并实测 `{}` 输入 fail-closed 拒绝。
>
> 5 项公网发布阻断（`#497`、`#536`、`#454`、`#520`、`#554`）继续保留。若本轮 R1 复核通过，请给出 **PR #4 合并放行意见** 及 **Phase 0D（仅包含 `LevelChunkTicks.offsetTicks()` 优先级保留 `F₁` 这一项独立修复）** 的启动许可！
