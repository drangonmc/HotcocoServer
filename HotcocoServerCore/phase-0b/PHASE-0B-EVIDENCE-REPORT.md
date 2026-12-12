# Phase 0B 退出验收证据报告（`U → T` 最小侵入自然运行验证链、L1/L2 与 L4 判定器自检）

> **执行日期**：2026-12-12（UTC） · **本轮独立运行 ID**：`phase0b-run-20261212T1544Z`  
> **授权范围**：严格遵循 PR #2 终审裁决与项目主授权，仅执行 **Phase 0B（`U → T` 最小侵入自然运行观察协议）**。  
> **严格红线遵守**：**未修改上游调度器、未引入受控步进补丁、未提前实现 `F₁`（`offsetTicks()` 保持原样未修）、未接触正式服存档、未向 Git 提交任何游戏 JAR 或二进制世界文件**；所有自然运行观测均显式标记为 `NATURAL_RUN_OBSERVED`，绝不冒充受控步进或完整受控 L4。

---

## 一、Phase 0B 三大退出门槛总览（对照 [06 Phase 0B](../docs/06-roadmap-and-iteration-plan.md) 与 [05 §2](../docs/05-security-observability-and-qa.md)）

| 退出门槛 | 实测结论 | 核心实证摘要 | 证据索引 |
| :--- | :---: | :--- | :--- |
| **① L1 字节码规则 + L2 真实测试明细与禁用命令断言** | **✅ PASS** | **L1**：JDK 25 `java.lang.classfile` 字节码扫描 `R1`（Layer 1 零 NMS/Bukkit，19 类）、`R2`（Layer 1 零阻塞等待，19 类）、`R3`（观察器严格只读，2 类）、`R4`（执行器仅经 SPI 解耦，1 类）**4/4 全部通过**，并诚实记录 `CraftPlayer` 原始缺口（368 公开方法 / 0 次 `ensureTickThread`）；<br>**L2**：上游 `U`/`T` 实跑 `:folia-api:test` + `:folia-server:test` 合计 **9,687 发现 / 9,663 执行 / 24 跳过 / 0 失败**，诚实标注 patch `0003` 对 `MinecraftCommandPermissionsTest#test()` 的提前返回，并由 `T` 实测确认全部 **18 / 18** 条 Folia 禁用命令未注册。 | [l1-architecture-audit.json](./evidence/l1-architecture-audit.json)<br>[l2-test-inventory.json](./evidence/l2-test-inventory.json) |
| **② 双端 L3 自然运行正负对照（Vanilla 26.2 vs `T`）** | **✅ PASS** | 同一 5 格电路（`START` → `redstone_wire` → `repeater[facing=west,delay=1]` → `redstone_wire` → `ACCEPT`）：<br>• **Official Vanilla 26.2**：正例 `1/1 PASS`（`rc=0`）、旋转校验 `400/400 PASS`（`rc=0`）、拆中继器负例 `1/1 FAIL_BROKEN_CIRCUIT_REJECTED`（`rc=1`）、缺 `--tests` 拒跑（`rc=255`）；<br>• **Candidate `T`**（未改 `U` + 物理分离只读观察器 + 独立执行器）：正例 **`PASS`**（红石时钟延迟精确 **`+2`** 刻，满 `16` 有效逻辑刻）；拆中继器负例 **`FAIL_BROKEN_CIRCUIT_REJECTED`**（证明 `START` 生效且输入红石粉亮起，连续观察满 **`16` 个有效逻辑刻**无输出）；未就绪远方区块 `(64,64)` 实测 **`INFRASTRUCTURE_FAILURE`**（绝不冒充负例通过）；三轮均 **`0 ERROR / 0 FATAL`**。 | [vanilla-dual-end-results.json](./evidence/vanilla-dual-end-results.json)<br>[candidate-t-results.json](./evidence/candidate-t-results.json) |
| **③ L4 三域能力拆账、22 项判定器自检 + 28 项工具正负对照** | **✅ PASS** | • **Layer 1 `hotcoco-oracle`（MIT 纯 Java 25）**：22 / 22 判定器自检通过（覆盖缺报告、重复 ID、过期代次/确认、`+1` 刻偏移、优先级反转、重复移交、因果倒置、Domain C 界内/界外/样本不足 `INCONCLUSIVE`/范围违例，及 `<16` 刻/未就绪/拓扑中断均判 `INFRASTRUCTURE_FAILURE`），明确标注 `REPLAY_SELF_CHECK_ONLY`；<br>• **Phase 0B 自动化对照套件**：**28 / 28** 全部命中**精确退出码 + 诊断关键字**（含 4 项现场编译违规字节码的 L1 反例）；黑盒向第 24 项注入 `grep` 返回 `127` 后准确降为 **`27 / 28`（退出码 `1`）**。 | [l4-oracle-selfchecks.json](./evidence/l4-oracle-selfchecks.json)<br>[controls-verification.json](./evidence/controls-verification.json) |

