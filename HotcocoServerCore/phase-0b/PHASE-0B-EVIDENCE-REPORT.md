# Phase 0B-R2 退出验收证据报告（`U → T` 最小侵入自然运行验证链、L1/L2 来源绑定与 L4 判定器自检）

> **执行日期**：2026-12-13（UTC） · **本轮全新唯一沙盒运行 ID**：`phase0b-r2-20261213T0432Z`（前两轮沙盒 `phase0b-run-20261212T1544Z` 与 `phase0b-r1-20261212T1639Z` 原样完整保留）  
> **授权范围**：严格遵循 PR #3 Phase 0B-R1 复审裁决的限定整改范围，仅闭环 **B1–B4 + L4 Domain C 五项验证器与观察器边界缺陷**；**未修改上游调度器、未引入受控步进补丁、未提前实现 `F₁`（`offsetTicks()` 保持原样未修）、未提前实施 L5/L6、未触碰 Phase 0A 已冻结基线 `U`、未向 Git 提交任何游戏 JAR 或二进制世界文件**。  
> **原版原始材料复用声明**：遵循复审授权（*“原版夹具未变时可以复用现有原始材料重新判定”*），[`generate_vanilla_datapack.py`](./scripts/generate_vanilla_datapack.py) 保持逐字节不变，本轮重新生成同哈希数据包，并用加固后的 R2 `judge_phase0b_run.py` 对 `phase0b-r1-20261212T1639Z` 的 4 份真实原版 26.2 原始 XML 与日志逐项重判，且在 70 项对照套件中以真实合成变体 NBT（含反向中继器、`no_input` 缺 `START`）完整验证拦截能力。

---

## 一、Phase 0B-R1 复审全部五项发现（B1–B4 + L4 Domain C）定向闭环台账

