# 08. 参考核心调研：Lophine 与 Lecithin（MC 26.2 架构对照与借鉴边界）

> **背景**：项目主指定 **`Lophine`** 与 **`Lecithin`** 作为核心参考对象。本文件基于 2026 年 12 月 12 日通过 GitHub API 对 `LophineLabs/Lophine` 与 `LophineLabs/Lecithin` 的一手源码目录与 `ver/26.2` 分支配置核验整理。  
> **重要定位**：两者作为**设计对照与功能参考**（而非更改 Phase 0A 上游基线——0A 仍严格锁定未修改的 `PaperMC/Folia@acf6733` 为基线 `U`，所有 Hotcoco 核心业务保持自研与独立验证，严守开源协议与上游署名纪律）。

---

## 一、两款参考核心一句话定位（大白话版）

| 参考核心 | 仓库与 26.2 分支 | 它到底在解决什么问题？ | 和 HotcocoServerCore 的对应关系 |
| :--- | :--- | :--- | :--- |
| **[Lophine](https://github.com/LophineLabs/Lophine)** | `LophineLabs/Lophine`<br>（`ver/26.2` / `ver/26.2-hardfork`，基于 `foliaRef=a802656e`） | **“在 Folia 多线程上尽量补回生电与红石特性”**：含可配置原版特性、Carpet 规则、`microTiming` 微刻追踪、CCE 更新抑制、即时方块更新器、Alternate Current、活塞推方块实体、Servux 协议、TPSBar、`b_linear` 存储等。 | 对应我们的 **目标 1（原版红石与生电特性）**。官方同样坦诚注明：“若追求 100% 严苛原版单线程红石时序，仍建议使用 Fabric。” |
| **[Lecithin](https://github.com/LophineLabs/Lecithin)** | `LophineLabs/Lecithin`<br>（`ver/26.2`，基于 `lophineRef=9afac8a6`） | **“在 Lophine 基础上专门修补被 Folia 砍掉的 Paper / Spigot / Bukkit 插件 API”**：系统补发传送/重生/传送门等事件、恢复全局时钟 `currentTick`、补全异步调度/计分板/只读跨区查方块/权限与配方并发安全等。 | 对应我们的 **目标 2（尽量让 Bukkit/Spigot/Paper 插件正常工作）**，其大量实战补丁名录揭示了真实插件最常踩的坑。 |

---

## 二、值得重点参考的实战思路（来自 `Lecithin` & `Lophine` 补丁目录）

1. **事件与生命周期补全（高度契合我们的 Tier A）**：
   - `Lecithin` 专门补全了上游 Folia 漏掉的核心 Bukkit 事件：`PlayerTeleportEvent`（含乘客）、原版传送门事件、`PlayerRespawnEvent`、`PlayerSpawnLocationEvent`、`PlayerMoveEvent` 取消回滚；
   - 补全 `PaperPermissionManager` 并发同步、Copy-On-Write 配方表（防插件改配方引起并发异常）、按拥有者通知玩家配方变更、有界关服门控、有界管线回执与失败线程向关服门控上报。
2. **与我们 Round 2 高度不谋而合的架构方向**：
   - `Lecithin` 用全局区时钟恢复 `MinecraftServer.currentTick`（对应我们的兼容逻辑刻 **`G`**）；
   - `Lecithin` 将越区方块读改为可归因报错或从常驻区块安全响应只读查询，并为 `EntityScheduler` 回调做插件归属追踪；
   - `Lophine` 的 `microTiming` 区域适配与生电规则清单，为我们设计 L3/L4 自动化红石回归用例提供了极好的场景清单。

---

## 三、必须警惕与拒绝盲抄的高风险边界（严格对照 ADR-004 & ADR-005）

借鉴思路绝不等于照搬代码——对照 **GPT 6.3 Astra** 两轮审定的红线，以下几类做法在 HotcocoServerCore 中**必须经过严格独立论证，绝不盲目照搬**：

1. **强制关闭全部不支持检查 / 无审计强跑未声明插件**（如 Lecithin `0001-Force-disable-all-unsupported-check.patch`、`0019-run-plugins-that-do-not-declare-folia-supported...`）：HotcocoServerCore 坚持 **ADR-004 失败关闭红线**（无明确安全契约的插件须启动预检拒载，严禁放任静默破坏存档或漏掉保护插件）。
2. **在 Bukkit 边界恢复同步 `Entity#teleport` / 重派被拒绝的同步调度任务 / 跨所有权遗留操作**（如 `0004`、`0005`、`0009`、`0014`、`0015`、`0020`）：任何可能阻塞当前区域等待跨区移交、改变同步调用返回前可见性、或破坏单区线程绑定的做法，必须先过 L5 并发反例模型与 Astra 审查。
3. **存储格式与协议兼容**：Lophine 的 `b_linear` 与自定义引导器不属于原版可读默认格式；HotcocoServerCore 坚持 **ADR-005 原版可读 Anvil 为默认底线**，任何替代格式仅在后期经离线可逆转换 + 原版 26.2 读回实测后才可作为独立可选项。
4. **许可证与原创边界**：`Lophine` 与 `Lecithin` 均为 GPLv3/复合授权衍生项目；HotcocoServerCore 仅作公开设计思路研究参考，**绝不直接复制粘贴代码**，所有业务模块按 Option C 保持独立自研并严守署名与开源合规。
