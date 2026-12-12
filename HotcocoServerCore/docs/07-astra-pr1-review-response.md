# 07. GPT 6.3 Astra PR #1 首轮评审逐项整改闭环台账

> **评审基线**：PR #1 提交 `ba7aaf4` · 评审包 `HotcocoServerCore-PR1-ba7aaf4-Review.zip`（Microsoft OpenJDK 25.0.4+7 LTS / Folia 26.2 build 7 `14b7fee` / Official Vanilla 26.2）  
> **本轮复核状态**：已对照 `PaperMC/Folia@acf6733` 与 `PaperMC/Paper@5d4f9bd0` 源码二次核实全部引用行，并完成 **6 项 P0、2 项 P1、8 项架构裁决、实测勘误与 ADR-001 ~ ADR-005** 的全量文档修订。

---

## 一、6 项 P0 + 2 项 P1 逐项闭环表

| 级别 | Astra 发现摘要 | 我们二次源码核验结论 | R2 整改落地位置与具体变更 | 状态 |
| :---: | :--- | :--- | :--- | :---: |
| **🔴 P0-1** | `offsetTicks()` 优先级丢失已在真实 Folia 26.2 build 7 JAR 复现（`+7`/`-7` 偏移 6/7 档退化为 `NORMAL`，同刻 `HIGH`/`NORMAL` 顺序反转） | 确认复现结果完全准确；同时核对 `nextTickForContainer`、重复去重、卸载再读、方块/流体双路径及 `DRAIN_ORDER` vs `INTRA_TICK_DRAIN_ORDER` | [02 §4.1](./02-vanilla-redstone-parity-audit.md)、[06 Phase 0D](./06-roadmap-and-iteration-plan.md)：写入实测数据，将其列为 **Phase 0D 首个独立修复**（不以重写调度器为前提），随后单独 PR 修复火把历史归并。 | ✅ 已闭环 |
| **🔴 P0-2** | 原版 `--verify=true` 缺 `--tests` 退出 `-1`；Folia `GameTestServer.tickServer()` 直接抛异常，且 `/test` 与 `/tick` 未注册，原 L3/L4 方案不可直接运行 | 已直拉 `Folia@acf6733` L7410–7413 & L7508 验证 `if (true) throw new UnsupportedOperationException();` 与命令注释禁用 | [01 §2.2](./01-mc26.2-and-folia-baseline.md)、[05 §2.2–2.3](./05-security-observability-and-qa.md)、[06 Phase 0B](./06-roadmap-and-iteration-plan.md)：拆分为原版驱动与候选端专用控制器；加入正负对照、全新 `--universe`、A/B/C 三域差分、反例级规范化与判定器注入自检；同步修正 L2 `0003` 补丁数量口径。 | ✅ 已闭环 |
| **🔴 P0-3** | 全局屏障无法自动保证跨区同刻子刻因果顺序，且严禁直接删除 `STATE_TRANSIENT`；新区域 `redstoneTime=1` 须重设时钟原点 | 已核验 `Folia` 四项不变量、`runTasks` 执行权及 `redstoneTime = 1` 起点 | [00 ADR-002](./00-executive-summary-and-decisions.md)、[02 §5](./02-vanilla-redstone-parity-audit.md)、[04 §2.1](./04-multithreading-and-cpu-optimization.md)：保留上游独立时钟为基线，全局屏障降级为**默认关闭的实验原型**；明文**禁止删除 `STATE_TRANSIENT`**；补齐“封口→移交→发布”协议、时钟原点对齐及 100/200/300 人配对压测门槛；删除“P-Complete”“100% 比特等价”。 | ✅ 已闭环 |
| **🔴 P0-4** | Tier B ASM 自动异步改写破坏同步语义；Tier C 逐插件重入锁存在 AB-BA 死锁，同步事件送刻尾存在屏障死锁；Tier A `BukkitScheduler` 计时单位有误；`tryLock(1–2ms)` 仍能阻塞 | 全部反例数学成立，且已核验 `CraftPlayer.getHandle()` 缺少完整线程检查 | [00 ADR-004](./00-executive-summary-and-decisions.md)、[03 全文重写](./03-plugin-api-compatibility-matrix.md)：**Tier B 透明改写白名单初始为空**；保留逻辑刻计时源；**彻底删除**逐插件嵌套锁、同步事件送刻尾与 `tryLock(1–2ms)`；改为非阻塞预声明协调器 + `DEFERRED_ISOLATED_QUEUE` + `BARRIER_MAINTENANCE_ONLY` + `FAIL_CLOSED_REJECTED`。 | ✅ 已闭环 |
| **🔴 P0-5** | `max-entity-collisions: 0` 会使 Paper 推挤循环提前退出；按世界策略绕过已有 `BlockPhysicsEvent` 监听器会吞掉取消；全局 `unsupported-settings` 无法按世界隔离 | 已直拉 `Paper@5d4f9bd0` `LivingEntity.java.patch` 验证 `if (this.numCollisions >= max) break;`（0 立即 break！） | [02 §3.1–3.2](./02-vanilla-redstone-parity-audit.md)：`max-entity-collisions` 对照修正为 **`2147483647`**；事件旁路收紧为**仅当有效监听器为空且注册版本一致**；取消整套默认配置强覆，标注全局 `unsupported-settings` 不可随预设全服开启。 | ✅ 已闭环 |
| **🔴 P0-6** | 压缩 ID `127` 是 Mojang 自定义标识，原版 26.2 `RegionFile` 返回 `null`，默认 `ANVIL_ZSTD` 破坏原版可读性；故障区域仍持写权时不可承诺其余区 20 TPS；切服须先撤销写权 | 确认 `RegionFileVersion.VERSION_CUSTOM = 127` 原版不识别；确认停写优先与一致检查点恢复必要性 | [00 ADR-005](./00-executive-summary-and-decisions.md)、[05 §3](./05-security-observability-and-qa.md)：**移除默认 `ANVIL_ZSTD`**，默认保留原版可读 Anvil 编码；暂缓自定义压缩、跨服切服与热切核心模式；确立停写优先、一致检查点备份、离线验证回滚向导与每 UUID 最新会话写序。 | ✅ 已闭环 |
| **🟠 P1-1** | `autoSaveMaps`（`#372`）与 `#393` 死亡判断已存在于 26.2（`acf6733`），回移清单需去重；Gradle 实为 `9.4.1` 非 `9.8`；`#454`/`#520` 仍开放；`#540` 不等同补自动保存 | 已直拉 `Folia@acf6733` 验证 `gradle-9.4.1-bin.zip` 与 `autoSaveMaps`（L1985–1992）存在 | [01 §1 & §2.3](./01-mc26.2-and-folia-baseline.md)、[06 §1–2](./06-roadmap-and-iteration-plan.md)：锁定 `Gradle 9.4.1`，将回移表拆分为“已有仅测回归 / 26.3 独立候选 / 需单独审计 `#540` / 开放自研修复 / 本地量化”五类并去重。 | ✅ 已闭环 |
| **🟠 P1-2** | `#530` 的 31–36% 来自 26.3 DEV 特定服样本不能当本项目基线；`#327` 5.26s 看门狗非净写盘耗时；`BlockPos` 实测 `24B → 24B`（仅 `Vec3` `40B → 32B`）；Folia 默认线程公式实为 `(cores/2)/4` | 已直拉 `Folia@acf6733` L5782–5796 验证 `getTickThreads()` 公式；确认 `8+12=20 → 24B` 对齐计算正确 | [04 全文](./04-multithreading-and-cpu-optimization.md)：更正线程公式与 `BlockPos` 实测数据，剔除跨机器固定收益百分比承诺，严格区分外部参考与本项目未验证指标。 | ✅ 已闭环 |

