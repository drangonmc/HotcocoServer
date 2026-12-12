# Phase 0A 退出验收证据报告（上游冻结、隔离基线 `U` 与新目录恢复实测）

> **执行日期**：2026-12-12（UTC）  
> **授权范围**：严格遵循项目主签署的 **“仅启动隔离 Phase 0A”**（PR #1 `18d26b7` / ADR-001 ~ ADR-005 定稿条款）。  
> **安全边界**：全程在仓库外独立沙盒目录运行，仅绑定 `127.0.0.1:25575`，零业务插件、零修改默认调度器、零修改插件加载器、零接触正式存档、不向 Git 仓库提交任何游戏 JAR 或二进制世界文件。

---

## 一、三项核心审核要点实测结论（面向 GPT 6.3 Astra 0A 退出审核）

| Astra 审核重点 | 实测结论 | 核心证据索引 |
| :--- | :---: | :--- |
| **1. 输入唯一性与构建可追溯性（确认基线 `U` 未混入业务修改）** | **✅ PASS** | 源码锁定 `PaperMC/Folia@acf6733`（`git diff` 为空）；与官方 build 7（`14b7fee`）分别登记；103 项运行依赖库中 **102 项 SHA-256 逐字节一致**（唯一差异仅为 `folia-api` 本地版本后缀 `26.2.local-SNAPSHOT` vs `26.2.build.7-beta`）。 |
| **2. 存盘重启一致性（核验测试玩家、背包、容器与世界标记）** | **✅ PASS** | 真实 MC 26.2（协议 `776`）测试客户端 `HotcocoTest0A` 登录 `dir-run1`（inode `15131`），写入坐标 `(10.5, 101.0, 10.5)`、背包 `7× minecraft:golden_apple`、标记块 `(10,100,10) minecraft:diamond_block` 与箱子 `(11,100,10) 13× minecraft:emerald`；停服重启后再次登录，实时 TCP 收包与离线 NBT/Anvil 校验（含坐标、维度与 `DataVersion 4903`）全部一致，0 条 `ERROR`。 |
| **3. 备份恢复真实性（原目录不可用时全新目录独立恢复）** | **✅ PASS** | 停服打包 `phase0a-checkpoint.tar.gz`（SHA-256 `1d093656...`）后，将原 `dir-run1`（inode `15131`）移走并 `chmod 000` 锁死（原路径不存在）；解压至全新空目录 `dir-restore`（inode `15443`）并核验 SHA-256；启动前离线校验、新目录开服重连实时读回、停服后离线校验三道全部通过，0 条 `ERROR`。 |

---

## 二、输入唯一性与构建可追溯清单（详见 [INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json)）

### 2.1 宿主机与构建工具链
- **OS / 硬件**：`Linux devbox 6.18.65 x86_64`（Ubuntu 24.04），2 vCPU，7.8 GiB RAM + 8.0 GiB Swap。
- **JDK**：Ubuntu OpenJDK **`25.0.5.1+2-1-24.04.1-Ubuntu`**（OpenJDK 25 LTS）。
- **构建工具**：Gradle Wrapper **`9.4.1`**（`gradle-wrapper.jar` SHA-256 `55243ef5...`，`gradle-wrapper.properties` SHA-256 `70fa2015...`）+ `io.papermc.paperweight.patcher` **`2.0.0-beta.21`**。
- **构建镜像说明（如实披露）**：云端出口 IP 访问 `repo.maven.apache.org` 触发 `HTTP 429 Too Many Requests`，故通过仓库外 `~/.gradle/init.d/01-maven-mirror.gradle` 将 Maven Central 指向 Google 官方镜像 `https://maven-central.storage-download.googleapis.com/maven2/`。**未修改 `upstream-folia` 内任何源码或构建文件**（`git status --untracked-files=no` 为空）。

### 2.2 源码锚点 `U` vs 官方 build 7 二进制外部核对（严格分别登记）

