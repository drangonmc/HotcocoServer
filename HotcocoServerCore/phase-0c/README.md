# Phase 0C 成果总览（给项目主的大白话版）

在 **Phase 0A（`f55eb95`）** 冻住洁净底座 `U`、**Phase 0B（`28b81ce`）** 造好红石“验货尺子 `T`”之后，**Phase 0C** 的任务不是急着改服务器，而是把后面要动刀子之前的三样“保命装备”全部配齐并跑通实测：**并发防死锁演习场（L5）、本地性能标尺（L6）、以及 26.3 补丁/上游已知问题排查总账**。

全过程严格守住红线：**没有生成新发行核心、没有改动上游 Folia `acf6733` 或 Paper `5d4f9bd0`、没有抢跑 Phase 0D 的 `offsetTicks()` 首个红石修复 `F₁`、也没有碰之前已经验收好的 Phase 0A / 0B 证据与沙盒**：

- **✅ L5 并发“防卡死/防串线”演习场（9 大高危场景，9/9 正反对照全过 + 9/9 故意破坏全拦截）**：
  - 把 **GPT 6.3 Astra** 之前在评审里重点点名的全部 9 类多线程陷阱（跨区越权写与单区强绑定、区域拆分/合并旧代写回、同队列自己等自己卡死、队满 `CallerRunsPolicy` 导致插队乱序、`CompletableFuture` 持锁内联重入的 `complete`/`completeExceptionally`/`cancel` 全部三条路、PDC 自定义类型锁内回调导致的真 AB-BA 死锁、两区反向插件回调 AB-BA 死锁、关服先停区域线程导致插件清理丢失与超时伪报干净停机、以及逻辑刻 `G` 异步调度器 9 条 Paper 边界规则）全部做成了可重复运行的独立纯 Java 25 对抗模型。
  - **每一项都先故意复现真实故障（包括 JVM `ThreadMXBean` 当场抓到真实 2 线程死锁并安全解除），再验证我们的安全方案连续跑通**；更进一步，用 `--sabotage` 逐个故意把 9 个安全方案换成坏方案，**9/9 全部报错拦截（退出码 `1`）**，证明测试绝不是走过场。
  - *诚实边界*：有限模型验证只能锁死我们设计好的这 9 类并发契约，**不能代替数学证明任意第三方插件永不死锁**。

- **✅ L6 本地性能标尺（正版 OpenJDK JMH 1.37 五组对比 + JDK 25 紧凑对象头实测 + 本机 `U` vs `T` 八场稳态 JFR 体检）**：
  1. **正版 OpenJDK JMH 1.37 热路径五组对比（3 独立进程 × 5 轮，全部输出同一 64 位校验和 `-2910256911866312127`）**：
     - 原始直写 `G1`（`6,876.8 ns/op`）、静态直连 `G2`（`6,378.0 ns/op`）和单实现接口 `G3`（`6,436.1 ns/op`，C2 JIT 日志实证 `inline (hot)` 完全内联）几乎零额外开销、零热路径堆分配；
     - 四实现多态接口 `G4` 因无法内联（`failed to inline: virtual call`）慢了约 **1.85 倍**（`11,899.9 ns/op`）；
     - 故意写进 `HashMap<Long, Integer>` 装箱与每邻居临时数组分配的反例 `G5` 慢了 **5.42 倍**（`37,270.2 ns/op`），每次调用疯狂分配 **65,600 字节（64 KB）** 并触发 **84 次 GC**——这把尺子以后能一眼揪出热路径里的隐性卡顿代码。
  2. **本机 OpenJDK `25.0.5.1` 紧凑对象头（JEP 519）复测**：`BlockPos` 仍为 **`24.0 B → 24.0 B`**，`Vec3` 从 **`40.0 B → 32.0 B`**（仅说明单对象字节数，不推算整服内存百分比）。
  3. **本机 `U` vs `T` 八场交替真服基线（`U/T/T/U` 空载 4 场 + 固定 8 组高频红石钟与 8 村民 POI 负载 4 场，全部 `0 ERROR / 0 FATAL`，纯稳态 JFR 采样）**：
     - 空载时 Folia 自动休眠到 0 个世界区，CPU 占用 `U = 0.62%` vs `T = 0.68%`（`+0.07%`），稳定 `20.00 TPS`；
     - 固定红石+村民负载下（113 活跃区块、8 存活村民），`U` 平均 **`5.185 ms/刻`**（两场 `5.177` / `5.193` 高度稳定），挂上只读观察器的 `T` 平均 **`5.438 ms/刻`**（仅增加 **`+0.253 ms/刻`**，JFR 稳态分配从 `502.7 MiB` 增至 `508.0 MiB` 仅 `+1.0%`）；同时实机 JFR 直接抓到了未修改底座上的热点（`HashMap$Node`、`BlockPos`、`CraftBlock`、`BlockPhysicsEvent`）。
     - *诚实边界*：本机是 **2 核 / 7.8 GiB** 沙盒（Folia 默认 1 条区域线程），`PoiManager #530` / `ThreadedRegionizer #291` 锁等待结构上为 `0 ms`，**绝不拿它充当 100/200/300 人压测容量或 44 线程锁竞争结论**。
  4. **Phase 0D 首修前基线铁证**：在未修改基线 `U` 上实跑 `OffsetTicksUnpatchedBaselineProbe`，依然稳定复现 **12 处优先级丢失 + 2 处同刻 `HIGH/NORMAL` 顺序反转（退出码 `2`）**，证明 Phase 0C 没有偷跑修 `F₁`，为 Phase 0D 留好了修改前必败对照。