---

## 二、其余补充勘误闭环

- **末影珍珠与传送门表述修正**（[02 §4.4](./02-vanilla-redstone-parity-audit.md)）：明确指出 Moonrise 仍维护按实体 ID 管理的 `ENDER_PEARL_TICKER`，不能断言生存加载全部失效；同时核实原版 `NetherPortalBlock#getExitPortal` 本身未限制非玩家建门（`canCreatePortal` 系 Paper/CraftBukkit 条件），改为分实体/有无门/跨维/登出死亡重启全矩阵对拍。
- **Patch `0004` 精准描述**（[02 §4.2](./02-vanilla-redstone-parity-audit.md)）：修正“25 格内必丢”过宽断言，明确“目标是否加载”与“`±25` 格内 section 是否同属当前区”分开判定，不删守卫，按正负坐标与 24/25/26 格临界实测。
- **强效硫磺时钟表述修正**（[02 §4.3](./02-vanilla-redstone-parity-audit.md)）：准确写出 `PotentSulfurBlockEntity` 读 `getGameTime()` 与 `SculkSensorBlock` 用 `scheduleTick` 红石时间的混合路径，不以时钟差直接推断必错，以实测首差为准。
- **原版入站包顺序修正**（[02 §2](./02-vanilla-redstone-parity-audit.md)）：明确 `MinecraftServer.processPacketsAndTick` 在 `tickServer` 之前处理排队包，非 `ServerLevel.tick` 固定末阶段。
- **26.2 专项安全与非 Java 运维补齐**（[05 §1 & §3.3](./05-security-observability-and-qa.md)）：补全好友列表隐私边界、RPC 3.0.0 预就绪隔离（默认关、4 个健康信号、不排队预就绪请求）、硫磺魔方完整组件预算与守恒、全进程内存预算与可见降载、非 Java 项目主三项运维动作。
- **许可证表述严谨化**（[00 §2](./00-executive-summary-and-decisions.md)）：明确文档 PR 不构成 MIT/GPLv3 违规；清晰界定 MIT（原创）与 GPLv3（衍生宿主及逐文件例外）范围，说明 Paperclip 仅解决交付形式的一部分、不把技术路线写成法律保证。
- **项目主核心定位澄清**（[README.md](../README.md)、[00 §1](./00-executive-summary-and-decisions.md)）：明确项目不是从零重写 Minecraft 底层，而是**服务端核心业务从零自研**，与修订后的 Option C 完全契合。