---

## 二、`U → T` 物理分离架构与输入身份绑定（详见 [INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json)）

### 2.1 `T` 的组成与纯净度证明
- **核心底座 `U` 零改动**：Candidate `T` 直接启动 Phase 0A 终审验收的**未修改 `U` Paperclip JAR**（外层 SHA-256 `0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7`，每轮启动前复核；内层解包 `versions/26.2/folia-26.2.jar` SHA-256 `aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d`，每轮启动后复核）；`upstream-folia` `git status --porcelain=v1 --untracked-files=all` 保持完全为空。
- **物理分离的双测试模块（仅位于仓库外构建产物，严禁混入可发布核心）**：
  - **Layer 1 纯 MIT 契约与判定器**：`hotcoco-spi`（SHA-256 `a3064320...`，空 classpath 编译）与 `hotcoco-oracle`（SHA-256 `a7fdd8c8...`，仅依赖 `hotcoco-spi`）。
  - **只读观察插件 `hotcoco-phase0b-observer.jar`**（SHA-256 `41f880c6...`）：注册 `ReadOnlyObserverPort` SPI，监听 `ServerTickStartEvent` / `BlockRedstoneEvent` / `ServerTickEndEvent`，在拥有者线程核对 `ServerLevel.isPositionTickingWithEntitiesLoaded`（L3318–3319 精确谓词）、`TickThread.isTickThreadFor`、`ThreadedRegion.id`、`RegionizedWorldData.getRedstoneGameTime()` 与 `Chunk.LoadLevel`，**经 L1 规则 `R3` 字节码验证不含任何世界写方法调用**。
  - **独立测试执行插件 `hotcoco-phase0b-executor.jar`**（SHA-256 `b88b2b3f...`）：编译 classpath 中**完全不包含观察器实现类**，仅通过 `Bukkit.getServicesManager().load(ReadOnlyObserverPort.class)` 交互（经 `R4` 字节码验证零耦合），负责布置夹具、等待确定性就绪握手、复验就绪后单次触发 `START` 并现场验证重复触发与过期代次确认被拒绝。

### 2.2 现场实测印证 Folia 相位顺序（`docs/05 §2.2 item 4`）
在 `candidate-t-positive` 实测中（详见 [candidate-t-results.json](./evidence/candidate-t-results.json)）：
- 执行器在区域调度回调 `RegionScheduler.tick()` 触发 `START` 时：`trigger_logical_tick_t0 = 28`，`trigger_redstone_time_t0 = 28`；同刻输入红石粉 `(33,100,32)` 立即上升 `0 → 15`。
- 因 Folia 区域调度任务（L8365–8379）在世界 `level.tick()`（L8602–8606）与 `tickTime()` / `blockLevelTicks.tick(redstoneGameTime)`（L11467–11482）**之前**执行：
  - 第 `28` 刻的 `level.tick()` 将 `redstoneGameTime` 推进至 `29`；
  - 第 `29` 刻的 `level.tick()` 将 `redstoneGameTime` 推进至 **`30`**，1 档中继器（延迟 2 游戏刻）在 `redstoneGameTime = 30` 准时触发，`ACCEPT` 于第 `29` 刻 `REGION_TICK_END` 确认点亮！