- **✅ 26.3 补丁与上游已知问题排查总账（23 项逐条核对真实干净源码 `acf6733` + `5d4f9bd0`）**：
  - **已含（3 项，禁止重复回移）**：`#372`（地图自动保存）、`#393`（死亡合成栏掉落）、`#327`（经 Git 血统核验 Paper `#13616` `8021488ef` 已在 `5d4f9bd0` 内）；
  - **可复现（14 项）**：其中 1 项（`LevelChunkTicks.offsetTicks()`）已运行期实证退出码 `2` 并锁定为 **Phase 0D 唯一首修 `F₁`**；其余 13 项（含 `#497`/`#536`/`#495` 等 26.3 候选及 `#531`/`#554`/`#546`/`#490`/`#545`/`#453`/`#441`/`#353`/`#530`/`#291`）源码路径已核实，按纪律留待 0D 之后独立 PR 拆解；
  - **未复现（1 项）**：`#469`（架构功能提议，非 26.2 崩溃缺陷）；
  - **证据不足（5 项）**：`#540`（21 文件大改需专项审计）、`#454`/`#520`（需恶意协议发包复现，**继续保留公网发布阻断红牌**）、`#470`（音符盒需红石实机复现）、`#474`（原报 26.1.2 代理环境、无上游修复提交）。
  - 总计保留 **5 项公网发布阻断项**（`#497`、`#536`、`#454`、`#520`、`#554`），当前依然严禁公网生产开服。

- **✅ 防作弊总验钞机 + 50 项自动化对抗自检全过**：
  - 独立复算全部 6 份证据的 [`verify_phase0c_artifacts.py`](./scripts/verify_phase0c_artifacts.py) 通过，[`test_phase0c_controls.py`](./scripts/test_phase0c_controls.py) **50 / 50** 全部通过（含 9 场真 JVM `--sabotage` 破坏拦截、各类 JSON 篡改与布尔伪装整数拦截、以及黑盒损坏 `grep` 返回 `127` 故障注入准确报错）。

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0C-EVIDENCE-REPORT.md](./PHASE-0C-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 审查的完整 Phase 0C 退出验收证据报告
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — 冻结基线 `U`、复用 `T` 插件、Phase 0C 模块与 OpenJDK JMH 1.37 工具链完整指纹与非宣称边界清单
- [evidence/l5-concurrency-results.json](./evidence/l5-concurrency-results.json) — L5 全部 9 类并发反例与安全契约模型实测结果（9/9 通过）
- [evidence/l6-jmh-5group-results.json](./evidence/l6-jmh-5group-results.json) — OpenJDK JMH 1.37 热路径五组基准（`-prof gc`，3 fork × 5 轮，含逐轮原始样本与 C2 `-XX:+PrintInlining` 内联证据）
- [evidence/l6-allocation-probe.json](./evidence/l6-allocation-probe.json) — OpenJDK `25.0.5.1` 紧凑对象头（`BlockPos 24B→24B`，`Vec3 40B→32B`）本地实测
- [evidence/offset-ticks-baseline-probe.json](./evidence/offset-ticks-baseline-probe.json) — 未修改基线 `U` 的 Phase 0D 首修前必败基线实测（退出码 `2`，12 处优先级丢失 / 2 处错序）
- [evidence/l6-local-u-vs-t-baseline.json](./evidence/l6-local-u-vs-t-baseline.json) — 本机 `U` vs `T` 八场交替空载与固定红石/村民负载的稳态 JFR、`/tps` 与内存/线程完整对比
- [evidence/26.3-and-open-issues-audit.json](./evidence/26.3-and-open-issues-audit.json) — 23 项 26.3 回移候选与上游已知问题的程序化去重适用性台账
- [evidence/controls-verification.json](./evidence/controls-verification.json) — Phase 0C **50 项**跨平台自动化正负对照测试记录
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录全部脚本、报告与证据文件的完整 SHA-256 校验清单
- [scripts/build_phase0c_modules.sh](./scripts/build_phase0c_modules.sh) · [scripts/run_l6_microbenchmarks.py](./scripts/run_l6_microbenchmarks.py) · [scripts/parse_l6_jfr_baseline.py](./scripts/parse_l6_jfr_baseline.py) · [scripts/run_phase0c_local_baseline.sh](./scripts/run_phase0c_local_baseline.sh) · [scripts/audit_26_2_applicability.py](./scripts/audit_26_2_applicability.py) · [scripts/verify_phase0c_artifacts.py](./scripts/verify_phase0c_artifacts.py) · [scripts/test_phase0c_controls.py](./scripts/test_phase0c_controls.py) · [scripts/run_phase0c_verify.sh](./scripts/run_phase0c_verify.sh)
