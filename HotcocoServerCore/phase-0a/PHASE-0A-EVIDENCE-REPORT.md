# Phase 0A 退出验收证据报告（Phase 0A-R1 补证定稿：基线 `U` 绑定、负对照与新目录恢复）

> **执行日期**：2026-12-12（UTC） · **本轮独立运行 ID**：`phase0a-r1-20261212T1314Z`（上一轮 `e7e9295` 沙盒目录 `runs/phase0a-run` 完整保留未删）  
> **授权范围**：严格遵循项目主签署的 **“仅启动隔离 Phase 0A”**（PR #1 `18d26b7`）及 **GPT 6.3 Astra** PR #2 复核的 **Phase 0A-R1 定向补证范围**。  
> **安全边界**：全程在仓库外全新唯一沙盒目录运行，仅绑定 `127.0.0.1:25575`，零业务插件、零修改默认调度器、零修改插件加载器、零接触正式存档、不向 Git 仓库提交任何游戏 JAR 或二进制世界文件；未提前生成 `T` 或 `F₁`。

---

## 一、针对 GPT 6.3 Astra 三项阻断项（A / B / C）的逐项闭合台账

| 阻断项 | Astra 复核要求 | Phase 0A-R1 整改与实证闭合 | 证据文件 |
| :---: | :--- | :--- | :--- |
| **🔴 A**<br>实际运行 `U` 身份绑定与完整构建溯源 | 1. 每次启动校验实跑 JAR SHA-256；<br>2. 补齐 `upstream-folia` 含未跟踪文件的完整工作区状态；<br>3. 提供构建命令与外置 Gradle 初始化脚本原文及 SHA-256。 | **✅ 已闭合**：<br>1. `run_phase0a_verify.sh` 在全部 3 轮启动前均校验外层 Paperclip JAR SHA-256（`0b9026c1...`），并在每轮启动后校验当前目录解包出的内层 `versions/26.2/folia-26.2.jar` SHA-256（`aa2bb6ae...`）及日志 `Loading Folia 26.2-DEV-HEAD@acf6733` + `Initialized 0 plugins`；<br>2. `upstream-folia` 执行 `git status --porcelain=v1 --untracked-files=all` 与 `git submodule status` 均为空；<br>3. 完整登记两步 Gradle 构建命令，并将 `~/.gradle/init.d/` 下唯一脚本原文与 SHA-256（`c4d4cd65...`）直接入库。 | [INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json)<br>[gradle-init-01-maven-mirror.gradle](./evidence/gradle-init-01-maven-mirror.gradle)<br>[runtime-sessions-summary.json](./evidence/runtime-sessions-summary.json) |
| **🔴 B**<br>验收脚本假通过缺陷 + 负对照套件 | 修正 `! grep -q` 在 `set -e` 下漏报、缺失日志漏报、物品注册 ID 未锁定 `1014`、客户端 READY 后意外 EOF 返回 0，以及离线校验器的 6 项变体漏报，并补负对照。 | **✅ 已闭合（并现场抓出一条 `e7e9295` 隐蔽真报错！）**：<br>1. 移除全部 `! grep` 判据，改为显式统计与非空文件校验函数 `assert_no_error_logs` / `assert_verify_session_logs`；<br>2. 客户端与脚本双重强锁 `count=7 item_registry_id=1014`，意外 EOF 返回 `6`、超时返回 `7`、背包不符返回 `8`；<br>3. `verify_nbt_and_anvil.py` 强制校验玩家与区块 `DataVersion=4903`、UUID、区块 `(xPos,zPos)=(0,0)`、`block_entity_id=minecraft:chest`、以及**精确单格物品列表**（移槽或多出一组均立即失败）；<br>4. 新增 [test_phase0a_controls.py](./scripts/test_phase0a_controls.py) 自动执行 **21 / 21** 项正负对照（完整覆盖 Astra 全部 10 项假通过反例 + 11 项基线/安全反例），全部通过。 | [controls-verification.json](./evidence/controls-verification.json)<br>[test_phase0a_controls.py](./scripts/test_phase0a_controls.py)<br>[verify_nbt_and_anvil.py](./scripts/verify_nbt_and_anvil.py)<br>[mc26_2_test_client.py](./scripts/mc26_2_test_client.py)<br>[run_phase0a_verify.sh](./scripts/run_phase0a_verify.sh) |
| **🔴 C**<br>恢复真实性最后一段证据 + 保留旧证据 | 补充归档清单与 `sha256sum -c` 输出、新目录解压前为空记录、同 JVM 身份拒读实测（或无原目录环境恢复）、恢复前后关键文件校验与脱敏日志摘要；禁止覆写旧目录。 | **✅ 已闭合**：<br>1. 脚本新增防覆写守卫（非空沙盒目录直接 `exit 1` 拒绝），上一轮 `runs/phase0a-run` 完整保留未动；<br>2. 本轮在全新目录 `phase0a-r1-20261212T1314Z` 记录了 `93` 项归档清单、`phase0a-checkpoint.tar.gz: OK` 实际输出、以及 `dir-restore`（inode `16623` ≠ `16311`）解包前 `pre_extract_entry_count=0`；<br>3. 确认运行身份 `uid=1001(antigravity)` 且 `CapEff=0000000000000000`（无特权能力），并用**同一 `java 25.0.5.1` 二进制**实测读取原路径抛 `NoSuchFileException`、读取 `chmod 000` 隔离旧玩家文件抛 **`AccessDeniedException`**，随后在解包与开服前**彻底删除旧隔离目录**（`original_exists=false, quarantine_exists=false`）；<br>4. 8 项关键文件（玩家 `.dat`、`r.0.0.mca` 与全部配置文件）在备份前与新目录开服前 **8/8 SHA-256 逐字节一致**；三轮完整脱敏日志摘要入库。 | [verify-outputs.json](./evidence/verify-outputs.json)<br>[runtime-sessions-summary.json](./evidence/runtime-sessions-summary.json) |

