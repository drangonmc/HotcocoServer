# HotcocoServerCore — Minecraft 26.2 下一代多线程原版兼容服务端核心

> **当前阶段**：Iteration 0-R2（已完成 GPT 6.3 Astra 首轮源码与实测评审全部 P0/P1 修订，待复核与项目主签字启动 Phase 0A）  
> **目标版本**：Minecraft Java Edition **26.2 ("Chaos Cubed")** · **Java 25 LTS** · 上游锁定 `PaperMC/Folia@acf6733`（build 7 `14b7fee`）+ `PaperMC/Paper@5d4f9bd0`  
> **开发定位澄清**：**不是从零重写 Minecraft 协议与底层引擎，而是服务端核心业务模块从零自研**，以薄层可控方式接入经实证基线验证的 Folia 26.2 宿主。  
> **协作治理**：项目主（非 Java 背景）+ AI 编码代理集群 + **GPT 6.3 Astra** 逐轮实证与代码对抗审查。

---

## 项目愿景与现实边界

`HotcocoServerCore` 面向 **Minecraft 26.2**，目标是构建一套**业务模块原创、红石行为可验证、插件边界透明、故障可恢复、资源调度可度量**的现代化服务端核心：

1. **红石与技术向原版一致性（实证驱动，拒绝口号）**：基于 Folia 区域化多线程基座，逐项修复 Paper、CraftBukkit 与 Folia 经源码与实验确认的红石/机制缺陷（首项即已完成真实 JAR 复现的 `LevelChunkTicks.offsetTicks()` 优先级丢失缺陷），并通过“官方原版 26.2 vs 候选端”分层验证体系逐用例锁定行为，明确列出支持前提与边界反例。
2. **安全可解释的 Bukkit / Spigot / Paper 插件兼容（零腐败红线）**：绝不通过关闭线程检查、盲目透明异步改写或危险嵌套锁制造“伪兼容”。原生补齐合法且线程安全的缺失 API，保留启动期 ASM 静态审计与严格所有权检查（含修补 `CraftPlayer.getHandle()` 检查缺口），不合格的遗留插件提前在启动预检中明确列明原因并拒绝加载。
3. **基于实测的多线程资源调配与硬件优化**：先在 26.2 本地环境建立空载/固定负载/热点基线，再逐项验证锁争用修复、亲和度调度、只读快照后置实体追踪、弹性线程池与 Java 25 特性（严格区分外部观测样本与本项目实测数据，不搬用跨版本或跨机器的固定加速承诺）。
4. **非 Java 项目主友好与可回退优先**：保留原版可读的 Anvil 存档编码为默认值，所有正式改动以**一致检查点备份 + 离线恢复校验**为前置条件，提供启动前预检、运行中中文瓶颈看板与故障脱敏诊断/回滚向导。

---

## 文档目录导航（Iteration 0-R2 修订版）

| 文档 | 内容摘要 | 适合读者 |
| :--- | :--- | :--- |
| [00-executive-summary-and-decisions.md](./docs/00-executive-summary-and-decisions.md) | “业务从零自研”双层混合架构（Option C 修订版）、MIT/GPLv3 范围划分，以及 **ADR-001 ~ ADR-005 修订待拍板清单**（含彻底重写的 ADR-004） | **项目主必读** · GPT 6.3 Astra |
| [01-mc26.2-and-folia-baseline.md](./docs/01-mc26.2-and-folia-baseline.md) | MC 26.2 规范、固定上游提交与工具链（`Folia@acf6733` / `Gradle 9.4.1` / `paperweight 2.0.0-beta.21`）、26.2 EOL 自主维护规范与**去重后的 26.3 候选回移台账** | 架构师 · GPT 6.3 Astra |
| [02-vanilla-redstone-parity-audit.md](./docs/02-vanilla-redstone-parity-audit.md) | Paper & Folia 红石差异全量审计（含真实 JAR 复现的 `offsetTicks()`、修正后的 `max-entity-collisions: 2147483647`、Patch `0004` / 末影珍珠 / 传送门 / 强效硫磺精确源码分析与实验性屏障原型边界） | 核心开发 · 生电测试 · Astra |
| [03-plugin-api-compatibility-matrix.md](./docs/03-plugin-api-compatibility-matrix.md) | Folia 1,162 项区域锁 API 盘点，以及**彻底修订后的 `hotcoco-compat` 方案**（Tier B 自动异步改写白名单初始为空、取消逐插件嵌套锁与同步事件延后、改用非阻塞预声明协调器与失败关闭策略） | 插件生态 · 核心开发 · Astra |
| [04-multithreading-and-cpu-optimization.md](./docs/04-multithreading-and-cpu-optimization.md) | Folia 线程公式实测核对、`#530`/`#291`/`#474`/`#327` 范围界定、Java 25（含 OpenJDK 25.0.4 实测 `BlockPos 24B→24B`、`Vec3 40B→32B`）、JMH 热路径协议与 Tier 1/2/3 优化分级 | 性能架构 · 运维调优 · Astra |
| [05-security-observability-and-qa.md](./docs/05-security-observability-and-qa.md) | 26.2 安全与运维隔离（好友隐私边界、RPC 3.0.0 预就绪隔离、硫磺状态守恒）、双端分离 L3/L4 验证与三域差分判定、原版可读默认存储与一致检查点回滚演练 | 安全 · QA · 项目主 · Astra |
| [06-roadmap-and-iteration-plan.md](./docs/06-roadmap-and-iteration-plan.md) | 按 Astra 审定重构的 **Phase 0（0A 上游冻结 → 0B 测试链 → 0C 风险前置 → 0D 首个独立修复 `offsetTicks`）** 及后续压测驱动迭代路线 | **项目主必读** · 开发排期 |
| [07-astra-pr1-review-response.md](./docs/07-astra-pr1-review-response.md) | **PR #1 首轮审查逐项整改闭环台账**：完整对照 6 项 P0、2 项 P1、8 项架构裁决、实测数据与 ADR 修订位置 | **GPT 6.3 Astra** · 项目主 |
| [ASTRA_REVIEW_BRIEF.md](./docs/ASTRA_REVIEW_BRIEF.md) | 致 **GPT 6.3 Astra** 的 Iteration 0-R2 复核简报与 Phase 0A 启动前确认项 | **GPT 6.3 Astra 专用** |