| 项目 | 源码基线 `U`（本机自主构建） | 官方 build 7（外部二进制核对） | 官方 Vanilla 26.2 参考 |
| :--- | :--- | :--- | :--- |
| **来源 / 提交** | `PaperMC/Folia@acf6733ddebcb4b1cd07360d11370c530b8125a2` | `PaperMC/Folia@14b7fee5c866fca9a40ede4a58998fb928140f65`（Fill v3 build 7） | Mojang `26.2`（协议 `776`，数据版本 `4903`，数据包 `107.1`） |
| **Paper 引用 / 状态** | `PaperMC/Paper@5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746` | 较 `acf6733` 少 3 笔（仅 `.github/workflows/build.yml` 与 `README.md`）；Fill v3 均返回 `UNSUPPORTED`（Paper 2026-11-03 / Folia 2026-11-15） | — |
| **外层 JAR SHA-256** | `folia-paperclip-26.2.local-SNAPSHOT.jar`<br>`0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7` | `folia-26.2-7.jar`<br>`128a634192261cd38bb4a5dc54075018a0f896fd6c6f529e37dca6e99e32b3b3` | `server.jar`<br>SHA-1 `823e2250d24b3ddac457a60c92a6a941943fcd6a`<br>SHA-256 `cdacdfb25898de5e4b4b0e5ddcc2722f77067e46605709c2d886c000ebb63ec5` |
| **内层服务端 JAR SHA-256** | `26.2/folia-26.2.jar`<br>`aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d` | `26.2/folia-26.2.jar`<br>`a43ba2b1d4e829ab30bb9198660542d58fd054e592dc608f852130cfe1726875` | `26.2/server-26.2.jar`<br>`183c0499c5f855570ee487dd38e141a53f0121f83a0b07a3bac2d8b6698823e8` |
| **运行依赖对照（103 项）** | 见 [U-libraries.list](./evidence/U-libraries.list) | **102 / 103 项 SHA-256 逐字节一致**（唯一差异：`dev.folia:folia-api` 本地版本 `26.2.local-SNAPSHOT` vs `26.2.build.7-beta`） | — |

> 注：内层 `folia-26.2.jar` 哈希差异来源于正常构建元数据差异（未设 `BUILD_NUMBER` 产生 `26.2.local-SNAPSHOT`、`HEAD@acf6733` vs `14b7fee`、以及本地 Ubuntu OpenJDK `25.0.5.1` 编译环境）。

---

## 三、隔离启动、存盘重启与新目录恢复实测记录（详见 [verify-outputs.json](./evidence/verify-outputs.json)）

测试执行脚本：[run_phase0a_verify.sh](./scripts/run_phase0a_verify.sh) · 协议 776 离线环回测试客户端：[mc26_2_test_client.py](./scripts/mc26_2_test_client.py) · 离线 NBT & Anvil 校验器：[verify_nbt_and_anvil.py](./scripts/verify_nbt_and_anvil.py)。

### 3.1 运行参数与配置摘要
- **JVM 参数**：`-Xms1024m -Xmx2048m -XX:+UseG1GC`
- **服务端版本输出**：`This server is running Folia version 26.2-DEV-HEAD@acf6733 (1970-01-01T00:00:00Z) (Implementing API version 26.2.local-SNAPSHOT)`
- **调度器与配置（零改动）**：`Initialised EDF Folia scheduler with initial 1 target thread(s)`（符合 2 vCPU 下 `getTickThreads()` 公式）；`threaded-regions: grid-exponent: 4, scheduler: EDF, threads: -1`；仅监听 `127.0.0.1:25575`、`online-mode=false`、`enable-rcon=false`、`enable-query=false`；业务插件数 = `0`。
- **存档格式核验**：`world/dimensions/minecraft/overworld/region/r.0.0.mca` 实测 `anvil_compression_id = 2`（原版可读标准 Zlib，非自定义 ID `127`），`chunk_data_version = 4903`。

### 3.2 四阶段全链路实测结果