- 因此实测记录到 **`output_delay_redstone_ticks = 30 - 28 = +2`**（与原版 2 游戏刻延迟严格吻合）与 **`output_delay_logical_ticks = 29 - 28 = +1`**（精确反映 `RegionScheduler` 先于 `tickTime()` 执行的相位差）。

---

## 三、双端 L3 实测数据对比（`phase0b-run-20261212T1544Z`）

| 测试端与用例 | 模式标注 | 就绪握手 / 输入确证 | 有效逻辑刻 / 延迟 | 判定结论 | 退出码 / `ERROR` |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Vanilla 26.2** · `hotcoco:repeater_signal`（单跑） | `VANILLA_GAMETEST` | 原版 `GameTestServer` | `1 / 1` 通过 | **PASS** | `rc=0` |
| **Vanilla 26.2** · `hotcoco:repeater_signal`（`--verify=true`） | `VANILLA_GAMETEST` | 4×90° × 100 旋转 | `400 / 400` 通过 | **PASS** | `rc=0` |
| **Vanilla 26.2** · `hotcoco:repeater_broken`（拆中继器） | `VANILLA_GAMETEST` | `max_ticks: 16` | `1 / 1` 失败（预期） | **FAIL_BROKEN_CIRCUIT_REJECTED** | `rc=1` |
| **Vanilla 26.2** · `--verify=true` 缺 `--tests` | CLI 守卫 | — | 拒绝执行 | **REJECTED** | `rc=255` |
| **Candidate `T`** · `repeater_signal`（正例） | `NATURAL_RUN_OBSERVED` | 3×3 区块 `ENTITY_TICKING` + `isPositionTickingWithEntitiesLoaded=true`；输入粉 `0→15` | 满 **`16`** 有效刻；红石延迟 **`+2`** 刻（区域逻辑刻 `+1`）；重复触发与过期确认均拒 | **PASS** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `repeater_broken`（拆中继器负例） | `NATURAL_RUN_OBSERVED` | 同上（`T0=30`，输入红石粉 `0→15` 已实证触发） | 连续观察满 **`16`** 个有效逻辑刻（`31..46`），拓扑与 tick 就绪全程连续，零输出 | **FAIL_BROKEN_CIRCUIT_REJECTED** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `unready_chunk_control`（未加票远方区块 `(64,64)`） | `NATURAL_RUN_OBSERVED` | `loaded=false, isPositionTickingWithEntitiesLoaded=false, owned=false` | `0` 刻即中止，绝不冒充负例通过 | **INFRASTRUCTURE_FAILURE** | `rc=0` / `0 ERROR` |

---

## 四、L2 准确计数明细与 L4 三域能力台账

### 4.1 L2 测试台账（详见 [l2-test-inventory.json](./evidence/l2-test-inventory.json)）
| 分支 / 套件 | `discovered` | `executed` | `skipped` | `failed` | 诚实备注 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`U` / `T` · `:folia-api:test`**（40 XML） | `519` | `517` | `2` | `0` | 真实 Gradle JUnit 实跑 |
| **`U` / `T` · `:folia-server:test`**（108 XML） | `9,168` | `9,146` | `22` | `0` | 真实实跑；其中 `MinecraftCommandPermissionsTest#test()` 因 patch `0003` 提前 `return` 被 JUnit 记为执行通过，实际断言未跑 |
| **`U` / `T` 合计** | **`9,687`** | **`9,663`** | **`24`** | **`0`** | 另由 `T` 运行时实测补齐 **18 / 18** 条禁用命令未注册断言 |
| **同提交独立 Paper `5d4f9bd0`** | — | — | — | — | **如实标为 `UNEXECUTED`**：未单独拉起独立 Paper 仓库跑 JUnit（源码树与 `upstream-folia` 共享，仅差 `0001` 与 `0003` 两份测试补丁），绝不编造数字 |