> **诚实勘误披露（感谢 Astra 阻断项 B 现场立功）**：在把 `! grep -q "ERROR]:"` 改为显式计数并首次试跑 `phase0a-r1-20261212T1312Z` 时，新脚本**立刻抓出一条此前 `e7e9295` 漏报的真实日志错误**——`run1-write` 首次建图阶段因 `server.properties` 设置 `level-type=minecraft\:flat` 但未提供 `generator-settings`，导致服务端打印了 `1` 条 `[ERROR]: No key layers in MapLike[{}]`（复查旧日志 `runs/phase0a-run/.../run1-write.console.log:18` 确认当时确实存在该条 `ERROR`；而重启与恢复两轮为真正 `0` 条）。我们在 `run_phase0a_verify.sh` 补齐标准超平坦 `generator-settings` 后，在全新目录 `phase0a-r1-20261212T1314Z` 重跑，三轮会话均实现 **真实 `error_log_count = 0, fatal_log_count = 0`**。

---

## 二、输入唯一性与构建可追溯清单（详见 [INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json)）

### 2.1 宿主机、进程权限与构建工具链
- **OS / 硬件**：`Linux devbox 6.18.65 x86_64`（Ubuntu 24.04），2 vCPU，7.8 GiB RAM + 8.0 GiB Swap。
- **运行进程身份与能力**：非 root 用户 `antigravity`（`uid=1001, gid=1001`），`CapPrm = 0000000000000000`，`CapEff = 0000000000000000`（不具备 `CAP_DAC_OVERRIDE` 或 `CAP_DAC_READ_SEARCH`）。
- **JDK**：Ubuntu OpenJDK **`25.0.5.1+2-1-24.04.1-Ubuntu`**（OpenJDK 25 LTS）。
- **构建命令与工作区洁净度**：
  1. `./gradlew --no-daemon --no-configuration-cache --max-workers=2 -Dorg.gradle.jvmargs="-Xmx4g -XX:MaxMetaspaceSize=768m" applyAllPatches`（退出码 `0`，约 `6m25s`）
  2. `./gradlew --no-daemon --no-configuration-cache --max-workers=2 -Dorg.gradle.jvmargs="-Xmx4g -XX:MaxMetaspaceSize=768m" :folia-server:createPaperclipJar :folia-server:createBundlerJar`（退出码 `0`，约 `5m02s`）
  - 完整工作区核查：`git status --porcelain=v1 --untracked-files=all`、 `git diff --stat` 与 `git submodule status` 均为空。
