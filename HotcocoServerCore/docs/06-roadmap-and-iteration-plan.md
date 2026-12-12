# 06. 分阶段实证迭代路线图与 AI + GPT 6.3 Astra 治理规范（R2 修订版）

> **R2 核心调整**：全面采纳 **GPT 6.3 Astra** 审定的 **Phase 0 四小步交付顺序（`0A` 上游冻结 → `0B` 测试链 → `0C` 风险前置 → `0D` 首个独立修复 `offsetTicks`）**；明确锁定构建工具链为 **`Gradle 9.4.1` + `paperweight 2.0.0-beta.21` + OpenJDK 25 LTS**；将“30 行”调整为单接线点审查阈值并允许高频原生类留在 `hotcoco-host`；在每轮里程碑中明确写出 **“应交付的证据”** 与 **“不能据此宣称什么”**。

---

## 一、修订后的双层模块化工程结构（Option C · R2）

待 **GPT 6.3 Astra** 复核通过且项目主签字确认 **ADR-001 ~ ADR-005** 后，按以下清晰边界建仓（Layer 1 保留 MIT，Layer 2 遵守 GPLv3 + 上游逐文件例外与版权台账）：

```text
HotcocoServerCore/
├── README.md
├── LICENSE-GPLv3                         # Layer 2 宿主与补丁 GPLv3 协议范围说明
├── NOTICE-UPSTREAM.md                    # Paper / Folia / 上游逐文件署名与变更台账
├── docs/                                 # 调研、ADR、评审响应与架构文档
├── hotcoco-spi/                          # [Layer 1 · MIT · 零NMS/Bukkit] 稳定策略与契约接口
├── hotcoco-scheduler/                    # [Layer 1 · MIT · 纯Java 25] 排队/预算策略、交接状态机、版本与操作号
├── hotcoco-redstone-core/                # [Layer 1 · MIT · 纯Java 25] 时钟换算、不可变红石策略与规则判定
├── hotcoco-compat-audit/                 # [Layer 1 · MIT · 纯Java 25] ASM 静态审计规则、白名单校验与执行分类
├── hotcoco-telemetry/                    # [Layer 1 · MIT · 纯Java 25] 有界轮转指标聚合、内存预算追踪与脱敏导出
├── hotcoco-oracle/                       # [Layer 1 · MIT · 纯Java 25] A/B/C 三域差分判定引擎与反例规范化器
├── hotcoco-verification/                 # [验证套件] ArchUnit、L2 清单、Vanilla/候选端 L3/L4 驱动、Lincheck/JMH
└── hotcoco-host/                         # [Layer 2 · GPLv3 · Paperweight 2.0.0-beta.21 · Gradle 9.4.1]
    ├── build.gradle.kts                  # 锁定 Folia@acf6733 & Paper@5d4f9bd0
    ├── hotcoco-api/
    └── hotcoco-server/
        ├── src/main/java/                # 宿主原生高频 Java 类（活塞/邻居栈/区域所有权/事件派发/快照提取等）
        ├── minecraft-patches/            # 每文件极简补丁（单接线点 >30 行触发审查并附顺序回归）
        └── paper-patches/
```

---

## 二、Phase 0 四阶段实证交付顺序（Iteration 1 核心任务）

**硬性原则**：全部在**隔离测试目录**执行，暂不切换默认调度器、暂不开启旧插件改写、暂不修改正式存档格式、暂不对外公网发布。

| 阶段 | 必须交付的可复核证据 | 严禁据此宣称的内容 |
| :--- | :--- | :--- |
| **Phase 0A：上游冻结与可恢复基座** | ① 精确锁定 `Folia@acf6733`、`Paper@5d4f9bd0`、`Gradle 9.4.1`、`paperweight 2.0.0-beta.21`、OpenJDK 25 LTS、依赖锁与全部产物 SHA-256；② 产出三组隔离对照产物（纯上游 / 仅测试适配 / 后续逐项修复）；③ 完成隔离启动、测试账号进退、存盘重启、一致检查点备份与**新目录离线恢复核验**演练；④ 保留未修改原始 Folia 26.2 为独立基线。 | ❌ 不能宣称已完成安全修复或可开放公网生产服。 |
| **Phase 0B：双端正负对照验证链** | ① **L1**：ArchUnit 跨层与非阻塞等待规则、ErrorProne/NullAway、严格 `TickThread` 断言；② **L2**：同提交 Paper、原始 Folia、候选端各自的 `discovered/executed/skipped/failed` 明细表与禁用命令断言；③ **L3**：分离的 Vanilla 26.2 驱动与候选端专用控制器，**正对照通过 + 故意破坏负对照按预期失败**；④ **L4**：受控模式下的 Vanilla 10× 自比、候选自比、A/B/C 首差报告，且注入断线/+1 刻/反转优先级验证判定器自身必报错（0 用例或旧 XML 必失败）。 | ❌ 不能宣称“旋转 400 次等于验证 400 种机制”，不能宣称可取消同步事件适合放刻尾执行。 |
| **Phase 0C：并发风险前置与本地基线** | ① **L5**：最小化所有权、拓扑交接、两区反向插件回调、队列满、Future 重入与失败恢复模型测试；② **L6**：本机 26.2 空载、固定负载、热点基线与 JMH 5 组对比框架（原始/直连/单 SPI/多 SPI/装箱反例）；③ 对去重后的 26.3 独立候选回移（`#497`/`#536`/`#495`）与开放问题（`#454`/`#520`）逐项附**修改前失败 → 修改后通过**证据。 | ❌ 不能宣称“有限测试证明零死锁”，不能用外服或 26.3 DEV 跑分（如 `#530` 31–36%）代替本项目本地容量基线。 |
| **Phase 0D：首个独立红石修复** | ① **首修 `LevelChunkTicks.offsetTicks()` 优先级保留**（5 参构造 + `nextTickForContainer` + 去重 + 卸载再读 + 方块/流体双路径），在真实合并/拆分与重启下验证 0/+7/-7、全部 7 档优先级与同刻序；② 随后**单独一笔 PR** 处理 `redstoneUpdateInfos` 合并稳定归并排序与 `60/61` 刻临界测试。 | ❌ 证明修复此缺陷**无需**先重写整个调度器；亦不能据此宣称全部红石已 100% 等价。 |

