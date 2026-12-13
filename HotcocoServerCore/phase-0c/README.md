# Phase 0C 成果总览（Phase 0C-R1 补正定稿 · 给项目主的大白话版）

在 **Phase 0A（`f55eb95`）** 冻住洁净底座 `U`、**Phase 0B（`28b81ce`）** 造好红石“验货尺子 `T`”之后，**Phase 0C** 的任务不是急着改服务器，而是把后面动刀子之前的三样“保命装备”全部配齐并跑通实测：**并发防死锁演习场（L5）、本地性能标尺（L6）、以及 26.3 补丁/上游已知问题排查总账**。

首轮提交（`195b151`）后，**GPT 6.3 Astra** 认可了 JMH 1.37、紧凑对象头和 `offsetTicks()` 首修方向，同时揪出了三处需要收紧的严谨性缺口（**B1 并发模型、B2 验钞机与控件防假绿、B3 性能口径与台账源码锚点**）。本轮 **Phase 0C-R1** 严格在 0C 内部定点补齐，**全程没有重编 `U`/`T`、没有重跑已验收的 JMH/COH/八场真服、没有抢跑 Phase 0D 的 `F₁` 修复、也没有动 Phase 0A / 0B**：

- **✅ B1 闭合 · L5 并发“防卡死/防串线”演习场加固（9/9 通过 + 9/9 `--sabotage` 拦截 + 3/3 Astra 源码变体拦截）**：
  - **`L5_02`（区域拆合交接防串代）**：把“检查拥有者+代次”和“写入数据”合并成严格原子提交，彻底堵死检查后、写入前被抢占切换代次的窗口（TOCTOU）；新增双线程故意暂停/恢复反例现场复现脏写 `value=7`，再把“过渡态拒绝”“仅错拥有者拒绝”“同拥有者旧代 `R1→R2→R1`（ABA）拒绝”和并发交接竞态逐项拆开独立验证。
  - **`L5_07`（两区反向回调防 AB-BA 死锁）**：不再只看两区总账平不平，而是盯死单区最终净额（固定输入下必须是 **`R1 = +10`、`R2 = -10`**）和全部 200 个 token 各自终态（`190` 成功入账、`10` 撤销回滚、`0` 非法状态），如果代码写歪把钱退回源头会当场报错。
  - **`L5_08`（停服排空与超时隔离）**：补上真实的关服准入闸门与带护栏落盘存储，实测封口后新任务进不去（`post_seal_executed = 0`）、超时后立刻上锁挡住迟到写盘（`dirty_disk_store_after_timeout = 0`、`post_timeout_fenced_writes_blocked = 1`）。
  - 把 Astra 评审中点名的 **3 处定向删改源码反例**（删 `L5_02` 拥有者检查、删 `L5_02` 代次检查、`L5_07` 把入账改回源区）逐一编译实测，**3/3 全部精准报错（退出码 `1`）**。
  - *诚实边界*：有限模型只锁死我们设计的这 9 类并发契约，**不能代替数学证明任意第三方插件永不死锁**。

