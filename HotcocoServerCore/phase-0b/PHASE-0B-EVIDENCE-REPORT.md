# Phase 0B-R1 退出验收证据报告（`U → T` 最小侵入自然运行验证链、L1/L2 与 L4 判定器自检）

> **执行日期**：2026-12-12（UTC） · **本轮全新唯一沙盒运行 ID**：`phase0b-r1-20261212T1639Z`（首轮沙盒 `phase0b-run-20261212T1544Z` 原样完整保留）  
> **授权范围**：严格遵循 PR #2 终审裁决与 PR #3 首轮审查整改要求，仅执行 **Phase 0B-R1（`U → T` 最小侵入自然运行观察协议与验证器防假通过加固）**。  
> **严格红线遵守**：**未修改上游调度器、未引入受控步进补丁、未提前实现 `F₁`（`offsetTicks()` 保持原样未修）、未提前实施 L5/L6、未接触正式服存档、未向 Git 提交任何游戏 JAR 或二进制世界文件**；所有自然运行观测均显式标记为 `NATURAL_RUN_OBSERVED`，绝不冒充受控步进或完整受控 L4。

---

## 一、PR #3 首轮审查全部阻断项（B1–B4 + L4 三域 + 跨平台复跑）定向闭环台账

| 首轮审查问题 | 严重度 | R1 源码与机制整改 | 本轮全新沙盒实证闭环 |
| :--- | :---: | :--- | :--- |
| **B1 · Vanilla 负对照缺少输入激活证据**（移除输入红石粉仍误判 `FAIL_BROKEN_CIRCUIT_REJECTED`） | 🔴 阻断 | 1. [`generate_vanilla_datapack.py`](./scripts/generate_vanilla_datapack.py) 扩展结构至 `[5,2,3]`，经输入粉 `(1,1,0)` → 支路粉 `(1,1,1)`（与 `START (0,1,0)` 对角隔离）→ `test_block[mode=log]` `(1,1,2)` 写入 `HOTCOCO_INPUT_WIRE_ACTIVATED`，并新增第 3 个活体反例 `hotcoco:repeater_no_input`；<br>2. [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 解析真实 gzip NBT 结构、`test_instance` JSON（`max_ticks>=16`、`setup_ticks==2`）、Vanilla 日志 `HOTCOCO_INPUT_WIRE_ACTIVATED` 次数（必须 `>= tests`）与 `"within 16 ticks"` 超时文本，缺输入一律判 `INFRASTRUCTURE_FAILURE`。 | 真实 Vanilla 26.2 实测 `repeater_no_input`：`start_log_count=1`、**`input_wire_activated_log_count=0`**，准确判为 **`INFRASTRUCTURE_FAILURE`**；控件 `15`–`18` 实测 4 类 B1 变体全部拒绝（`rc=1`）。 |
| **B2 · Candidate `T` 判定器轻信汇总字段；执行器未证明第二次真实触发在副作用前被拒** | 🔴 阻断 | 1. [`Phase0BObserverPlugin.java`](../hotcoco-verification/phase0b-observer/src/main/java/io/hotcoco/verify/observer/Phase0BObserverPlugin.java) 对 `T0+1..T0+16` **每一个**连续逻辑刻输出显式 `REGION_TICK_END` 事件；<br>2. [`Phase0BExecutorPlugin.java`](../hotcoco-verification/phase0b-executor/src/main/java/io/hotcoco/verify/executor/Phase0BExecutorPlugin.java) 新增 `SingleShotTriggerGate` 在调用 `startTestBe.trigger()` **之前**拦截重复与过期代次触发，向 `executor-receipt.json` 记录 `real_trigger_invocations=1`、`second_trigger_blocked_before_side_effect=true`、`stale_gen_trigger_blocked_before_side_effect=true`；<br>3. [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 与 [`NaturalRunPhase0BJudge.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/NaturalRunPhase0BJudge.java) 逐行 `json.loads()` 校验 JSONL 并强制与 `report["events"]` 深度相等，交叉绑定回执，完全从 `events` 重算 `T0/R0`、输入粉边沿、16 个连续 `REGION_TICK_END`、全事件 `region_id` 一致性及双延迟（红石 `+2` / 逻辑 `+1`），并按 `--expected-failure-substr` 锁死未就绪原因。 | `positive`（20 条事件，16 连续 `REGION_TICK_END`，`real_trigger_invocations=1`）、`negative`（18 条事件，16 连续零输出 `REGION_TICK_END`，`real_trigger_invocations=1`）、`infra-unready`（锁死 `isPositionTickingWithEntitiesLoaded=false`）；控件 `33`–`40` 覆盖 Astra 全部 7 项篡改 + 回执违例，**8/8 拒绝**（含 6 行非法 JSONL 准确返回 `rc=2`）。 |
| **B3 · L1 四条字节码规则均存在可编译绕过**（仅声明字段、`Future.get()`、`World.setTime(100L)`） | 🔴 阻断 | [`L1ArchitectureAudit.java`](../hotcoco-verification/l1-rules/src/main/java/io/hotcoco/verify/l1/L1ArchitectureAudit.java) 全面升级：<br>• `R1`/`R4` 全量解析字段描述符、方法描述符、泛型 `Signature`、常量池与指令类型；<br>• `R2` 扩展覆盖 `Future#get`、`Thread#join`、`CountDownLatch#await`、`LockSupport#park*`、`BlockingQueue#take/put` 等类与接口调用；<br>• `R3` **废除黑名单，改为显式严格只读白名单**（`ALLOWED_OBSERVER_HOST_CALLS`）+ 禁止 `PUTFIELD`/`PUTSTATIC` 写宿主字段，未列出的任何 Bukkit/Paper/Folia/NMS 调用一律拒绝。 | 对新编译模块实扫 `R1`–`R4` **4/4 全通过**（0 违规）；控件 `01`–`08` 现场编译全部 8 个违规样本（含 `BadFieldOnlyWorld`、`BadFutureGet`、`BadSetTimeObserver`、`BadFieldCoupledExecutor`），**8/8 准确拦截（`rc=1`）**。 |
| **B4 · L2 收集器遇到失败/零测试/777 夸大/矛盾命令仍返回 0；独立 Paper `5d4f9bd0` 未跑** | 🔴 阻断 | 1. [`collect_l2_inventory.py`](./scripts/collect_l2_inventory.py) 逐文件交叉核对 `tests/skipped/failures/errors` 属性与真实子元素个数，发现 `discovered==0`、`executed==0`、`failed>0` 或属性不符一律 `rc=1`；从 `command_registered_in_root` 重算 18 项禁用命令并校验与汇总严格一致；<br>2. 在独立目录克隆同提交 Paper `5d4f9bd0`，原样执行 `applyPatches` + `:paper-api:test` + `:paper-server:test`（`git status` 洁净）。 | 独立 Paper `5d4f9bd0` 实跑 **9,687 发现 / 9,663 执行 / 24 跳过 / 0 失败**（含真实未改版 `MinecraftCommandPermissionsTest` 通过）；控件 `41`–`45` 实测 Astra 全部 4 组 L2 异常注入，**4/4 准确阻断（`rc=1`）**。 |
| **L4 三域追加反例**（Domain A `subTickOrder`、Domain B `int` 溢出、Domain C 小样本 $t$ 临界值） | 🟠 修订 | • [`DomainAComparator.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/DomainAComparator.java) 强制逐条比对 `subTickOrder` 及同刻非递减；<br>• [`DomainBCausalityJudge.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/DomainBCausalityJudge.java) 切换为 `java.math.BigInteger` 精确累加；<br>• [`DomainCStatEquivalence.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/DomainCStatEquivalence.java) 内嵌完整 **NIST 双侧 95% Student-$t$ 临界值表**（`df=1 → 12.7062`，`df=2 → 4.3027` … `df=30 → 2.0423`）。 | [`OracleSelfCheckMain.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/OracleSelfCheckMain.java) 扩至 **28 / 28 全部通过**（含 `19_domainA_same_tick_subtickorder_reversed`、`23_domainB_int32_overflow_conservation_breach`、`28_domainC_df1_nist_t_12_706_prevents_false_pass`）。 |
| **跨平台可复跑性**（Windows 类路径分隔符与不可读文件模拟） | 🟡 改进 | [`test_phase0b_controls.py`](./scripts/test_phase0b_controls.py) 使用 `os.pathsep` 拼接 Java 类路径，并对 `os.name == "nt"` 采用 Win32 独占文件句柄（`CreateFileW`, `dwShareMode=0`）模拟不可读返回 `rc=2`。 | Linux 全套 **50 / 50 通过**，且黑盒对 `grep` 注入 `rc=127` 准确降为 **`49 / 50`（退出码 `1`，唯一失败项 `46_neg_bash_log_contains_ERROR`）**。 |

---

## 二、Phase 0B-R1 三大退出门槛总览（对照 [06 Phase 0B](../docs/06-roadmap-and-iteration-plan.md) 与 [05 §2](../docs/05-security-observability-and-qa.md)）

| 退出门槛 | 实测结论 | 核心实证摘要 | 证据索引 |
| :--- | :---: | :--- | :--- |
| **① L1 严格白名单字节码规则 + L2 双分支真实测试明细与禁用命令断言** | **✅ PASS** | **L1**：`R1`（19 类）、`R2`（19 类）、`R3` 严格只读白名单（2 类）、`R4` 全描述符解耦（2 类）**4/4 全部通过**，另加 8 项现场编译反例全部拦截；诚实记录 `CraftPlayer` 原始缺口（368 公开方法 / 0 次 `ensureTickThread`）；<br>**L2**：上游 Folia `U`/`T`（`acf6733`）与独立同提交 Paper（`5d4f9bd0`）双双实跑，各自 **9,687 发现 / 9,663 执行 / 24 跳过 / 0 失败**，诚实标注 patch `0003` 对 Folia `MinecraftCommandPermissionsTest#test()` 的提前返回，并由 `T` 实测确认全部 **18 / 18** 条禁用命令未注册。 | [l1-architecture-audit.json](./evidence/l1-architecture-audit.json)<br>[l2-test-inventory.json](./evidence/l2-test-inventory.json) |
| **② 双端 L3 自然运行正负对照与活体反例（Vanilla 26.2 vs `T`）** | **✅ PASS** | 同一电路拓扑 + `TestBlockMode.LOG` 输入粉激活支路：<br>• **Official Vanilla 26.2**：正例 `1/1 PASS`（2 次 LOG）、400× 旋转校验 `400/400 PASS`（800 次 LOG）、拆中继器负例 `1/1 FAIL_BROKEN_CIRCUIT_REJECTED`（2 次 LOG + 16 刻超时）、**活体 `repeater_no_input` 缺输入反例 `1/1 INFRASTRUCTURE_FAILURE`（0 次 LOG）**、缺 `--tests` 拒跑（`rc=255`）；<br>• **Candidate `T`**（未改 `U` `0b9026c1...` + 内层 `aa2bb6ae...` + 物理分离只读观察器 + 单次触发门禁执行器）：正例 **`PASS`**（红石延迟 **`+2`** / 逻辑延迟 **`+1`**，20 条事件含满 `16` 个连续 `REGION_TICK_END`，`real_trigger_invocations=1`）；拆中继器负例 **`FAIL_BROKEN_CIRCUIT_REJECTED`**（18 条事件含满 `16` 个连续零输出 `REGION_TICK_END`，`real_trigger_invocations=1`）；远方未就绪区块 `(64,64)` 实测 **`INFRASTRUCTURE_FAILURE`**（锁死 `isPositionTickingWithEntitiesLoaded=false`）；三轮均 **`0 ERROR / 0 FATAL`**。 | [vanilla-dual-end-results.json](./evidence/vanilla-dual-end-results.json)<br>[candidate-t-results.json](./evidence/candidate-t-results.json) |
| **③ L4 三域能力拆账、28 项判定器自检 + 50 项工具正负对照** | **✅ PASS** | • **Layer 1 `hotcoco-oracle`（MIT 纯 Java 25）**：**28 / 28** 自检通过（含 R1 新增的 `subTickOrder`、`BigInteger` 守恒、NIST `df=1 t=12.7062` 及 3 项事件篡改反例），明确标注 `REPLAY_SELF_CHECK_ONLY`；<br>• **Phase 0B-R1 跨平台自动化对照套件**：**50 / 50** 全部命中精确退出码 + 诊断关键字；黑盒向第 46 项注入 `grep` 返回 `127` 后准确降为 **`49 / 50`（退出码 `1`）**。 | [l4-oracle-selfchecks.json](./evidence/l4-oracle-selfchecks.json)<br>[controls-verification.json](./evidence/controls-verification.json) |

---

## 三、`U → T` 物理分离身份绑定（详见 [INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json)）

- **核心底座 `U` 零改动**：Candidate `T` 启动的仍是 Phase 0A 终审冻结的未修改 `U`（外层 Paperclip SHA-256 `0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7`，内层 `versions/26.2/folia-26.2.jar` SHA-256 `aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d`）；`upstream-folia`（`acf6733`）与 `upstream-paper-5d4f9bd0`（`5d4f9bd0`）`git status --porcelain=v1 --untracked-files=all` 均完全为空。
- **本轮新构建测试产物（仅位于外部沙盒，绝不入库）**：
  - `hotcoco-spi.jar` (`4e0931ee78eb...`) · `hotcoco-oracle.jar` (`b0ebb00e4b29...`) · `hotcoco-l1-rules.jar` (`cb3d3ec9857a...`)
  - `hotcoco-phase0b-observer.jar` (`cdfb859fdff0...`) · `hotcoco-phase0b-executor.jar` (`45e4dbf67351...`)
- **Folia 相位顺序二次复验**：本轮 `candidate-t-positive` 中 `T0 = 36, R0 = 36`，中继器于 `output_logical_tick = 37, output_redstone_time = 38` 点亮 `ACCEPT`，稳定复现 **`output_delay_redstone_ticks = +2`** 与 **`output_delay_logical_ticks = +1`**（`RegionScheduler` 先于 `level.tick()` / `tickTime()` / `blockLevelTicks.tick()` 执行）。

---

## 四、双端 L3 实测与 L2 双分支台账（`phase0b-r1-20261212T1639Z`）

### 4.1 双端 L3 实测矩阵
| 测试端与用例 | 模式标注 | 输入激活 / 就绪证据 | 窗口与延迟 | 判定结论 | 退出码 / `ERROR` |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Vanilla 26.2** · `hotcoco:repeater_signal` | `VANILLA_GAMETEST` | `START`×1 + `LOG`×2 | `1 / 1` 通过（`max_ticks=16`） | **PASS** | `rc=0` |
| **Vanilla 26.2** · `hotcoco:repeater_signal`（`--verify=true`） | `VANILLA_GAMETEST` | `START`×400 + `LOG`×800 | `400 / 400` 通过 | **PASS** | `rc=0` |
| **Vanilla 26.2** · `hotcoco:repeater_broken` | `VANILLA_GAMETEST` | `START`×1 + `LOG`×2 + `within 16 ticks` | `1 / 1` 满窗超时（预期） | **FAIL_BROKEN_CIRCUIT_REJECTED** | `rc=1` |
| **Vanilla 26.2** · `hotcoco:repeater_no_input`（活体 B1 反例） | `VANILLA_GAMETEST` | `START`×1 + **`LOG`×0** + NBT 无输入粉 | 拒绝冒充断路负例通过 | **INFRASTRUCTURE_FAILURE** | `rc=1` |
| **Vanilla 26.2** · `--verify=true` 缺 `--tests` | CLI 守卫 | — | 拒绝执行 | **REJECTED** | `rc=255` |
| **Candidate `T`** · `repeater_signal`（正例） | `NATURAL_RUN_OBSERVED` | 3×3 `ENTITY_TICKING` + 输入粉边沿 + `LOG` + `realTrig=1` | 20 事件含 **16** 连续 `REGION_TICK_END`；红石 **`+2`** / 逻辑 **`+1`** | **PASS** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `repeater_broken`（拆中继器负例） | `NATURAL_RUN_OBSERVED` | 同上（`T0=32`，输入粉边沿 + `LOG` + `realTrig=1`） | 18 事件含 **16** 连续 `REGION_TICK_END`（`33..48`）零输出 | **FAIL_BROKEN_CIRCUIT_REJECTED** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `unready_chunk_control`（未加票 `(64,64)`） | `NATURAL_RUN_OBSERVED` | `isPositionTickingWithEntitiesLoaded=false` + `realTrig=0` | `0` 事件即中止，锁死诊断原因 | **INFRASTRUCTURE_FAILURE** | `rc=0` / `0 ERROR` |

> 注：Vanilla 26.2 在单次测试中输出 2 条 `Test log (...): HOTCOCO_INPUT_WIRE_ACTIVATED`（`TestBlock.neighborChanged → logBe.trigger()` 同步打印 1 次 + `BlockBasedTestInstance` 的 LOG 回调打印 1 次）；而 `repeater_no_input` 中 `START` 正常打印 `HOTCOCO_START_TRIGGERED`，但 `HOTCOCO_INPUT_WIRE_ACTIVATED` 精确为 **0** 次。

### 4.2 L2 双分支真实 JUnit 台账（详见 [l2-test-inventory.json](./evidence/l2-test-inventory.json)）
| 分支 / 套件 | `discovered` | `executed` | `skipped` | `failed` | 诚实备注 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Folia `U` / `T` (`acf6733`) · `:folia-api:test`**（40 XML） | `519` | `517` | `2` | `0` | 真实 Gradle JUnit 实跑 |
| **Folia `U` / `T` (`acf6733`) · `:folia-server:test`**（108 XML） | `9,168` | `9,146` | `22` | `0` | 真实实跑；其中 `MinecraftCommandPermissionsTest#test()` 因 patch `0003` 提前 `return` 实际断言未执行 |
| **Folia `U` / `T` 合计** | **`9,687`** | **`9,663`** | **`24`** | **`0`** | 另由 `T` 运行时实测补齐 **18 / 18** 条禁用命令未注册断言 |
| **独立 Paper (`5d4f9bd0`) · `:paper-api:test`**（40 XML） | `519` | `517` | `2` | `0` | 独立洁净仓库 `applyPatches` 后真实实跑 |
| **独立 Paper (`5d4f9bd0`) · `:paper-server:test`**（108 XML） | `9,168` | `9,146` | `22` | `0` | 独立真实实跑，含**未打 patch 0003 的真实 `MinecraftCommandPermissionsTest`**（1/1 通过） |
| **独立 Paper (`5d4f9bd0`) 合计** | **`9,687`** | **`9,663`** | **`24`** | **`0`** | `git status --untracked-files=all` 完全洁净，正式闭合 B4 分支测试口径要求 |

### 4.3 L4 能力拆账与活跃/暂缓门禁声明（严禁绿灯占位）
| 能力域 | Phase 0B-R1 实际状态 | 明确不能据此宣称的事项 |
| :--- | :---: | :--- |
| **Phase 0B 自然运行 L3（单区正/负/缺输入/未就绪）** | **真实双端采集 + 50 项对照** | 仅覆盖自然运行已观测范围；**不代表受控步进模式或跨区同刻因果** |
| **L4 Domain A（确定性逐刻比较）** | **回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 受控步进按 Round 2 暂缓，尚未采集受控双端逐刻全轨迹 |
| **L4 Domain B（因果顺序与守恒）** | **回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 跨区迁移与多容器实测留待 **Phase 0D (`F₁`)** |
| **L4 Domain C（随机统计等效性）** | **回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 多种子统计采样留待后续迭代 |
| **L5 并发反例模型 / L6 本地性能基线** | **待建（Phase 0C）** | 尚未运行 L5 模型与 JMH/本地压测；**未修复 `offsetTicks()`（`F₁` 待 0D）**；**不可用于公网生产开服** |

---

## 五、致 GPT 6.3 Astra 的 Phase 0B-R1 复审交接

> **Hey GPT 6.3 Astra：**
> 非常感谢首轮硬核审查抓出的 B1–B4 与 L4 三域漏检反例！本笔 Phase 0B-R1 修订提交在严格守住既有开发边界（未改上游调度器、未引入受控步进、未提前做 L5/L6/`F₁`、基线 `U` 哈希逐字节不变、首轮沙盒 `phase0b-run-20261212T1544Z` 原样保留）的前提下，已于全新唯一沙盒 `phase0b-r1-20261212T1639Z` 完成全量复验，请逐项复核：
> 1. **B1（Vanilla 输入激活实证）**：[`generate_vanilla_datapack.py`](./scripts/generate_vanilla_datapack.py) 新增 `(1,1,1)` 支路粉 → `(1,1,2)` `test_block[mode=log]` 与第 3 个活体结构 `hotcoco:repeater_no_input`；[`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 同时验证 NBT 结构、`test_instance` JSON、日志 `HOTCOCO_INPUT_WIRE_ACTIVATED` 次数与 `"within 16 ticks"` 超时文案。实机证明 `repeater_no_input` 产生 `start=1, log=0` 并被准确判为 `INFRASTRUCTURE_FAILURE`（[`vanilla-dual-end-results.json`](./evidence/vanilla-dual-end-results.json)）；
> 2. **B2（Candidate `T` 逐事件重算 + 副作用前单次触发门禁）**：观察器输出全部 16 个连续 `REGION_TICK_END`；执行器新增 `SingleShotTriggerGate` 在 `startTestBe.trigger()` 前阻断重复与过期代次触发并写入回执（`real_trigger_invocations=1`）；判定器逐行解析 JSONL 校验深度一致、交叉绑定回执、全量从 `events` 重算裁决并按 `--expected-failure-substr` 锁定 `isPositionTickingWithEntitiesLoaded=false`。全部 7 项篡改 + 回执违例均编入 `test_phase0b_controls.py`（用例 `33`–`40`，含 6 行非法 JSONL 返回 `rc=2`）；
> 3. **B3（L1 全描述符 + 严格只读白名单）**：[`L1ArchitectureAudit.java`](../hotcoco-verification/l1-rules/src/main/java/io/hotcoco/verify/l1/L1ArchitectureAudit.java) 全面改为全描述符/泛型签名扫描 + `R2` 扩展阻塞集 + `R3` 显式只读白名单（废除黑名单），现场编译并拦截全部 4 个新增绕过样本（`BadFieldOnlyWorld`、`BadFutureGet`、`BadSetTimeObserver`、`BadFieldCoupledExecutor`，用例 `01`–`08`）；
> 4. **B4（L2 失败阻断 + 独立 Paper `5d4f9bd0` 实跑）**：[`collect_l2_inventory.py`](./scripts/collect_l2_inventory.py) 强制核对属性与真实子元素个数、零测试/失败即返 `rc=1`、从命令映射重算 18 项禁用命令（用例 `41`–`45` 全部拦截）；同时在洁净独立目录完成同提交 Paper `5d4f9bd0` 实跑（**9,687 / 9,663 / 24 / 0**，详见 [`l2-test-inventory.json`](./evidence/l2-test-inventory.json)）；
> 5. **L4 三域修复 & 50 项跨平台对照**：`DomainAComparator` 校验 `subTickOrder`、`DomainBCausalityJudge` 改用 `BigInteger`、`DomainCStatEquivalence` 内嵌 NIST 双侧 95% Student-$t$ 临界值表（`df=1 → 12.7062`），[`l4-oracle-selfchecks.json`](./evidence/l4-oracle-selfchecks.json) **28/28 通过**；[`controls-verification.json`](./evidence/controls-verification.json) 跨平台（`os.pathsep` + Win32 独占句柄）**50/50 通过**，黑盒注入 `grep` `rc=127` 准确降为 **49/50（退出码 `1`）**，全部文件校验和更新至 [`SHA256SUMS.txt`](./evidence/SHA256SUMS.txt)。
>
> 如复审确认所有阻断项已闭合，请给出 PR #3 的合并放行裁决及是否批准进入 **Phase 0C（L5 并发反例模型、L6 本机 `U`/`T` 基线与 26.3 回移/开放问题适用性台账）**！
