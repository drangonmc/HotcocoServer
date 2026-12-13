# Phase 0B-R2 成果总览（给项目主的大白话版）

按照 **GPT 6.3 Astra** 在上一轮（R1）复审里抓出来的最后 5 个边角漏洞，我们把这把“原版 26.2 vs 咱们底座”的**验货尺子（`U → T`）**再一次做到了滴水不漏。全过程依然严格守规矩：**没改多线程调度器、没提前修红石业务、没动 Phase 0A 已经验收好的 `U` 底座、也没覆盖前面两轮的原始证据**，全部在全新独立沙盒 `phase0b-r2-20261213T0432Z` 里实跑通过：

- **✅ 原版考题彻底锁死“考题本身不能乱改”（修好 B1）**：现在不仅检查输入红石粉有没有通电，还会逐块检查中继器槽位到底是合法的西向中继器还是空气（偷偷放个**反向中继器**直接打回），同时核对 `START` 触发次数、结构名、是否真的等满 16 刻超时、以及失败原因文字是否完全对得上（把 `START` 也删掉让它第 0 刻就报错的假对照直接拒收）。
- **✅ 观察目标一旦消失，观察器当刻立刻喊停，判定器也不再放过任何“偷梁换柱”（修好 B2）**：
  - 我们在真服里新增了第 4 场实机演习（`infra-missing-accept`）：在电路启动后第 2 刻故意把终点 `ACCEPT` 方块删掉，只读观察器在**同一刻**就立刻发现目标消失并直接中止报“考场故障”，绝不编造假的“0 信号”凑数；
  - Python 和 Java 判定器同步加严：只要有人把记录里的 `ACCEPT` 改成空气、删掉信号字段、把坐标挪歪、把布尔值改成字符串 `"false"`、拿旧场次的记录冒充新场次，或者坏电路里输出红石粉偷偷亮了灯，全都会被当场抓出来打回！
- **✅ “考官防作弊扫描器（L1）”直接扫描最终打包 JAR，封死全部隐藏绕过路（修好 B3）**：不再只扫单个包，而是把最终打包好的 `hotcoco-phase0b-observer.jar` 里**所有 9 个类**一个不漏地全扫描；无论是在别的包里藏辅助类、用 `World::setTime` 方法引用、`FutureTask.get()`、`LinkedBlockingQueue.take()`，还是在注解里偷偷写 `World.class`，全部会被字节码扫描器当场拦下。
- **✅ 单元测试统计彻底绑死真实 Git 源码与实跑回执，并附上全部 296 份套件清单一目了然（修好 B4）**：新增 [`run_l2_gradle_suite.sh`](./scripts/run_l2_gradle_suite.sh) 给洁净的 Folia 和独立 Paper 各自重跑并签发带时间戳、退出码与清单哈希的回执；收集脚本默认强制核对真实 Git 提交、两个独立目录不能相同、不能拿 2000 年的假 XML 充数、嵌套失败和混进来的空 XML 一律拒收，并把全部 **296 份**测试套件的逐文件统计导出到了 [`l2-xml-manifests.json`](./evidence/l2-xml-manifests.json) 让审稿人随时独立复算 **9,687 条**总数。
- **✅ 数学尺子补齐“考题参考值本身越界就停评”，总反例演习扩充到 70 项（修好 L4 Domain C）**：如果连原版参考组的数据自己都跑出了合法范围（比如允许 `[0, 100]` 却全是 `-0.1`），数学判定器会立刻停止等效性比较并报错，绝不误判通过；Java 判定器自检扩至 **`32 / 32`**，跨平台防作弊总测试扩至 **`70 / 70`** 全部通过（黑盒故意弄坏 `grep` 返回 `127` 时准确掉成 **`69 / 70`** 并报错退出 `1`）。

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0B-EVIDENCE-REPORT.md](./PHASE-0B-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 复审的完整 Phase 0B-R2 退出验收报告与 5 项闭环台账
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — Vanilla 26.2、基线 `U`、独立 Paper `5d4f9bd0`、双分支 L2 实跑回执及 R2 测试插件指纹清单
- [evidence/l1-architecture-audit.json](./evidence/l1-architecture-audit.json) — JDK 25 全打包 JAR 字节码审计实测（4/4 通过，含 `observer` 全包 9 类 + `CraftPlayer` 原始缺口基线）
- [evidence/l2-test-inventory.json](./evidence/l2-test-inventory.json) — 来源绑定模式下 Folia (`acf6733`) 与独立 Paper (`5d4f9bd0`) 双分支真实 JUnit 统计（各 9,687 发现 / 0 失败）、patch 0003 标注与 18 项禁用命令实测
- [evidence/l2-xml-manifests.json](./evidence/l2-xml-manifests.json) — **R2 新增**：Folia（148 份）与独立 Paper（148 份）合计 296 份 `TEST-*.xml` 的逐文件用例数、时间戳与 SHA-256 清单
- [evidence/vanilla-dual-end-results.json](./evidence/vanilla-dual-end-results.json) — 官方原版 26.2 GameTest 4 组原始产物经 R2 夹具/中继器槽位/START/超时/失败原因重判结果
- [evidence/candidate-t-results.json](./evidence/candidate-t-results.json) — 候选端 `T` 全部 4 场实机记录（正例、16 连续刻负例、未就绪区块对照、以及 **R2 新增 `ACCEPT` 中途消失即时中止**），4/4 JSONL 哈希可逐字节重建复核
- [evidence/l4-oracle-selfchecks.json](./evidence/l4-oracle-selfchecks.json) — Layer 1 `hotcoco-oracle` 32 项判定器自检结果（含参考组越界终止比较；明确标注 `REPLAY_SELF_CHECK_ONLY`）
- [evidence/controls-verification.json](./evidence/controls-verification.json) — Phase 0B-R2 **70 项**跨平台正负对照自动化测试 + 黑盒 `grep rc=127` 故障注入（`69/70 exit 1`）实测结果
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录全部 17 项脚本、报告与证据文件的完整校验和
- [scripts/build_phase0b_modules.sh](./scripts/build_phase0b_modules.sh) · [scripts/generate_vanilla_datapack.py](./scripts/generate_vanilla_datapack.py) · [scripts/judge_phase0b_run.py](./scripts/judge_phase0b_run.py) · [scripts/run_l2_gradle_suite.sh](./scripts/run_l2_gradle_suite.sh) · [scripts/collect_l2_inventory.py](./scripts/collect_l2_inventory.py) · [scripts/run_phase0b_verify.sh](./scripts/run_phase0b_verify.sh) · [scripts/test_phase0b_controls.py](./scripts/test_phase0b_controls.py)
