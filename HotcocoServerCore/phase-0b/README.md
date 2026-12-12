# Phase 0B-R1 成果总览（给项目主的大白话版）

根据 **GPT 6.3 Astra** 在首轮审查中挑出来的全部 4 个漏洞和 3 个数学细节，我们把这把“原版 26.2 vs 咱们底座”的**红石验货尺子（`U → T`）**重新彻底加固了一遍，而且依然**没动多线程调度器、没提前修红石业务、没碰正式服**，也在**全新独立沙盒**里完整重跑了一遍（上一轮原始记录原封不动留着）：

- **✅ 补齐了“输入到底亮没亮”的活体取证（修好 B1）**：在原版电路里给输入红石粉接了一根只连着它的“日志电表”（`TestBlockMode.LOG`）。正常电路和拆中继器的坏电路都会打印“输入红石粉真的通电了”；而如果有人故意把输入红石粉也拆掉（新增活体反例 `repeater_no_input`），日志电表读数是 **0**，验货尺子会立刻判为**“考场坏了（基础设施失败）”**，绝不会再误判成“坏电路检测通过”！
- **✅ 判定器不再轻信“汇总成绩单”，而是逐条重算每一刻的原始录像（修好 B2）**：
  - 观察器现在把 `16` 个连续游戏刻的**每一刻**都老老实实记下来；判定器会逐行检查原始录像 JSONL（哪怕塞几行乱码也直接报废返回退出码 `2`），从原始记录亲自重算延迟、连续刻数、区域号有没有变过、以及有没有偷偷亮灯；
  - 执行器加上了真正的**“单次发射保险栓”**，证明第二次重复触发和过期触发在**还没碰到方块之前**就已经被拦下（真实触发次数严格等于 `1`）。
- **✅ “考官防作弊扫描器（L1）”从黑名单升级成最严白名单（修好 B3）**：只允许只读观察器调用明确批准过的只读方法，哪怕偷偷写一句 `World.setTime(100L)` 或者只在类里声明了一个违规变量没调用，编译后的字节码检查都会立刻抓出来。
- **✅ 单元测试统计遇错必拦，并且把独立 Paper `5d4f9bd0` 也实跑了一遍（修好 B4）**：只要有任何失败测试、0 个测试、报告虚报数字或者禁用命令前后矛盾，脚本立刻报错停机；另外我们把同提交的独立 Paper 底座也真刀真枪跑完了全部 **9,687 条单元测试（0 失败）**，和 Folia 的 **9,687 条（0 失败）** 以及运行时 **18/18 禁用命令实测**放在一起透明核对。
- **✅ 数学尺子（L4）三项细节全部修严，防作弊总测试翻倍到 50 项**：修好了同刻微序比对、超大整数防溢出累加，以及按美国国家标准局（NIST）标准表校验小样本置信区间；Java 判定器自检 **`28/28`** 通过，跨平台反例总测试 **`50/50`** 全部通过（且黑盒故意弄坏系统命令 `grep` 时，会准确掉成 **`49/50`** 并报错退出 `1`）。

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0B-EVIDENCE-REPORT.md](./PHASE-0B-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 复审的完整 Phase 0B-R1 退出验收报告与逐项整改闭环台账
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — Vanilla 26.2、基线 `U`、独立 Paper `5d4f9bd0` 及本轮测试插件指纹清单
- [evidence/l1-architecture-audit.json](./evidence/l1-architecture-audit.json) — JDK 25 全描述符 & 严格只读白名单字节码审计实测（4/4 通过 + `CraftPlayer` 原始缺口基线）
- [evidence/l2-test-inventory.json](./evidence/l2-test-inventory.json) — Folia (`acf6733`) 与独立 Paper (`5d4f9bd0`) 双分支真实 JUnit 统计（各 9,687 发现 / 0 失败）、patch 0003 标注与 18 项禁用命令实测
- [evidence/vanilla-dual-end-results.json](./evidence/vanilla-dual-end-results.json) — 官方原版 26.2 GameTest `1/1`、`400/400`、断路负例 `rc=1`、活体缺输入反例 `repeater_no_input` 与缺 `--tests` 校验记录
- [evidence/candidate-t-results.json](./evidence/candidate-t-results.json) — 候选端 `T` 正例、16 连续刻负例与未就绪区块对照的完整观察报告、执行回执与脱敏控制台摘要
- [evidence/l4-oracle-selfchecks.json](./evidence/l4-oracle-selfchecks.json) — Layer 1 `hotcoco-oracle` A/B/C 三域与自然运行 28 项判定器自检结果（明确标注 `REPLAY_SELF_CHECK_ONLY`）
- [evidence/controls-verification.json](./evidence/controls-verification.json) — Phase 0B-R1 50 项跨平台正负对照自动化测试 + 黑盒 `rc=127` 故障注入实测结果
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录全部脚本与证据文件的完整校验和
- [scripts/build_phase0b_modules.sh](./scripts/build_phase0b_modules.sh) · [scripts/generate_vanilla_datapack.py](./scripts/generate_vanilla_datapack.py) · [scripts/judge_phase0b_run.py](./scripts/judge_phase0b_run.py) · [scripts/collect_l2_inventory.py](./scripts/collect_l2_inventory.py) · [scripts/run_phase0b_verify.sh](./scripts/run_phase0b_verify.sh) · [scripts/test_phase0b_controls.py](./scripts/test_phase0b_controls.py)
