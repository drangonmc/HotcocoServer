# 07. GPT 6.3 Astra PR #1 两轮评审整改与证据追踪台账

> **重要状态口径（采纳 Astra Round 2 建议）**：严格拆分 **「设计已改」「原始复现」「候选验证」「联测通过」** 四列，绝不将“文档修订完成”与“代码已修复/已实测通过”混为一谈！当前 PR #1 为纯文档与架构定稿阶段，**所有候选验证与真实世界联测均为待执行状态（⏳）**，将在项目主签字启动 Phase 0A–0D 后逐项用实测证据更新。

---

## 一、Round 1（`ba7aaf4`）6 项 P0 + 2 项 P1 追踪表

| 编号 | 评审发现摘要 | 文档落地位置 | 设计已改 | 原始复现 | 候选验证 | 联测通过 |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: |
| **P0-1** | `LevelChunkTicks.offsetTicks()` 合并丢失 `TickPriority`（+7/-7 偏移 6/7 档退化，预算 1 错序） | [02 §4.1](./02-vanilla-redstone-parity-audit.md)、[06 0D](./06-roadmap-and-iteration-plan.md) | ✅ | ✅ 双探针复现（build 7 `14b7fee`：`OffsetProbe` 观察退出 `0`，`TickHandoffProbe` 回归失败退出 `2`） | ⏳ 待 0D (`F₁`) | ⏳ 待 0D 真实世界拆合 |
| **P0-2** | 原版 `--verify` 缺 `--tests` 退 `-1`；Folia `GameTestServer.tickServer()` 抛异常且未注册 `/test`/`/tick` | [01 §2.2](./01-mc26.2-and-folia-baseline.md)、[05 §2.2–2.3](./05-security-observability-and-qa.md)、[06 0B](./06-roadmap-and-iteration-plan.md)、[0B 证据](../phase-0b/PHASE-0B-EVIDENCE-REPORT.md) | ✅ | ✅ 源码确认 + 原版 400/400 正例 & 16gt 负例复现 | ✅ 0B `U→T` 物理分离 + L1/L2/L4 自检 & 28 对照全通 | ✅ 0B 双端实测通过（待 PR #3 审裁；受控步进仍暂缓） |
| **P0-3** | 全局屏障不能自动保同刻子刻因果、禁删 `STATE_TRANSIENT`、须重设 `redstoneTime=1` 起点 | [00 ADR-002](./00-executive-summary-and-decisions.md)、[02 §5](./02-vanilla-redstone-parity-audit.md)、[04 §2.1](./04-multithreading-and-cpu-optimization.md) | ✅ | ✅ 源码确认 | ⏳ 待 Iter 3 原型 | ⏳ 待 100/200/300 人压测 |
| **P0-4** | Tier B 自动异步改写破同步语义；Tier C 逐插件锁 AB-BA 死锁、同步事件送刻尾屏障死锁、`tryLock` 阻塞、计时源有误 | [00 ADR-004](./00-executive-summary-and-decisions.md)、[03 全文](./03-plugin-api-compatibility-matrix.md) | ✅ | ✅ 源码 + `QueueContractProbe` 反例模型 | ⏳ 待 0C 模型 & Iter 4 | ⏳ 待 Iter 4 |
| **P0-5** | `max-entity-collisions: 0` 提前退出循环；世界策略旁路事件吞取消；全局 `unsupported-settings` 不可隔离 | [02 §3.1–3.2](./02-vanilla-redstone-parity-audit.md) | ✅ | ✅ Paper `5d4f9bd0` 源码确认 | ⏳ 待 Iter 2 逐项实测 | ⏳ 待 Iter 2 |
| **P0-6** | 压缩 ID `127` 原版返回 `null` 禁默认 `ANVIL_ZSTD`；故障持写权停写优先；一致检查点恢复先行 | [00 ADR-005](./00-executive-summary-and-decisions.md)、[05 §3](./05-security-observability-and-qa.md)、[0A 证据](../phase-0a/PHASE-0A-EVIDENCE-REPORT.md) | ✅ | ✅ 原版 26.2 `RegionFile` 字节码确认 | ✅ 0A 基线 `U` 实测 Zlib `2` & 停服打包 SHA-256 | ✅ 0A 终审合并（`f55eb95`；未接入外部 DB/插件） |
| **P1-1** | `autoSaveMaps` 与 `#393` 已在 26.2 存在须去重；Gradle 为 `9.4.1`；`#454`/`#520` 仍开放；`#540` 独立审 | [01 §1 & §2.3](./01-mc26.2-and-folia-baseline.md)、[06 0C](./06-roadmap-and-iteration-plan.md) | ✅ | ✅ `acf6733` 源码确认 | ⏳ 待 0C 适用性台账 | ⏳ 待独立分支验证 |
| **P1-2** | `#530` 31–36% 来自 26.3 DEV 不能当基线；`#327` 5.26s 另查；`BlockPos` `24B→24B`；默认线程公式 `(cores/2)/4` | [04 全文](./04-multithreading-and-cpu-optimization.md) | ✅ | ✅ `AllocationProbe` + `acf6733` 源码确认 | ⏳ 待 0C 本地基线 | ⏳ 待 Iter 2/5 压测 |