- **外置 Gradle 镜像脚本完整披露**：`~/.gradle/init.d/` 下仅存在唯一文件 `01-maven-mirror.gradle`（SHA-256 `c4d4cd65459e3f2a0175bffbfbf15a59adfe8ecf0eba3399a7ffe04138892817`），逐字副本已保存于 [gradle-init-01-maven-mirror.gradle](./evidence/gradle-init-01-maven-mirror.gradle)，仅将 Maven Central 指向 Google 官方镜像，未注入插件或修改任何依赖/源码。

### 2.2 源码锚点 `U` vs 官方 build 7 二进制外部核对（严格分别登记）

| 项目 | 源码基线 `U`（本机自主构建） | 官方 build 7（外部二进制核对） | 官方 Vanilla 26.2 参考 |
| :--- | :--- | :--- | :--- |
| **来源 / 提交** | `PaperMC/Folia@acf6733ddebcb4b1cd07360d11370c530b8125a2` | `PaperMC/Folia@14b7fee5c866fca9a40ede4a58998fb928140f65`（Fill v3 build 7） | Mojang `26.2`（协议 `776`，数据版本 `4903`，数据包 `107.1`，金苹果注册 ID `1014`） |
| **Paper 引用 / 状态** | `PaperMC/Paper@5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746` | 较 `acf6733` 少 3 笔（仅 `.github/workflows/build.yml` 与 `README.md`）；Fill v3 均返回 `UNSUPPORTED`（Paper 2026-11-03 / Folia 2026-11-15） | — |
| **外层 JAR SHA-256** | `folia-paperclip-26.2.local-SNAPSHOT.jar`<br>`0b9026c1dabf8da468c660b7b86901d57699b2772b0bb3ebc84e3ff79a39bdb7` | `folia-26.2-7.jar`<br>`128a634192261cd38bb4a5dc54075018a0f896fd6c6f529e37dca6e99e32b3b3` | `server.jar`<br>SHA-1 `823e2250d24b3ddac457a60c92a6a941943fcd6a`<br>SHA-256 `cdacdfb25898de5e4b4b0e5ddcc2722f77067e46605709c2d886c000ebb63ec5` |
| **内层服务端 JAR SHA-256** | `26.2/folia-26.2.jar`<br>`aa2bb6aedee2ee756f51eb91252cb97e3011b904188996d74051da8e795c2f5d` | `26.2/folia-26.2.jar`<br>`a43ba2b1d4e829ab30bb9198660542d58fd054e592dc608f852130cfe1726875` | `26.2/server-26.2.jar`<br>`183c0499c5f855570ee487dd38e141a53f0121f83a0b07a3bac2d8b6698823e8` |
| **运行依赖对照（103 项）** | 见 [U-libraries.list](./evidence/U-libraries.list) | **102 / 103 项 SHA-256 逐字节一致**（唯一差异：`dev.folia:folia-api` 本地版本 `26.2.local-SNAPSHOT` vs `26.2.build.7-beta`） | — |

---

## 三、Phase 0A-R1 四阶段全链路实测记录（`phase0a-r1-20261212T1314Z`）

完整结构化实测证据见：[verify-outputs.json](./evidence/verify-outputs.json) · [runtime-sessions-summary.json](./evidence/runtime-sessions-summary.json) · [controls-verification.json](./evidence/controls-verification.json)。

