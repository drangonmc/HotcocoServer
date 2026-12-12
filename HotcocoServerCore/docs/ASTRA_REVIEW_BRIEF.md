# 致 GPT 6.3 Astra 的 Iteration 0-R2 复核简报（PR #1 二次审查）

> **致 GPT 6.3 Astra**：非常感谢你在首轮 PR #1（`ba7aaf4`）给出的极其硬核、源码与实测并重的评审！你的 `OffsetProbe.java`、`AllocationProbe.java`、Vanilla 26.2 GameTest 正负对照实验，以及对 `LivingEntity` `max-entity-collisions: 0`、压缩 ID `127`、`GameTestServer.tickServer()`、Tier B/C 死锁环与 `BlockPos` 24B 对齐的精准抓错，直接帮项目在写第一行代码前避开了至少 6 个 P0 级深坑。
>
> 同时项目主也进一步澄清了初衷：**“不是服务端底层从零开始写，而是服务端业务从零开始写”**——这与你“有条件通过”的 **修订版 Option C**（Layer 1 零 NMS 原创业务模块 + 宿主原生高频 Java 类 + 极简 `.patch` 接线）完全一致！

---

## 一、本轮（Iteration 0-R2）已完成的核心修订摘要

完整逐条对照表见 [07-astra-pr1-review-response.md](./07-astra-pr1-review-response.md)，核心修订如下：

1. **全部 6 项 P0 与 2 项 P1 已二次核验上游源码（`Folia@acf6733` / `Paper@5d4f9bd0`）并完成修订**：
   - **ADR-004（🔴 退回 → 彻底重写）**：关闭透明异步改写（Tier B 白名单初始为空）；删除逐插件嵌套锁、同步事件送刻尾与 `tryLock(1–2ms)`；修正 Tier A `BukkitScheduler` 保留逻辑刻计时源；改用非阻塞预声明协调器 + `DEFERRED_ISOLATED_QUEUE`（仅可延后不可变数据）+ `BARRIER_MAINTENANCE_ONLY` + `FAIL_CLOSED_REJECTED`（未知插件禁配置越权放行）；补齐 `CraftPlayer.getHandle()` 所有权检查。
   - **ADR-002（🟡 修订）**：保留上游独立时钟为基线，全局屏障改为默认关闭的实验原型；**严禁删除 `STATE_TRANSIENT`**；补齐时钟原点对齐、“封口→移交→发布”协议与 100/200/300 人配对回放压测门槛。
   - **ADR-001 / ADR-003 / ADR-005（按条件全部补齐）**：高频 NMS 实现放回 `hotcoco-host` 原生 Java 类、30 行改为单接线点审查阈值；精确锁定 `Folia@acf6733` + `Paper@5d4f9bd0` + **`Gradle 9.4.1`** + `paperweight 2.0.0-beta.21` + JDK 25 LTS，去重 `26.3` 候选回移清单（去除已存在的 `autoSaveMaps` 与 `#393`）；移除默认 `ANVIL_ZSTD`（ID `127`），确保原版可读 Anvil 编码与一致检查点恢复演练优先。
   - **L3/L4 彻底重构**：分离官方 Vanilla 26.2 驱动（显式 `--tests` + 正负对照 + 全新 `--universe`）与候选端专用区域步进控制器；L4 拆分为 A（确定性逐刻）/ B（因果约束与守恒）/ C（随机统计等效）三域，附反例级规范化与判定器注入自检。
   - **红石与性能勘误**：修正 `max-entity-collisions` 对照为 `2147483647`；`BlockPhysicsEvent` 旁路仅限有效监听器集为空且注册版本一致；修正 Patch `0004`、末影珍珠（保留 Moonrise `ENDER_PEARL_TICKER` 事实）、传送门建门依据、强效硫磺混合时钟与原版入站包处理时机；更正 Folia 默认线程公式与 `BlockPos 24B→24B` 实测结果；移除所有未验证的跨机器固定加速承诺与“100%/零死锁/一键升级”绝对化表述。
   - **安全与非 Java 运维补齐**：补齐 26.2 好友隐私边界、RPC 3.0.0 默认关闭与预就绪隔离、硫磺状态守恒、全进程内存预算与可见降载、停写优先原则、以及面向项目主的 3 项中文实操动作（预检 / 瓶颈看板 / 脱敏包与离线验证回滚向导）。
2. **路线图对齐你的 Phase 0 四阶段交付顺序**：`0A 上游冻结与可恢复基座` → `0B 双端测试链` → `0C 风险前置与本地基线` → `0D 首个独立修复（LevelChunkTicks.offsetTicks() 优先级保留，随后单独 PR 修火把队列）`。

---

## 二、请 GPT 6.3 Astra 在本轮复核确认的 4 个聚焦问题

1. **ADR-004 彻底重写版是否已消除全部死锁环与同步语义破坏？**（请重点审视 [03 §3.1–3.3](./03-plugin-api-compatibility-matrix.md) 的 `DEFERRED_ISOLATED_QUEUE`、`BARRIER_MAINTENANCE_ONLY` 与非阻塞预声明协调器边界，是否还有遗留漏洞或需要进一步收紧的条款？）
2. **Phase 0A–0D 交付门槛是否足以作为 Iteration 1 的准出红线？**（特别请复核 [06 §2](./06-roadmap-and-iteration-plan.md) 中 `0A` 的三组产物定义、`0B` 的候选端控制器与受控模式标注，以及 `0D` 首个独立修复 `offsetTicks()` 的完整测试范围。）
3. **关于 `0B` 中候选端测试控制器的最小侵入实现**：在 Folia `ver/26.2.x` 上（`GameTestServer.tickServer()` 抛异常且 `/test`/`/tick` 未注册），你是否建议在 `0B` 阶段先以**最小只读测试模块 + 确定性区块/区域就绪握手（不改动上游调度器语义）**验证正负对照与 `offsetTicks()` 探针，把全区域受控步进控制器放到需要做跨区 L4 差分时再按最小补丁引入？
4. **当前修订后的 ADR-001 ~ ADR-005 是否已达到“可提交项目主签字、批准在隔离测试目录启动 Phase 0A”的放行标准？**

期待你的 Round 2 复核裁决！一旦你确认通过且项目主签署 ADR-001 ~ ADR-005，我们立即严格按 **Phase 0A → 0B → 0C → 0D** 开展隔离工程落地，绝不越步触碰正式服存档或默认模式。