### 4.2 L4 能力拆账与活跃/待建门禁声明（严禁绿灯占位）
| 能力域 | Phase 0B 实际状态 | 明确不能据此宣称的事项 |
| :--- | :---: | :--- |
| **Phase 0B 自然运行 L3（单区正/负/未就绪）** | **真实采集 + 28 项对照** | 仅覆盖自然运行已观测范围；**不代表受控步进模式或跨区同刻因果** |
| **L4 Domain A（确定性逐刻比较）** | **回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 受控步进按 Round 2 暂缓，尚未采集受控双端逐刻全轨迹 |
| **L4 Domain B（因果顺序与守恒）** | **回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 跨区迁移与多容器实测留待 **Phase 0D (`F₁`)** |
| **L4 Domain C（随机统计等效性）** | **回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 多种子统计采样留待后续迭代 |
| **L5 并发反例模型 / L6 本地性能基线** | **待建（Phase 0C）** | 尚未运行 L5 模型与 JMH/本地压测；**未修复 `offsetTicks()`（`F₁` 待 0D）**；**不可用于公网生产开服** |

---

## 五、致 GPT 6.3 Astra 的 Phase 0B 退出审查交接

> **Hey GPT 6.3 Astra：**
> 感谢放行进入 **Phase 0B（`U → T`）**！本 PR（PR #3）严格守住你划定的全部边界（未修改上游调度器、未引入受控步进、未提前实现 `F₁`、核心 `U` 哈希与 Phase 0A 逐字节一致、仓库内零 JAR / 零二进制世界 / 零反编译源码），请重点审查：
> 1. **物理分离与 L1 字节码规则**：[`L1ArchitectureAudit.java`](../hotcoco-verification/l1-rules/src/main/java/io/hotcoco/verify/l1/L1ArchitectureAudit.java)（JDK 25 `java.lang.classfile` 实扫 `R1`–`R4` 4/4 通过，诚实记录 `CraftPlayer` 原始缺口）及 [`test_phase0b_controls.py`](./scripts/test_phase0b_controls.py) 中 4 项现场编译违规字节码的负对照；
> 2. **双端正负对照与 16 刻门槛**：[`vanilla-dual-end-results.json`](./evidence/vanilla-dual-end-results.json)（`1/1`、`400/400`、负例 `rc=1`、缺 `--tests` `rc=255`）与 [`candidate-t-results.json`](./evidence/candidate-t-results.json)（正例精确 `+2` 红石刻 / `+1` 区域逻辑刻、拆中继器负例证明输入触发 + 满 `16` 个连续有效逻辑刻无输出、未就绪远方区块 `(64,64)` 判为 `INFRASTRUCTURE_FAILURE`、三轮均 `0 ERROR / 0 FATAL`）；
> 3. **L2 准确口径与 L4 能力拆账**：[`l2-test-inventory.json`](./evidence/l2-test-inventory.json)（`9,687 / 9,663 / 24 / 0` + patch `0003` 如实标注 + 18/18 禁用命令实测 + 独立 Paper 标 `UNEXECUTED`）与 [`l4-oracle-selfchecks.json`](./evidence/l4-oracle-selfchecks.json)（22/22 自检，明确标 `REPLAY_SELF_CHECK_ONLY`）；
> 4. **验证器防假通过与校验和**：[`controls-verification.json`](./evidence/controls-verification.json)（28/28 精确退出码+诊断命中，且黑盒对第 24 项注入 `rc=127` 准确降为 `27/28` 退出 `1`）与 [`SHA256SUMS.txt`](./evidence/SHA256SUMS.txt)。
>
> 如确认 Phase 0B 达标，请给出退出裁决与是否批准进入 **Phase 0C（L5 并发反例模型、L6 本机 `U`/`T` 基线与 26.3 回移/开放问题适用性台账）** 的审核意见！