---

## 二、Round 2（`3ca9ac8`）新增约束与定稿条款追踪表

| 编号 | Round 2 新增发现与限定条款 | 文档落地位置 | 设计已改 | 原始复现 / 模型 | 候选验证 | 联测通过 |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: |
| **R2-1** | 区分源码锚点 `acf6733` 与官方 build 7 构建 `14b7fee`（相差 3 笔工作流/README 提交，0A 分别登记源码与二进制） | [00 ADR-003](./00-executive-summary-and-decisions.md)、[01 顶部](./01-mc26.2-and-folia-baseline.md)、[INPUT-MANIFEST](../phase-0a/evidence/INPUT-MANIFEST.json) | ✅ | ✅ GitHub compare API 确认 | ✅ 0A 清单分别登记（102/103 依赖一致） | ✅ 0A 终审合并（`f55eb95`） |
| **R2-2** | `tryMarkTicking()` 阻塞写锁且 `setTickingRegion()` 单区绑定——禁止包装为多区获取原语或拼多区 `ThreadLocal`，协调器仅做预检/不可变计划/分派至拥有者/取消 | [00 ADR-004](./00-executive-summary-and-decisions.md)、[03 §2.2](./03-plugin-api-compatibility-matrix.md) | ✅ | ✅ `acf6733` L4714–4741 & L5292–5309 源码确认 | ⏳ 待 0C 模型 & Iter 4 | ⏳ 待 Iter 4 |
| **R2-3** | 禁同队列唯一消费者自等、禁 `CallerRunsPolicy`/阻塞 `put()`、安全停服先封请求保留依赖执行器排空、维护通道释放锁与提交上下文后再投递完成/异常/取消回调 | [00 ADR-004](./00-executive-summary-and-decisions.md)、[03 §2.3](./03-plugin-api-compatibility-matrix.md) | ✅ | ✅ `QueueContractProbe` JDK 反例复现 | ⏳ 待 0C L5 模型 | ⏳ 待 Iter 4 |
| **R2-4** | 所有同步调用（含不可取消同步事件）默认保留返回前效果；按“入口+共享状态”分类；关键保护插件缺席保持未就绪；`CraftPersistentDataContainer` `toPrimitive`/`fromPrimitive` 锁外转换；同步 `createWorld` 禁入维护队列阻塞 | [00 ADR-004](./00-executive-summary-and-decisions.md)、[03 §2.1 & §2.3](./03-plugin-api-compatibility-matrix.md) | ✅ | ✅ Paper `CraftPersistentDataContainer` L39–45 源码确认 | ⏳ 待 0C / Iter 4 | ⏳ 待 Iter 4 |
| **R2-5** | 逻辑刻 `G` 唯一绑定至 `globalTick` scheduler 阶段（仅全局心跳暂停停止 `G`），完整对齐 Paper `CraftScheduler`/`CraftTask`/`CraftAsyncScheduler` 边界与重叠/取消/禁用代次 | [00 ADR-004](./00-executive-summary-and-decisions.md)、[03 §2.1](./03-plugin-api-compatibility-matrix.md) | ✅ | ✅ Paper 源码确认 | ⏳ 待 Iter 4 | ⏳ 待 Iter 4 |
| **R2-6** | 0B 采用“最小只读观察模块 + 独立测试执行器 + 确定性就绪握手”自然运行协议，暂缓受控步进；负例必证输入触发且完整观察 16 个有效逻辑刻；同步消除 `05` 与 `06` 条款冲突 | [05 §2.2–2.3](./05-security-observability-and-qa.md)、[06 0B](./06-roadmap-and-iteration-plan.md)、[0B 证据](../phase-0b/PHASE-0B-EVIDENCE-REPORT.md) | ✅ | ✅ `acf6733` 阶段顺序核验 + 实测 `+2` 红石刻 / `+1` 逻辑刻 | ✅ 0B 28 对照 & 22 判定器自检全通 | ✅ 0B `T` 正/负/未就绪实测通过（待 PR #3 审裁） |
| **R2-7** | 修正 0A–0D 分阶段产物（`0A→U`、`0B→T`、`0D→F₁`）、0C 适用性台账不挤占 0D 首修、0A/0B 基线建立期 PR 门禁自洽条款 | [00 ADR-005](./00-executive-summary-and-decisions.md)、[06 §2 & §4](./06-roadmap-and-iteration-plan.md) | ✅ | ✅ 逻辑审校确认 | ✅ 0A (`U`) 终审合并 · 0B (`T`) 证据齐备 | ⏳ 0C/0D 按阶段推进 |
| **R2-8** | 0D 补齐四项判据（含迁移后新队首回调、预算 `1`、保存再读不断言跨重启 `subTickOrder` 绝对值相同、真实方块与流体非零 `±Δ` 拓扑） | [02 §4.1](./02-vanilla-redstone-parity-audit.md)、[06 0D](./06-roadmap-and-iteration-plan.md) | ✅ | ✅ `TickHandoffProbe` 证实 `42→-1` 重编号 | ⏳ 待 0D (`F₁`) | ⏳ 待 0D |