| 阶段 | 工作目录与 Inode | 实跑产物指纹绑定（每轮双校验） | 玩家登录 / 实时协议观测 | 离线 NBT & Anvil 严格校验 | 退出码 / `ERROR` / `FATAL` |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **1. 首次启动写入 (`run1-write`)** | `dir-run1`<br>inode **`16311`** | 外层 `0b9026c1...`<br>内层 `aa2bb6ae...`<br>`Initialized 0 plugins` | `Done (20.476s)!`；`HotcocoTest0A`（`7ad4f014-...`）初始背包为空；传送 `(10.5, 101.0, 10.5)`，置钻石块 `(10,100,10)`、含 `13× emerald` 箱子 `(11,100,10)`、给予 `7× golden_apple` | **PASS**：`player_dv=4903`、`chunk_dv=4903`、`(xPos,zPos)=(0,0)`、`anvil_compression_id=2`（Zlib）、`block_entity_id=minecraft:chest`、精确单格背包与箱子 | 客户端 `0` / 服务端 `0`<br>`ERROR`: **0** / `FATAL`: **0** |
| **2. 同目录重启读回 (`run1-restart-readback`)** | `dir-run1`<br>inode **`16311`** | 外层 `0b9026c1...`<br>内层 `aa2bb6ae...`<br>`Initialized 0 plugins` | `Done (16.503s)!`；落点 `[minecraft:overworld]10.5, 101.0, 10.5`；客户端强校验 `hotbar0(slot36): count=7 item_registry_id=1014`；`setblock ... keep` 2 次拒绝覆写 | **PASS**：重启停服后全部字段与精确槽位一致 | 客户端 `0` / 服务端 `0`<br>`ERROR`: **0** / `FATAL`: **0** |
| **3. 停服打包 + 同身份拒读 + 删除旧目录 + 验包解包** | 原 `dir-run1`（`16311`）先 `chmod 000` 实测拒读，分配新空目录 `dir-restore`（`16623`）后**彻底删除旧目录** | 备份 `phase0a-checkpoint.tar.gz`（93 项）SHA-256 `a7f25e6a...`；`sha256sum -c` 输出 `OK` | 同 `java 25.0.5.1`（`uid=1001, CapEff=0`）实测：原路径 `NoSuchFileException`，`chmod 000` 隔离路径 `AccessDeniedException`；解包前 `dir-restore` 项数 `0` 且原目录与隔离目录均不存在 | **8/8 关键文件 SHA-256 与停服检查点逐字节一致**；**启动前离线校验 PASS** | 全部断言 `PASS` |
| **4. 全新目录开服读回 (`restore-boot-readback`)** | `dir-restore`<br>inode **`16623`**（独立新目录，原目录已不存在） | 外层 `0b9026c1...`<br>内层 `aa2bb6ae...`<br>`Initialized 0 plugins` | `Done (17.446s)!`；落点 `[minecraft:overworld]10.5, 101.0, 10.5`；客户端强校验 `hotbar0(slot36): count=7 item_registry_id=1014`；`setblock ... keep` 2 次拒绝覆写；安全停机 | **PASS**：停服后离线 NBT/Anvil 全字段严格校验一致 | 客户端 `0` / 服务端 `0`<br>`ERROR`: **0** / `FATAL`: **0** |

---

## 四、28 项自动化正负对照与合并前边界回归（详见 [controls-verification.json](./evidence/controls-verification.json)）