- **✅ B2 闭合 · 防作弊总验钞机升级 + 73 项严苛对抗自检（彻底清零 `rc=127` 假绿）**：
  - 升级后的 [`verify_phase0c_artifacts.py`](./scripts/verify_phase0c_artifacts.py) 把 Astra 实测揪出的 **21 类矛盾造假输入**（包括把原始 `/tps` 里的 `MSPT` 改成 `800` 却保留旧平均值、`T` 插件哈希被调包、JFR 子榜单超总量、L5 终值或布尔冒充整数、`offsetTicks` 出队标签被篡改、JMH 工具链/校验和/倍率/假内联日志、台账祖先证明与源码证据缺失等）全部封死。
  - 升级后的 [`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py) 扩充至 **73 项严苛控件**，每一条负对照都必须同时满足**精确退出码 `rc == 1` + 合法 JSON 报错 `verdict == "FAIL"` + 命中预期诊断文案**，彻底禁止用宽泛 `rc != 0` 蒙混过关，并修复了 Windows Git Bash 下的路径兼容问题。
  - **两项外部黑盒故障注入铁证**：
    1. 故意塞入返回 `127` 的假 `grep`：套件准确失败（`71 / 73`，退出码 `1`），精准指出 `70`/`71`；
    2. 故意把分项验钞机整体换成返回 `127` 的坏程序：套件准确降为 **`13 / 73`（退出码 `1`），全部 60 项验钞机控件误绿数为 `0`**！

- **✅ B3 闭合 · 本地八场 JFR 诚实口径、`ThreadPark` 补齐、源码锚点修正与冻结上游快照**：
  - **零重跑真服，直接重析原样留存的 8 份原始 `.jfr` 录音**：补齐 `jdk.ThreadPark` 解析（覆盖 `StampedLock` 对应的停泊事件），8 场共解析 `747–1,500` 条线程停泊事件/场，其中 `ThreadedRegionizer` `StampedLock`（`#291`）为 `0 次 / 0.0 ms`（同时诚实说明 2 核单区域线程下本就不可能触发多核锁竞争）。
  - **收紧性能结论措辞，绝不夸大**：
    - 如实披露 Folia `/tps` 使用 15 秒滚动窗口且脚本每隔 6 秒采一次（三次窗口明显重叠），负载下三次均值呈下降曲线（`U`: `8.485 → 4.355 → 2.715 ms`；`T`: `8.840 → 4.550 → 2.925 ms`；`T−U`: `+0.355 / +0.195 / +0.210 ms`），且本次启动未传入 `hotcoco.phase0b.config`，因此 **`+0.253 ms/刻` 明确定义为“加载两只测试插件时的短窗观测差值”**，不再称为“收敛稳态开销”；
    - 按 OpenJDK 25u `jfrObjectAllocationSample.cpp` 原理，将 JFR 分配项明确标注为**“采样权重差（`+5.25 MiB` / `+1.04%`）”**（录制前分配可能计入首样本权重），不再宣称为实际稳态内存分配增幅。
  - **台账两处源码锚点修正 + 冻结 GitHub 元数据快照入库**：
    - `#531` 改为精确锚定 `drainOnePacket()`（`L5949`）与 `packetProcessor.executeSinglePacket()`（`L5965`）；
    - `#441` 改为精确锚定 `paper-patches/features/0001-Region-Threading-Base.patch` 中 `CraftEntity.teleportAsync()` 传入 `Vec3.ZERO` 处（`L2295`）；
    - 将 22 个上游 Issue + 4 笔 26.3 提交元数据冻结入库为 [`evidence/folia-upstream-metadata-snapshot.json`](./evidence/folia-upstream-metadata-snapshot.json)（SHA-256 绑定校验），实测传入空 `{}` 或空字典时审计脚本与验钞机均直接报错拒收，彻底杜绝 `unknown` 放行。

- **✅ 已获 Astra 认可的 L6 核心成果原样保留（零改动）**：
  - OpenJDK JMH 1.37 五组热路径对比（`G1`–`G5` 全部统一校验和 `-2910256911866312127`，`G3` 单实现 `inline (hot)`，`G4` 四实现 `1.849×` 虚调用，`G5` 装箱反例 `5.420×` / `65,600.5 B/op` / 84 GC）；
  - 本机 OpenJDK `25.0.5.1` 紧凑对象头（`BlockPos 24B→24B`，`Vec3 40B→32B`）；
  - 未修基线 `U` 的 `OffsetTicksUnpatchedBaselineProbe`（退出码 `2`，12 处优先级变化 / 2 处反转），为 **Phase 0D 唯一首修 `F₁`** 留好精确的改前对照；
  - 全部 **5 项公网发布阻断**（`#497`、`#536`、`#454`、`#520`、`#554`）继续保留。

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0C-EVIDENCE-REPORT.md](./PHASE-0C-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 复审的完整 Phase 0C-R1 退出验收证据报告
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — 冻结基线 `U`、复用 `T` 插件、R1 L5 与原样保留 L6 JAR、冻结快照及 OpenJDK JMH 1.37 工具链完整指纹与非宣称边界
- [evidence/folia-upstream-metadata-snapshot.json](./evidence/folia-upstream-metadata-snapshot.json) — 冻结入库的 22 项上游 Issue 与 4 笔 26.3 提交元数据快照（SHA-256 `58f01edc...`）
- [evidence/l5-concurrency-results.json](./evidence/l5-concurrency-results.json) — R1 加固版 L5 全部 9 类并发反例与安全契约模型实测结果（9/9 通过）
- [evidence/l6-jmh-5group-results.json](./evidence/l6-jmh-5group-results.json) — OpenJDK JMH 1.37 热路径五组基准（原样保留）
- [evidence/l6-allocation-probe.json](./evidence/l6-allocation-probe.json) — OpenJDK `25.0.5.1` 紧凑对象头本地实测（原样保留）
- [evidence/offset-ticks-baseline-probe.json](./evidence/offset-ticks-baseline-probe.json) — 未修改基线 `U` 的 Phase 0D 首修前必败基线实测（原样保留）
- [evidence/l6-local-u-vs-t-baseline.json](./evidence/l6-local-u-vs-t-baseline.json) — 从原样留存的 8 份 `.jfr`/日志重析生成的短窗观测基线（含 `jdk.ThreadPark`、三轮 `/tps` 趋势与采样权重说明）
- [evidence/26.3-and-open-issues-audit.json](./evidence/26.3-and-open-issues-audit.json) — 绑定冻结快照与修正 `#531`/`#441` 锚点的 23 项去重适用性台账
- [evidence/controls-verification.json](./evidence/controls-verification.json) — Phase 0C-R1 **73 项**严苛跨平台自动化正负对照测试记录
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录全部 19 份脚本、报告与证据文件的完整 SHA-256 校验清单
- [scripts/build_phase0c_modules.sh](./scripts/build_phase0c_modules.sh) · [scripts/run_l6_microbenchmarks.py](./scripts/run_l6_microbenchmarks.py) · [scripts/parse_l6_jfr_baseline.py](./scripts/parse_l6_jfr_baseline.py) · [scripts/run_phase0c_local_baseline.sh](./scripts/run_phase0c_local_baseline.sh) · [scripts/audit_26_2_applicability.py](./scripts/audit_26_2_applicability.py) · [scripts/verify_phase0c_artifacts.py](./scripts/verify_phase0c_artifacts.py) · [scripts/test_phase0c_controls.py](./scripts/test_phase0c_controls.py) · [scripts/run_phase0c_verify.sh](./scripts/run_phase0c_verify.sh)