---

## 三、后续迭代路线（数据驱动，逐项压测解禁）

### Iteration 2（红石主干修复 + 26.2 新特性核验 + 观测/预检上线）
- **观测与运维落地**：落地 `hotcoco-telemetry`（有限轮转直方图 + 内存各队列预算监控 + 脱敏本地故障包 + 启动前中文预检 + 停机一致检查点回滚向导），默认关闭并严格隔离 RPC 3.0.0 管理面，落实 26.2 好友隐私边界。
- **红石逐项修复与验证（每项独立 PR + 先败后过）**：
  - 精确化 Patch `0004` 边界观测与正负坐标 24/25/26 格临界测试（不删守卫）；
  - 仅在有效监听器集为空且注册版本一致时启用 `BlockPhysicsEvent` 快路径旁路；
  - 逐项核验 `Entity.handlePortal()`、`PistonBaseBlock`、Lithium 风格漏斗缓存、26.2 硫磺魔方状态守恒、强效硫磺 ↔ 幽匿时钟、末影珍珠与传送门完整对照矩阵（禁止整套强覆全局 `unsupported-settings`，修正 `max-entity-collisions` 对照 `2147483647`）；
  - 逐项在本地 26.2 量化 `#530` / `#291` / `#474` / `#327` 与 Netty Flush 合并后再提交对应优化 PR。

### Iteration 3（实验性同步引擎原型与 100/200/300 人配对压测）
- 在严格保留 `STATE_TRANSIENT`、修复时钟原点并实现“封口 → 移交 → 发布”协议的前提下，落地**默认关闭**的全局锁步屏障原型（`BARRIER_SYNC`）。
- 执行 **100 / 200 / 300 人 × 三种分布 × 80ms 延迟注入** 的配对回放压测，同时只读采集跨区因果图分量、寿命与合并频率。
- 向项目主提交实测决策卡，依据数据正式裁决 ADR-002 的默认模式，以及是否需要立项评估局部子集群屏障。

### Iteration 4（`hotcoco-compat` R2 落地：静态审计 + Tier A 补齐 + 失败关闭）
- **Tier A**：保留逻辑刻计时源的异步 `BukkitScheduler` 桥接、`createWorld`/`unloadWorldAsync`、线程安全 Scoreboards/Teams/BossBars、Map 与 World PDC 锁、`ServerPreShutdownEvent`（修 `#353`）、补齐 `CraftPlayer.getHandle()` 所有权检查。
- **Tier B & C**：上线启动期 ASM 静态审计（透明异步改写白名单初始为空，`UNKNOWN` 不升权）、非阻塞预声明多区域协调器（取代 `tryLock`）、`DEFERRED_ISOLATED_QUEUE`（仅可延后不可变数据）、`BARRIER_MAINTENANCE_ONLY` 与 `FAIL_CLOSED_REJECTED` 中文预检拒载页；通过 L5 反向自定义事件与重入对抗测试。

### Iteration 5（性能压榨与可选高阶能力 — 全部受前置验证门禁约束）
- 逐项独立验证并合入 Tier 1 候选优化（Affinity 调度、两阶段只读快照实体追踪、条件受限的共享不可变广播序列化、引用计数安全关闭的文件句柄缓存、`crumple`/Netty 4.2/Vector API/Leyden AOT），每项附带 JMH 与全服压测对比。
- 仅在一致检查点备份恢复稳定通过多次演练后，再按需评估：离线可逆转换的替代存储格式、明确停写优先的故障隔离、以及带旧世代写权撤销证明的跨服 Transfer Packet 滚动切服。

---

## 四、风险分级 PR 门禁与 GPT 6.3 Astra 审查规范

| 风险级别 | 涉及范围 | 强制 CI 门禁 | 放行与证据要求 |
| :--- | :--- | :--- | :--- |
| **Tier 0** | 文档、配置 Schema、脱敏日志/只读看板 | L1 + L2 差异表 | Astra 快速审计 |
| **Tier 1** | 红石修复、Tier A API、协议安全、26.2 机制 | L1 + L2 + 双端 L3（正+负）+ L4（对应 A/B/C 域） | Astra 深度审查 + 项目主中文决策卡 |
| **Tier 2** | 调度器、拓扑/屏障、锁与缓存、ASM 审计、Netty、存储 | **全套 L1–L6**（含 L5 对抗模型 + JMH + 本地配对压测） | Astra 对抗式并发审计 + 隔离环境浸泡演练 |

### 每轮 PR 证据包必备条款（Astra 红线）
1. **先失败、后通过**：修复类 PR 必须附带修复前精准复现失败记录与修复后通过记录；修复与性能优化必须拆分 PR。
2. **禁止作弊与静默跳测**：任何弱化断言、提前 `return`、复用旧报告、省略负对照的行为直接一票否决。
3. **补丁阈值审查**：单个 `.patch` 接线点超 30 行必须附原地控制流说明与顺序回归；绝不为满足行数拆碎原子操作。
4. **诚实边界声明**：每份 PR 摘要必须显式列出 **“已验证清单”** 与 **“当前未验证 / 不能据此宣称的清单”**，并附一页白话中文决策卡给项目主。