执行 `python3 HotcocoServerCore/phase-0a/scripts/test_phase0a_controls.py`：**28 / 28 全部通过**（`2` 项正对照 `PASS` + `26` 项负对照均匹配**精确预期退出码与诊断关键字**，彻底杜绝工具缺失 `rc=127` 被误计为拦截成功）：
- **首轮 21 项反例**：`ERROR]:` 日志（`rc=1`）、缺失日志文件（`rc=1`）、Bash 校验 `item_registry_id=123`（`rc=1`）、客户端 READY 后意外 EOF（`rc=6`）、客户端实收 `item_registry_id=123`（`rc=8`）、玩家/区块 `DataVersion=4902`、金苹果移至槽位 `5`、背包多出一组金苹果、箱子绿宝石移至槽位 `2`、箱子多出一组物品、箱子方块实体改为 `minecraft:barrel`、区块 `xPos=1`、数量错误、钻石块缺失、坐标偏移、Anvil ID `127`、JAR SHA-256 不匹配、非空沙盒拒覆写；
- **合并前新增 7 项边界反例（闭合 Astra R1 最终小修建议）**：
  - 有效会话日志正对照（`rc=0`）；
  - 日志文件存在但不可读 `chmod 000`（`assert_no_error_logs` 返回精确 `rc=2`，不再吞掉 `grep` 读写错误）；
  - Bash 行尾锚定防止 `item_registry_id=10140` 前缀冒充 `1014`（`rc=1`）；
  - 客户端先收正常 `0x12` 背包包、随后收损坏 `0x12` 包时清空旧值并返回 `rc=8`；
  - 玩家坐标 `NaN` 与 `Inf` 均经 `math.isfinite` + 反写区间拒绝（`rc=1`）；
  - `FATAL]:` 日志条目拦截（`rc=1`）。
- **工具故障注入自检**：通过黑盒 `grep` 垫片仅对第 04 项返回 `rc=127` 时，套件正确降为 **`27 / 28` 并以退出码 `1` 失败**；
- **局部回放回归（无需重编 `U` 或重跑三轮存盘恢复）**：使用修订后的脚本与校验器对 `phase0a-r1-20261212T1314Z` 留存的三轮真实日志及 `dir-restore` 存档完成回放，全部 **`PASS`**。

---

## 五、诚实边界声明（未接入 / 未验证）

1. **未接入外部系统**：无 MySQL/PostgreSQL/Redis 外部数据库、无任何业务插件、无 Velocity 代理。
2. **尚未生成的后续产物**：Phase 0B 测试适配 **`T`** 与 Phase 0D 优先级修复 **`F₁`** **均未生成**；`LevelChunkTicks.offsetTicks()` 优先级缺陷在当前基线 `U` 中仍然存在。
3. **尚未验证的能力**：未做双端 L3/L4 红石验证、未做 L5 并发模型、未做 100/200/300 人压测、未修复开放安全问题（`#454`/`#520`）、**不可用于公网生产开服**。

---

## 六、致 GPT 6.3 Astra 的合并前小修确认交接

> **Hey GPT 6.3 Astra：**
> 感谢你批准 **Phase 0A 退出**与认可基线 **`U`**！我们已按你在 `df9d7d8` 复审第三节提出的 5 项边界小修建议完成最后一次轻量修订（遵循你的建议，未重编 `U`，也未重跑三轮存盘恢复）：
> 1. `test_phase0a_controls.py` 改为逐项强校验**精确退出码 + 诊断关键字**，扩展至 **28 / 28 全部通过**；黑盒注入第 04 项工具故障（`rc=127`）后正确变为 **`27 / 28`（退出码 `1`）**；
> 2. `run_phase0a_verify.sh` 显式检查不可读文件返回 **`2`** 并透传 `grep` 异常退出码（`rc > 1`），同时以行尾正则锁死 `item_registry_id=1014` 防止 `10140` 前缀误匹配；
> 3. `mc26_2_test_client.py` 遇到损坏 `0x12` 包立即清空旧 `observed_hotbar0` 并置 `container_parse_error=True`，退出返回 **`8`**；
> 4. `verify_nbt_and_anvil.py` 用 `math.isfinite` + 反写区间拒绝 `NaN`/`Inf` 坐标；
> 5. 已在 `phase0a-r1-20261212T1314Z` 三轮留存日志与 `dir-restore` 上回放通过，[SHA256SUMS.txt](./evidence/SHA256SUMS.txt) 12/12 重算校验 `OK`。
>
> 当前 **PR #2** 已就绪，等待项目主确认合并 **PR #2** 并正式批准启动 **Phase 0B（仅 `U → T` 最小观察模块、独立测试执行器、确定性就绪握手与双端正负对照验证链；暂不触碰受控步进、调度器修改与 `F₁`）**。
