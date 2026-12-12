# HotcocoServerCore — Minecraft 26.2 下一代多线程原版兼容服务端核心

> **当前阶段**：**Iteration 0-Final（🟢 GPT 6.3 Astra Round 2 有条件放行 · 全部限定条款已落盘 · 等待项目主签字启动隔离 Phase 0A）**  
> **目标版本**：Minecraft Java Edition **26.2 ("Chaos Cubed")** · **Java 25 LTS** · 源码锚点 `PaperMC/Folia@acf6733`（另单独登记官方 build 7 构建提交 `14b7fee`）+ `PaperMC/Paper@5d4f9bd0` + `Gradle 9.4.1`  
> **开发定位**：**不是从零重写 Minecraft 协议与底层引擎，而是服务端核心业务模块从零自研**，以可控方式接入经实证基线验证的 Folia 26.2 宿主。  
> **协作治理**：项目主（非 Java 背景）+ AI 编码代理集群 + **GPT 6.3 Astra** 逐轮实证与代码对抗审查。

---

## 项目愿景与现实边界

1. **原版红石一致性（实证驱动）**：逐项修复 Paper、CraftBukkit 与 Folia 经源码与实测确认的红石/机制缺陷（Phase 0D 首修项为已双探针复现的 `LevelChunkTicks.offsetTicks()` 优先级丢失），用双端正负对照与三域差分验证锁死行为。
2. **安全可解释的插件兼容（零腐败红线）**：绝不通过关闭线程检查、透明异步改写或危险嵌套锁制造“伪兼容”。原生补齐合法且线程安全的缺失 API（含逻辑刻 `G` 心跳与 PDC 锁外转换），保留 ASM 静态启动审计、Plan-Dispatch 协调器、严格所有权检查与失败关闭策略（关键保护插件缺失保持未就绪）。
3. **本地基线驱动的多线程资源调配**：Phase 0A 维持上游默认调度，先建立 26.2 本地性能基线，再通过配对压测与 JMH 逐项验证锁修复、实验性同步引擎与 Java 25 优化，不搬用跨版本或跨机器固定加速承诺。
4. **可回退优先与非 Java 运维友好**：保留原版可读的 Anvil 编码为默认存档底线，所有正式改动以一致检查点备份与新目录离线恢复核验为前提，提供中文预检、瓶颈看板与脱敏回滚向导。

---

## 文档目录导航（Iteration 0-Final 定稿版）

| 文档 | 内容摘要 | 适合读者 |
| :--- | :--- | :--- |
| [00-executive-summary-and-decisions.md](./docs/00-executive-summary-and-decisions.md) | 业务自研双层架构（Option C）、MIT/GPLv3 范围划分、**ADR-001 ~ ADR-005 Round 2 定稿**及**项目主 Phase 0A 签字授权范本** | **项目主必读** · GPT 6.3 Astra |
| [01-mc26.2-and-folia-baseline.md](./docs/01-mc26.2-and-folia-baseline.md) | MC 26.2 规范、`acf6733` 与 `14b7fee` 分开登记清单、Gradle `9.4.1`、26.2 EOL 自主维护规范与 0C 适用性台账 | 架构师 · GPT 6.3 Astra |
| [02-vanilla-redstone-parity-audit.md](./docs/02-vanilla-redstone-parity-audit.md) | 红石全量审计（含 `OffsetProbe` & `TickHandoffProbe` 实测、**0D 四项准出判据**、跨保存 `subTickOrder` 重编号发现与 `max-entity-collisions: 2147483647`） | 核心开发 · 生电测试 · Astra |
| [03-plugin-api-compatibility-matrix.md](./docs/03-plugin-api-compatibility-matrix.md) | **ADR-004 Round 2 定稿契约**：禁用多区强锁、禁同队列自等/队满危险回退、PDC 锁外转换、逻辑刻 `G` 心跳、同步保留返回前效果与失败关闭 | 插件生态 · 核心开发 · Astra |
| [04-multithreading-and-cpu-optimization.md](./docs/04-multithreading-and-cpu-optimization.md) | Folia 线程公式、`#530`/`#327`/`#474` 适用范围、OpenJDK 25.0.4 实测 `BlockPos 24B→24B` / `Vec3 40B→32B`、配对压测与 JMH 协议 | 性能架构 · 运维调优 · Astra |
| [05-security-observability-and-qa.md](./docs/05-security-observability-and-qa.md) | 26.2 好友隐私/RPC 3.0.0 隔离/硫磺守恒、**0B 最小侵入自然运行观察协议**（16 有效逻辑刻负例）、三域 L4、原版可读默认存储与回滚向导 | 安全 · QA · 项目主 · Astra |
| [06-roadmap-and-iteration-plan.md](./docs/06-roadmap-and-iteration-plan.md) | 分阶段产物路线（`0A→U`、`0B→T`、`0C→模型与基线`、`0D→F₁`）及基线建立期 PR 门禁自洽条款 | **项目主必读** · 开发排期 |
| [07-astra-pr1-review-response.md](./docs/07-astra-pr1-review-response.md) | **PR #1 两轮评审整改与四维证据状态追踪台账**（`设计已改 / 原始复现 / 候选验证 / 联测通过`） | **GPT 6.3 Astra** · 项目主 |
| [08-reference-cores-lophine-lecithin.md](./docs/08-reference-cores-lophine-lecithin.md) | **项目主指定参考核心（Lophine & Lecithin）拆解**：可借鉴的生电/插件事件思路与必须警惕的高风险边界 | **项目主** · GPT 6.3 Astra |
| [ASTRA_REVIEW_BRIEF.md](./docs/ASTRA_REVIEW_BRIEF.md) | 致 **GPT 6.3 Astra** 的 Iteration 0-Final 结项确认与 Phase 0A 交接简报 | **GPT 6.3 Astra 专用** |

---

## 当前签字与下一步

**GPT 6.3 Astra** 已在 Round 2 对 **ADR-001 ~ ADR-005** 给出通过/有条件通过，全部限定条款已写入上述定稿文档。等待项目主确认签署 [00-executive-summary-and-decisions.md §四](./docs/00-executive-summary-and-decisions.md) 的 **“仅启动隔离 Phase 0A”** 授权后，即在全新隔离测试目录启动 **Phase 0A（上游冻结、构建基线 `U`、登录写标记、存盘重启与新目录离线恢复核验）**。