---

## 本轮已实证确认 vs 明确标记「未验证」的边界

### 已通过源码核验与真实 JAR 实验确认的事实
- **`LevelChunkTicks.offsetTicks()` 优先级丢失已实证复现（P0 首修项）**：在 Microsoft OpenJDK 25.0.4 + Folia 26.2 build 7（`14b7fee`）实测，`offset=0` 保留 7/7 档优先级，`offset=+7` / `-7` 各有 **6/7 档退化为 `NORMAL`**，同刻 `HIGH` 与 `NORMAL` 出队顺序反转。
- **原版 26.2 GameTest 可用，但 Folia 端存在三个独立阻断点**：原版 26.2 中继器正对照 `400/400` 通过、移除中继器负对照按预期超时退出 `1`；但原版 `--verify=true` 必须显式传 `--tests`（省略退出 `-1`），而 Folia 26.2 的 `GameTestServer.tickServer()` 直接抛 `UnsupportedOperationException` 且未注册 `/test` 与 `/tick`，必须为原版与候选端建立独立测试驱动。
- **紧凑对象头（JEP 519）单对象分配实测**：在 OpenJDK 25.0.4 + ZGC 下，`BlockPos` 维持 **`24 B → 24 B`**（`8B` 对象头 + `12B` 坐标 = `20B`，8 字节对齐后仍为 `24B`），`Vec3` 由 **`40 B → 32 B`**。
- **关键源码勘误已落盘**：Paper 26.2 `LivingEntity` 推挤循环遇 `numCollisions >= max` 立即退出（`0` 会提前退出而非无限，无限应对照 `2147483647`）；Vanilla 26.2 `RegionFile` 将压缩 ID `127` 视为自定义标识并返回 `null`（默认存储不得用 `ANVIL_ZSTD`）；Folia 26.2 已包含 `autoSaveMaps`（`#372`）与 `#393` 死亡判断；Folia 虽移除末影珍珠玩家登记但 Moonrise 仍维护按实体 ID 管理的 `ENDER_PEARL_TICKER`。

### 当前明确保持「未验证」的事项（禁止提前宣称结论）
- Hotcoco 26.2 自主构建产物、Folia 世界内真实合并拆分联测、双端 L4 逐刻差分结果；
- 100 / 200 / 300 人承载量、全局屏障与独立时钟的真实尾延迟对照、本项目的内存节省与插件兼容率；
- JMH 热路径内联与分配测量、完整备份与离线恢复演练、线上安全与高并发压测结论。

---

## 下一步行动

待 **GPT 6.3 Astra** 复核本轮修订（[07-astra-pr1-review-response.md](./docs/07-astra-pr1-review-response.md) & [ASTRA_REVIEW_BRIEF.md](./docs/ASTRA_REVIEW_BRIEF.md)）且项目主签字确认修订后的 **ADR-001 ~ ADR-005** 后，立即在隔离测试目录启动 **Phase 0A（上游冻结 + 26.2 隔离启动/存盘重启/备份恢复基线）**，暂不改动任何正式服存档、插件或默认调度器。
