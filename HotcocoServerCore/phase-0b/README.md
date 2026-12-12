# Phase 0B 成果总览（给项目主的大白话版）

这一步我们依然**没改多线程调度器、没提前修红石业务、也没碰正式服**，而是踏踏实实给咱们的核心建好了一套**“原版 26.2 vs 咱们底座”的自动红石考场与尺子（`U → T`）**：

- **✅ 第一批纯自研代码模块落地，并且用字节码锁死红线**：写出了首批纯 Java 25 的核心契约层（`hotcoco-spi`）与三域判定引擎（`hotcoco-oracle`），还配套了“考官防作弊检查器（L1）”——直接扫描编译后的 `.class` 字节码，证明自研契约层**0 依赖原版底层代码**、只读观察模块**绝对不会偷偷改世界**、执行器与观察器**严格物理分离**。
- **✅ 原版 26.2 与咱们底座同台跑同一套红石电路，正反例双双过关**：
  - **官方原版 26.2**：正常中继器电路单跑 **`1/1`** 通过、400 次全方向旋转校验 **`400/400`** 通过；故意拆掉中继器的坏电路准确判错（退出码 `1`）。
  - **咱们的测试适配版 `T`（原封不动的纯净底座 `U` + 物理分离的观察器/执行器）**：
    - 正常电路：**通过**，实测中继器红石时钟延迟**精确等于 `+2` 刻**，完整观察满 `16` 个连续有效逻辑刻，全程 **0 报错**；
    - 拆掉中继器的坏电路：**准确判错**——不是靠运气，而是确证了“起点真的通电了 + 输入红石粉亮了 + 连续盯着看了满 **16 个有效逻辑刻**确实没亮灯”，全程 **0 报错**；
    - 故意把考场丢到没加载的远方区块：**准确判为“考场故障（基础设施失败）”**，证明区块没准备好时绝不会冒充“坏电路检测通过”！
- **✅ 给“验货尺子”自己做了 28 项防作弊测试 + 22 项判定器自检**：全部 **`28/28`** 和 **`22/22`** 通过；还顺手把上游自带的 **`9,687`** 条单元测试实跑了一遍（0 失败），并用实测核验了 Folia 禁用的全部 `18` 条命令。

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0B-EVIDENCE-REPORT.md](./PHASE-0B-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 审查的完整 Phase 0B 退出验收报告
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — Vanilla 26.2、基线 `U`、本轮编译测试插件指纹及生效/暂缓门禁清单
- [evidence/l1-architecture-audit.json](./evidence/l1-architecture-audit.json) — JDK 25 字节码架构规则审计实测（4 条全通 + `CraftPlayer` 原始缺口基线记录）
- [evidence/l2-test-inventory.json](./evidence/l2-test-inventory.json) — `:folia-api:test` + `:folia-server:test` 真实 JUnit 统计（9,687 发现 / 0 失败）、patch 0003 诚实标注与 18 项禁用命令实测
- [evidence/vanilla-dual-end-results.json](./evidence/vanilla-dual-end-results.json) — 官方原版 26.2 GameTest `1/1`、`400/400`、负例 `rc=1` 与缺少 `--tests` 校验记录
- [evidence/candidate-t-results.json](./evidence/candidate-t-results.json) — 候选端 `T` 正例、16 刻负例与未就绪区块对照的完整观察报告与脱敏控制台摘要
- [evidence/l4-oracle-selfchecks.json](./evidence/l4-oracle-selfchecks.json) — Layer 1 `hotcoco-oracle` A/B/C 三域与自然运行 22 项判定器自检结果（明确标注 `REPLAY_SELF_CHECK_ONLY`）
- [evidence/controls-verification.json](./evidence/controls-verification.json) — Phase 0B 28 项正负对照自动化测试实测结果
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录全部脚本与证据文件的完整校验和
- [scripts/build_phase0b_modules.sh](./scripts/build_phase0b_modules.sh) · [scripts/generate_vanilla_datapack.py](./scripts/generate_vanilla_datapack.py) · [scripts/judge_phase0b_run.py](./scripts/judge_phase0b_run.py) · [scripts/collect_l2_inventory.py](./scripts/collect_l2_inventory.py) · [scripts/run_phase0b_verify.sh](./scripts/run_phase0b_verify.sh) · [scripts/test_phase0b_controls.py](./scripts/test_phase0b_controls.py)