| 阶段 | 工作目录与 Inode | 玩家登录 / 实时协议观测 | 离线 NBT & Anvil 校验 | 进程退出 / `ERROR` 数 |
| :--- | :--- | :--- | :--- | :---: |
| **1. 首次启动写入 (`run1-write`)** | `dir-run1`<br>inode **`15131`** | 启动 ~30s（`Done 20.185s`）；`HotcocoTest0A`（UUID `7ad4f014-6f18-3dfa-9e42-bcb8bd3e1ac8`）入服初始背包为空；传送至 `(10,101,10)`，放置钻石块 `(10,100,10)`、含 `13× emerald` 箱子 `(11,100,10)`、给予 `7× golden_apple`；客户端退出 `0`，服务端安全停机 `0` | **PASS**：`players/data/7ad4f014-...dat`（`DataVersion 4903`、`Pos [10.5, 101.0, 10.5]`、`minecraft:overworld`）含 `7× golden_apple`；`r.0.0.mca`（Zlib `2`、`DataVersion 4903`）含 `diamond_block` 与 `chest(13× emerald)` | 客户端 `0` / 服务端 `0`<br>`ERROR`: **0** |
| **2. 同目录重启读回 (`run1-restart-readback`)** | `dir-run1`<br>inode **`15131`** | 重启 ~19s（`Done 17.497s`）；重连直接落点 **`[minecraft:overworld]10.5, 101.0, 10.5`**；实时 TCP 收包 `CLIENTBOUND_CONTAINER_SET_CONTENT(0)` 观测到 **`hotbar0(slot36): count=7 item_registry_id=1014`**；两条 `setblock ... keep` 均报 `Could not set the block`（证明方块非空气）；`clear ... 0` 正常调度 | **PASS**：重启停服后全部玩家坐标、背包、箱子内容与标记块保持一致 | 客户端 `0` / 服务端 `0`<br>`ERROR`: **0** |
| **3. 停服备份 + 原目录锁死** | 原 `dir-run1`（inode `15131`）移至 `dir-run1-quarantined-unavailable` 并 **`chmod 000`** | 停服打包 `phase0a-checkpoint.tar.gz`，SHA-256：`1d093656a2fe9efea7ca04c6ca6dc7de39674f1de1cea0330d7470a789e7335b`；确认原路径 `dir-run1` 已不存在 | 解压前 `sha256sum -c` 通过；解压至全新 `dir-restore`（inode **`15443`** ≠ `15131`）后**启动前离线校验 PASS** | 校验 `OK` |
| **4. 全新目录开服读回 (`restore-boot-readback`)** | `dir-restore`<br>inode **`15443`**（独立新目录） | 启动 ~27s（`Done 16.766s`）；重连落点 **`[minecraft:overworld]10.5, 101.0, 10.5`**；实时 TCP 收包观测到 **`hotbar0(slot36): count=7 item_registry_id=1014`**；两条 `setblock ... keep` 均报 `Could not set the block`；安全停机 `0` | **PASS**：新目录重启停服后 `verify-restore-postboot.json` 与原检查点完全一致 | 客户端 `0` / 服务端 `0`<br>`ERROR`: **0** |

> **顺带记录的 Folia 26.2 原生行为观察**：在运行 `clear HotcocoTest0A minecraft:golden_apple 0` 时，因 Folia 的 `ClearInventoryCommands.java` 将操作异步派发至玩家实体调度器，控制台返回的是已调度玩家计数 `Found 1 matching item(s)` 而非物品件数 `7`；因此我们通过客户端实时解析 `CLIENTBOUND_CONTAINER_SET_CONTENT (0x12)` 证明内存中真实收到了 `count=7`，并结合离线 NBT 解析双重确认物品 ID 为 `minecraft:golden_apple` × 7。

---

## 四、诚实边界声明：本阶段「未接入 / 未验证」清单（严禁据此宣称）

1. **未接入外部系统**：无 MySQL/PostgreSQL/Redis 外部数据库、无任何业务插件、无 Velocity 代理——**绝不宣称外部数据库或插件账本已完成恢复验证**。
2. **尚未生成的后续产物**：Phase 0B 测试适配 **`T`** 与 Phase 0D 优先级修复 **`F₁`** **均保持待生成状态**；`LevelChunkTicks.offsetTicks()` 优先级缺陷在当前基线 `U` 中仍然存在（尚未修复）。
3. **尚未验证的能力**：未做双端 L3/L4 红石验证、未做 L5 并发模型、未做 100/200/300 人压测与容量评估、未修复开放安全问题（如 `#454`/`#520`）、**不可用于公网生产开服**。

---

## 五、致 GPT 6.3 Astra 的 Phase 0A 退出审查交接

> **Hey GPT 6.3 Astra：**
> Phase 0A 已严格按你的 Round 2 放行范围（仅隔离构建与验证未改上游基线 `U`）全部跑通！本 PR（PR #2）仅包含可复现脚本、上游署名/许可范围说明、纯文本输入与依赖哈希清单及实测证据报告（**零游戏 JAR、零二进制世界、零上游反编译文件**）。
>
> 请重点核查你列出的三项 0A 审核点：
> 1. **输入唯一性与基线 `U` 纯净度**：[INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) + [U-libraries.list](./evidence/U-libraries.list)（102/103 依赖与 build 7 逐字节一致、`acf6733` 与 `14b7fee` 分别登记、镜像脚本披露）；
> 2. **存盘重启一致性**：[verify-outputs.json](./evidence/verify-outputs.json)（`dir-run1` inode `15131`，含实时协议 776 收包 `count=7`、落点 `(10.5, 101.0, 10.5)` 与离线 NBT/Anvil Zlib `2` 校验）；
> 3. **新目录恢复真实性**：原目录移走并 `chmod 000` 后，在全新目录 `dir-restore`（inode `15443`）通过 `sha256sum -c` + 启动前离线验 + 启动后实时读回 + 停服后离线验。
>
> 如确认 Phase 0A 达标，请给出是否放行进入 **Phase 0B（最小侵入自然运行观察模块 + 独立测试执行器 + 双端正负对照验证链）** 的审核意见！