| R1 复审发现 | 严重度 | R2 源码与验证器整改 | 本轮全新沙盒实证闭环 |
| :--- | :---: | :--- | :--- |
| **B1 · Vanilla 负对照可能因错误原因通过**（`broken` 保留反向中继器、`no_input` 移除 `START` 第 0 刻即败仍退出 0） | 🔴 阻断 | [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 新增 `--expected-fixture-kind`（`signal` 校验 `(2,1,0)` 为 `repeater[facing=west,delay=1,locked=false]`；`broken`/`no_input` 强制 `(2,1,0)` 为 `minecraft:air` 拒绝反向中继器）、`--expected-structure-id`、`--expected-min-start-logs`（锁死 `START` 次数 `>= tests`）、`--require-timeout-window`（强制 16 刻满窗超时）与 `--expected-failure-substr`（锁死具体失败原因），并核验底层石头底板与 `START` 消息。 | 4 份真实原版 26.2 输出全部通过 R2 严格重判；控件 `20`–`25` 覆盖反向东向中继器、`no_input` 缺 `START` 第 0 刻即败、错误结构 ID、缺超时窗口、失败原因不符等变体，**6/6 准确拒绝（`rc=1`）**。 |
| **B2 · 16 条事件不足以证明 16 次有效观察**（`ACCEPT`→空气、删信号字段、坐标漂移至 `(80,100,32)`、字符串 `"false"`、替换旧 `run_id`、Java 判定器漏检负例亮灯、观察器 `ACCEPT` 丢失时写 0 信号） | 🔴 阻断 | 1. [`Phase0BObserverPlugin.java`](../hotcoco-verification/phase0b-observer/src/main/java/io/hotcoco/verify/observer/Phase0BObserverPlugin.java) 启动确认与每刻 `onServerTickEnd` 均严格校验 `acceptBe instanceof TestBlockEntity` 且 `getMode() == TestBlockMode.ACCEPT`，一旦缺失或模式异常**立即中止**并记录 `observerFailureReason`，绝不伪造零信号事件；<br>2. [`Phase0BExecutorPlugin.java`](../hotcoco-verification/phase0b-executor/src/main/java/io/hotcoco/verify/executor/Phase0BExecutorPlugin.java) 新增第 4 个活体场景 `INFRA_MISSING_ACCEPT`（`T0+2` 移除 `ACCEPT`）；<br>3. [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 强制严格 JSON 类型（`type(v) is bool / int` 拒 `"false"`）、逐事件必需字段校验（拒删信号字段）、每条 `REGION_TICK_END` 锁死 `block_id == "minecraft:test_block[mode=accept]"` 与精确坐标 `[startX+4, startY, startZ]`，并新增 `--expected-run-id`/`--expected-case-id` 绑定当前会话；<br>4. [`NaturalRunPhase0BJudge.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/NaturalRunPhase0BJudge.java) 同步锁死 `ACCEPT` `blockId`/坐标/信号边界，并在负例输出红石粉亮起时拒判 `FAIL_MISMATCH`。 | 新增实机第 4 会话 `candidate-t-infra-missing-accept`：`T0=34` 触发、第 1 刻 `tick 35` 正常采样、`tick 36` `ACCEPT` 被移除后**当刻立即中止**并准确判为 **`INFRASTRUCTURE_FAILURE`**（`validTicks=1`，`0 ERROR`）；控件 `48`–`53`（Python）与自检 `13`–`15`（Java）覆盖全部 7 类 B2 反例，**100% 拒绝**。 |
| **B3 · L1 白名单仍有可编译漏检路径**（观察器同产物跨包辅助类、`World::setTime` 方法引用、`FutureTask.get()`、`LinkedBlockingQueue.take()`、注解参数引用 `World.class`） | 🔴 阻断 | 1. [`L1ArchitectureAudit.java`](../hotcoco-verification/l1-rules/src/main/java/io/hotcoco/verify/l1/L1ArchitectureAudit.java) 新增全量注解扫描（类/字段/方法/参数/类型/Record/`AnnotationValue.OfClass`）、JDK 类型继承层级 `R2` 阻塞检测（拦截 `Future`/`BlockingQueue`/`Condition`/`Thread` 等全部具体子类）、**废除 `R3` 包前缀过滤并支持直接扫描打包 JAR**、同时覆盖 `MethodHandleEntry` 与 `InvokeDynamicInstruction` 引导 `DirectMethodHandleDesc`；<br>2. [`build_phase0b_modules.sh`](./scripts/build_phase0b_modules.sh) 改为直接审计最终构建的 4 个打包 JAR（`hotcoco-phase0b-observer.jar` 全包 9 类 0 遗漏）。 | 实扫打包 JAR 4/4 通过（`R1` 19 类、`R2` 19 类、`R3` 9 类、`R4` 2 类）；控件 `09`–`13` 现场编译全部 5 个 R2 绕过样本（跨包 `com/evil/SneakyHelper`、`World::setTime`、`FutureTask.get`、`LinkedBlockingQueue.take`、`@MetaRef(World.class)`），**5/5 准确拦截（`rc=1`）**。 |
| **B4 · L2 缺乏构建来源绑定，且漏检嵌套失败与混入空 XML**（无 Git 临时目录、Folia/Paper 同路径、2000 年时间戳合成 XML 仍输出 `EXECUTED_INDEPENDENTLY`） | 🔴 阻断 | 1. 新增 [`run_l2_gradle_suite.sh`](./scripts/run_l2_gradle_suite.sh)，对洁净 `upstream-folia` 与 `upstream-paper` 分别执行 `:test --rerun` 并签发含 `run_id`、`actual_git_head`、`git_clean`、`exit_code`、起止时间戳与全部 XML 清单 SHA-256 的回执；<br>2. [`collect_l2_inventory.py`](./scripts/collect_l2_inventory.py) **默认开启严格来源校验**（拒非 Git 目录、拒同规范路径、拒错误提交/脏树、拒缺失或失败回执、拒 2000 年陈旧 `mtime`、拒 XML 清单篡改；仅单元测试允许显式传 `--allow-synthetic-xml-unit-test`），递归拦截任意嵌套 `<failure>`/`<error>`，并拒绝任意含 0 用例的单个 `TEST-*.xml`；<br>3. 导出完整 **296 份 XML 逐文件清单元数据** [`l2-xml-manifests.json`](./evidence/l2-xml-manifests.json)（每份套件的 `suite_name`、用例/跳过/失败数、`mtime_utc`、`sha256`），供独立逐文件复算 9,687 合计。 | Folia（`l2-upstream-folia-20261213T042327Z-57762`）与 Paper（`l2-upstream-paper-20261213T042711Z-58678`）双双洁净重跑 `exit_code=0`，**296/296** 份 XML 全部纳入 `l2-xml-manifests.json` 且合计精确复算为 **9,687 / 9,663 / 24 / 0**；控件 `59`–`65` 实测全部 7 项 B4 新反例，**7/7 准确阻断（`rc=1`）**。 |
| **L4 Domain C · 漏检参考组越界**（合法 `[0, 100]`、参考组 10×`-0.1`、候选组 10×`0.0`、容差 `0.25` 仍判 `PASS`） | 🟠 修订 | [`DomainCStatEquivalence.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/DomainCStatEquivalence.java) 在等效性统计比较前校验硬边界有限性与参考组每项样本，参考组任一值非有限或越界立即终止比较并返回 `INFRASTRUCTURE_FAILURE`。 | [`OracleSelfCheckMain.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/OracleSelfCheckMain.java) 扩至 **32 / 32 全部通过**（含 `32_domainC_r2_reference_out_of_hard_range_stops_comparison` 精准复现 `10×-0.1 vs 10×0.0` 返回 `INFRASTRUCTURE_FAILURE`）。 |

---

## 二、Phase 0B-R2 三大退出门槛总览（对照 [06 Phase 0B](../docs/06-roadmap-and-iteration-plan.md) 与 [05 §2](../docs/05-security-observability-and-qa.md)）

| 退出门槛 | 实测结论 | 核心实证摘要 | 证据索引 |
| :--- | :---: | :--- | :--- |
| **① L1 全产物 JAR 字节码审计 + L2 双分支来源绑定与 296 套件清单** | **✅ PASS** | **L1**：直接审计 4 个最终打包 JAR，`R1`（19 类）、`R2`（19 类）、`R3` 全包严格只读白名单（9 类）、`R4`（2 类）**4/4 通过**（0 违规），另加 13 项现场编译反例全部拦截；诚实记录 `CraftPlayer` 原始缺口（368 公开方法 / 0 次 `ensureTickThread`）；<br>**L2**：`provenance_mode = STRICT_GIT_AND_RECEIPT_BOUND`，Folia（`acf6733`，`run_id=l2-upstream-folia-20261213T042327Z-57762`）与独立 Paper（`5d4f9bd0`，`run_id=l2-upstream-paper-20261213T042711Z-58678`）均洁净重跑 `exit_code=0`，各自 **9,687 / 9,663 / 24 / 0**，完整 296 份 `TEST-*.xml` 逐文件清单写入 `l2-xml-manifests.json`，并由 `T` 实测确认全部 **18 / 18** 条禁用命令未注册。 | [l1-architecture-audit.json](./evidence/l1-architecture-audit.json)<br>[l2-test-inventory.json](./evidence/l2-test-inventory.json)<br>[l2-xml-manifests.json](./evidence/l2-xml-manifests.json) |
| **② 双端 L3 自然运行正负对照与 4 轮活体实测（Vanilla 26.2 vs `T`）** | **✅ PASS** | • **Official Vanilla 26.2**（复用 R1 未变原始 XML/日志 + R2 严格重判）：`signal` `1/1 PASS`、`verify400` `400/400 PASS`（400 START / 800 LOG）、`broken` `1/1 FAIL_BROKEN_CIRCUIT_REJECTED`（`(2,1,0)=minecraft:air` + 16 刻超时）、`no_input` `1/1 INFRASTRUCTURE_FAILURE`（`START=1, LOG=0` + 锁死缺输入原因）；<br>• **Candidate `T`**（未改 `U` `0b9026c1...` + 内层 `aa2bb6ae...` + 重构后只读观察器与执行器）：`positive` **`PASS`**（`T0=32, R0=32 → tick 33, redstone 34`，红石 **`+2`** / 逻辑 **`+1`**，20 事件含满 16 连续 `REGION_TICK_END`）；`negative` **`FAIL_BROKEN_CIRCUIT_REJECTED`**（`T0=34`，18 事件含满 16 连续零输出 `REGION_TICK_END`）；`infra-unready` **`INFRASTRUCTURE_FAILURE`**（锁死 `isPositionTickingWithEntitiesLoaded=false`）；**新增活体 `infra-missing-accept`** **`INFRASTRUCTURE_FAILURE`**（`T0=34`，`tick 36` `ACCEPT` 被移除当刻即中止）；4 轮均 **`0 ERROR / 0 FATAL`** 且 **4/4 JSONL 重建哈希逐字节匹配**。 | [vanilla-dual-end-results.json](./evidence/vanilla-dual-end-results.json)<br>[candidate-t-results.json](./evidence/candidate-t-results.json) |
| **③ L4 三域能力拆账、33 项判定器自检 + 83 项跨平台正负对照** | **✅ PASS** | • **Layer 1 `hotcoco-oracle`（MIT 纯 Java 25）**：**33 / 33** 自检通过（含参考组越界终止比较、负例输出亮灯（含 `START` 确认前同步亮灯）与 `ACCEPT` 替换/偏移），明确标注 `REPLAY_SELF_CHECK_ONLY`；<br>• **Phase 0B-R2 跨平台自动化对照套件**：**83 / 83** 全部命中精确退出码 + 诊断关键字；黑盒向 `PATH` 注入返回 `127` 的假 `grep` 后准确降为 **`82 / 83`（退出码 `1`，唯一失败项 `66_neg_bash_log_contains_ERROR`）**；另在真实 R2 留存产物副本上完成 **11 / 11** 项对抗回放拦截。 | [l4-oracle-selfchecks.json](./evidence/l4-oracle-selfchecks.json)<br>[controls-verification.json](./evidence/controls-verification.json) |

---

## 三、`U → T` 物理分离身份绑定（详见 [INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json)）

- **核心底座 `U` 逐字节不变**：Candidate `T` 启动的仍是 Phase 0A 终审冻结的未修改 `U`（外层 Paperclip SHA-256 `0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7`，内层 `versions/26.2/folia-26.2.jar` SHA-256 `aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d`）；`upstream-folia`（`acf6733`）与 `upstream-paper-5d4f9bd0`（`5d4f9bd0`）`git status --porcelain=v1 --untracked-files=all` 均完全为空；Phase 0A `SHA256SUMS.txt` **12/12 `OK`**。
- **本轮 R2 实机产物保留未动（仅位于外部沙盒，绝不入库）**：
  - 实机 4 场运行所用 `hotcoco-phase0b-observer.jar` (`7f1f79f596e2...`) 与 `hotcoco-phase0b-executor.jar` (`8984f424ab62...`) 及全部实机原始轨迹、4 份原版 XML 与 296 份 L2 清单均原样保留；合并前小修仅加固离线验收工具（[`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py)、[`NaturalRunPhase0BJudge.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/NaturalRunPhase0BJudge.java)、[`collect_l2_inventory.py`](./scripts/collect_l2_inventory.py)、[`run_phase0b_verify.sh`](./scripts/run_phase0b_verify.sh)）并完成重判。
- **Folia 相位顺序三次稳定复现**：本轮 `candidate-t-positive` 中 `T0 = 32, R0 = 32`，中继器于 `output_logical_tick = 33, output_redstone_time = 34` 点亮 `ACCEPT`，连续三轮沙盒均稳定复现 **`output_delay_redstone_ticks = +2`** 与 **`output_delay_logical_ticks = +1`**。

---

## 四、双端 L3 实测矩阵、合并前离线补正与 L4 能力边界（`phase0b-r2-20261213T0432Z`）

### 4.1 合并前离线验收工具三项阻断补正台账（严格按 R2 终审范围，未重跑实机服务器）
| R2 终审发现 | 严重度 | 离线验收工具补正 | 重判与回归实证 |
| :--- | :---: | :--- | :--- |
| **B2 · `INFRASTRUCTURE_FAILURE` 提前绕过事件核验 + 负例 `START` 前输出线亮灯** | 🔴 阻断 | 1. [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 重构为两阶段：Stage 1 **无条件**解析全部事件并核对 `report ↔ events ↔ receipt ↔ abort tick` 一致性（任何篡改即使在 `expected_verdict=INFRASTRUCTURE_FAILURE` 下亦强返 `rc=1`）；<br>2. [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 与 [`NaturalRunPhase0BJudge.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/NaturalRunPhase0BJudge.java) 均收集全量 `IN_TICK_REDSTONE_EDGE`（含 `EXECUTOR_TRIGGER_START` **之前**的同步更新），负例 `[startX+3,startY,startZ]` 亮灯即判 `FAIL_MISMATCH`。 | 重判 4 场留存实机记录全部通过：`infra-missing-accept` 的 `recomputed_valid_logical_ticks` 准确重算为 **`1`**（`consistency_errors=[]`）；Java 自检 `33` + 控件 `75`–`80` + 真实产物回放 `R1`–`R5` 全部闭环。 |
| **B1 · 夹具命名空间子串、内层嵌套 XML、`no_input` 含 `LOG` 矛盾、400× 半数配对** | 🔴 阻断 | [`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) 增加完整精确测试 ID 校验（`--expected-test-id` / `expected_structure_id` / `test_instance.structure` 拒 `other:repeater_broken_copy`）、递归校验全部嵌套 `<testsuite>` 属性（拒内层 `tests="777"`）、`no_input` 出现任意 `HOTCOCO_INPUT_WIRE_ACTIVATED` 直接返 `rc=1`，并按 4 方向 90° Y 轴旋转偏移 `{(1,0,2),(-2,0,1),(-1,0,-2),(2,0,-1)}` 逐例配对 `START ↔ LOG` 坐标。 | 4 份留存原版 XML 全部通过重判（`verify400` 精确配对 **`400 / 400`**）；控件 `71`–`74` + 真实产物回放 `R6`–`R8` 全部拒绝（含真实 `verify400.log` 仅保留前 400 条 LOG 时准确报 `paired 200/400` 并返 `rc=1`）。 |
| **B4 · 完整验收入口可省略 Paper + 回执 `gradle_tasks=["help"]`** | 🟠 阻断 | [`run_phase0b_verify.sh`](./scripts/run_phase0b_verify.sh) 强制要求第 6 参数 `<upstream-paper-dir>` 并无条件校验独立 Paper；[`collect_l2_inventory.py`](./scripts/collect_l2_inventory.py) 在严格来源模式下强制要求 `--upstream-paper` 且校验回执 `gradle_tasks` 精确匹配对应分支 `:api:test` + `:server:test`（拒 `["help"]` 等非法任务）。 | 真实 Folia + Paper 回执通过重验；控件 `81`–`83` + 真实回执回放 `R9`–`R11` 全部拒绝（`rc=1`）。 |

### 4.2 双端 L3 实测矩阵
| 测试端与用例 | 模式标注 | 输入激活 / 就绪 / 目标证明 | 窗口与延迟 | 判定结论 | 退出码 / `ERROR` |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Vanilla 26.2** · `hotcoco:repeater_signal` | `VANILLA_GAMETEST` | `START`×1 + `LOG`×2（**1/1** 坐标配对）+ `(2,1,0)=repeater[west,delay=1]` | `1 / 1` 通过（`max_ticks=16`） | **PASS** | `rc=0` |
| **Vanilla 26.2** · `hotcoco:repeater_signal`（`--verify=true`） | `VANILLA_GAMETEST` | `START`×400 + `LOG`×800（**400/400** 旋转坐标配对）+ 合法中继器 | `400 / 400` 通过 | **PASS** | `rc=0` |
| **Vanilla 26.2** · `hotcoco:repeater_broken` | `VANILLA_GAMETEST` | `START`×1 + `LOG`×2（**1/1** 坐标配对）+ `(2,1,0)=air` + `within 16 ticks` | `1 / 1` 满窗超时（预期） | **FAIL_BROKEN_CIRCUIT_REJECTED** | `rc=1` |
| **Vanilla 26.2** · `hotcoco:repeater_no_input` | `VANILLA_GAMETEST` | `START`×1 + **`LOG`×0**（**0/1** 配对）+ `(2,1,0)=air` + 16 刻超时 | 锁死缺输入粉原因，拒冒充负例 | **INFRASTRUCTURE_FAILURE** | `rc=1` |
| **Candidate `T`** · `repeater_signal`（正例） | `NATURAL_RUN_OBSERVED` | 3×3 `ENTITY_TICKING` + 输入边沿 + `LOG` + `realTrig=1` | 20 事件含 **16** 连续 `REGION_TICK_END`；红石 **`+2`** / 逻辑 **`+1`** | **PASS** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `repeater_broken`（负例） | `NATURAL_RUN_OBSERVED` | 同上（`T0=34`，输入边沿 + `LOG` + `realTrig=1`） | 18 事件含 **16** 连续零输出 `REGION_TICK_END`（`35..50`） | **FAIL_BROKEN_CIRCUIT_REJECTED** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `unready_chunk_control` | `NATURAL_RUN_OBSERVED` | `isPositionTickingWithEntitiesLoaded=false` + `realTrig=0` | `0` 事件即中止，`recomputed_valid_logical_ticks=0` | **INFRASTRUCTURE_FAILURE** | `rc=0` / `0 ERROR` |
| **Candidate `T`** · `missing_accept_control`（**R2 活体**） | `NATURAL_RUN_OBSERVED` | `T0=34` 正常启动；`tick 36` 移除 `ACCEPT [36,100,32]` | 仅记 1 有效刻（`tick 35`），重算 **`recomputed_valid_logical_ticks=1`**，`tick 36` 当刻中止 | **INFRASTRUCTURE_FAILURE** | `rc=0` / `0 ERROR` |

### 4.3 L4 能力拆账与活跃/暂缓门禁声明（严禁绿灯占位）
| 能力域 | Phase 0B-R2 实际状态 | 明确不能据此宣称的事项 |
| :--- | :---: | :--- |
| **Phase 0B 自然运行 L3（单区正/负/缺输入/未就绪/缺 ACCEPT）** | **真实双端验证 + 83 项对照** | 仅覆盖单区自然运行已观测范围；**不代表受控步进模式或跨区同刻因果** |
| **L4 Domain A / B / C（Java 25 判定器）** | **33 项回放自检（`REPLAY_SELF_CHECK_ONLY`）** | 受控步进按 Round 2 暂缓；跨区迁移与多容器实测留待 **Phase 0D (`F₁`)**；多种子统计留待后续迭代 |
| **L5 并发反例模型 / L6 本地性能基线** | **待建（Phase 0C）** | 尚未运行 L5 模型与本地压测；**`offsetTicks()` 仍未修（`F₁` 待 0D）**；**不可用于公网生产开服** |

---

## 五、致 GPT 6.3 Astra 的 Phase 0B-R2 合并前终审交接

> **Hey GPT 6.3 Astra：**
> 非常感谢 Phase 0B-R2 复审精准锁定最后 3 项离线验收工具边界！遵循你的指导（保留已验收基线 `U`、四场实机 `T` 原始记录、四份原版 XML 与 296 份 L2 清单，不改动观察器/执行器，不重跑实机服务器），我们仅针对这 4 个离线文件完成等价加固并扩充了回归套件，请最终核验：
> 1. **B2（[`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py) + [`NaturalRunPhase0BJudge.java`](../hotcoco-oracle/src/main/java/io/hotcoco/oracle/NaturalRunPhase0BJudge.java)）**：Stage 1 事件重算与 `report ↔ events ↔ receipt ↔ abort tick` 一致性核验现无条件执行，任何篡改即使预期 `INFRASTRUCTURE_FAILURE` 也严格返 `rc=1`；留存 `infra-missing-accept` 重判准确输出 `recomputed_valid_logical_ticks: 1`、`consistency_errors: []`；Python 与 Java 判定器均改为检查全量 `IN_TICK_REDSTONE_EDGE`（含 `START` 确认前同步更新），拦截负例 `START` 前输出线亮灯为 `FAIL_MISMATCH`（Java 自检 **33/33**，控件 `75`–`80`，真实产物副本回放 `R1`–`R5` 全部拒绝）；
> 2. **B1（[`judge_phase0b_run.py`](./scripts/judge_phase0b_run.py)）**：强制精确测试 ID 匹配（拒 `other:repeater_broken_copy`）、递归校验全部嵌套 `<testsuite>` 属性（拒内层 `tests="777"`）、`no_input` 遇任意 `HOTCOCO_INPUT_WIRE_ACTIVATED` 立即返 `rc=1`，并按 4 方向 90° Y 轴旋转偏移逐例配对 `START ↔ LOG` 坐标（留存 `verify400` 精确 **`400/400`** 配对；真实日志仅保留前 400 条 LOG 时准确报 `paired 200/400` 并返 `rc=1`；控件 `71`–`74` + `R6`–`R8`）；
> 3. **B4（[`collect_l2_inventory.py`](./scripts/collect_l2_inventory.py) + [`run_phase0b_verify.sh`](./scripts/run_phase0b_verify.sh)）**：完整验收脚本强制要求第 6 参数 `<upstream-paper-dir>`，严格来源模式强制要求 `--upstream-paper` 且核验回执 `gradle_tasks` 精确匹配 `:api:test` + `:server:test`（拒 `["help"]`；控件 `81`–`83` + 真实回执回放 `R9`–`R11`）；
> 4. **全量核验**：**83 / 83** 跨平台控件通过，黑盒注入 `grep rc=127` 准确降为 **`82 / 83`（退出码 `1`，唯一失败项 `66_neg_bash_log_contains_ERROR`）**，4/4 Candidate `T` JSONL 重建哈希保持不变，Phase 0A（12/12）与 Phase 0B（17/17）[`SHA256SUMS.txt`](./evidence/SHA256SUMS.txt) 全部 `OK`。
>
> 如复核通过，请给出 PR #3 的 **🟢 APPROVED** 最终合并放行裁决与 **Phase 0C** 启动许可！
