# Phase 0A 成果总览（给项目主的大白话版 · R1 补证定稿）

这一步我们没碰任何正式服，也没有提前乱改功能，只在电脑里独立的全新空文件夹里把 **Minecraft 26.2 的纯净基线底座** 扎扎实实建好、跑通，并且按照 **GPT 6.3 Astra** 的严苛挑刺把所有“验货工具漏洞”全部堵死了：

- **✅ 底座纯净且每次开机验明正身**：用最新 Java 25（`25.0.5.1`）从官方 26.2 源码原封不动编出基线核心，103 个组件里 102 个与官方 build 7 指纹逐字节一致；每次开服前和开服后都会自动核对内/外核心文件指纹，确保跑的就是同一份干净底座。
- **✅ 验货脚本堵死 28 项造假与边界漏洞，还顺手抓出 1 条旧隐患**：我们按 Astra 两轮挑刺彻底加固了检查器，专门跑了 **28 项故意造假与边界测试**（塞错日志、不可读日志、移错物品格子、多塞东西、把箱子改成木桶、改坏版本号、`10140` 冒充 `1014`、中途断线或收到损坏包、坐标写成非法 `NaN`、甚至故意破坏测试工具），**28 / 28 全部准确命中**；而且新脚本还帮我们揪出了最初建图时漏掉的 1 条报错并彻底修干净，现在三轮开服全程真正 **0 报错**。
- **✅ 真演练“原目录彻底消失”后的新目录救档**：停服打包校验后，先用同一个 Java 程序实测确认锁死的老目录根本读不了，再直接把老目录**彻底删掉**，然后把备份解压到一个空无一物的全新文件夹开服重连——人物位置、背包金苹果、箱子绿宝石和钻石块全部原样找回，8 项关键文件指纹逐字节一致！

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0A-EVIDENCE-REPORT.md](./PHASE-0A-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 复审的完整 Phase 0A-R1 退出验收报告
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — 源码提交、构建命令、工作区洁净度、镜像脚本指纹、官方对照与运行配置清单
- [evidence/gradle-init-01-maven-mirror.gradle](./evidence/gradle-init-01-maven-mirror.gradle) — 外置 Maven Central 镜像脚本逐字原文（公开透明备查）
- [evidence/U-libraries.list](./evidence/U-libraries.list) — 基线核心全部 103 项运行依赖库哈希表
- [evidence/runtime-sessions-summary.json](./evidence/runtime-sessions-summary.json) — 三轮实际启动的内外核心指纹绑定、权限能力与脱敏控制台日志摘要
- [evidence/verify-outputs.json](./evidence/verify-outputs.json) — 4 次离线严格校验、3 次客户端实时日志与完整新目录恢复证明（含同身份拒读、空目录与 8/8 关键文件指纹比对）
- [evidence/controls-verification.json](./evidence/controls-verification.json) — 28 项正负对照测试实测结果（全部通过）
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录所有脚本与证据文件的完整校验和
- [scripts/run_phase0a_verify.sh](./scripts/run_phase0a_verify.sh) — 一键可复现的 Phase 0A-R1 隔离验证脚本（防覆写、双指纹绑定、严格判据）
- [scripts/mc26_2_test_client.py](./scripts/mc26_2_test_client.py) — 零依赖 Python MC 26.2（协议 776）环回测试客户端（意外断线、损坏包与实时背包 ID 强校验）
- [scripts/verify_nbt_and_anvil.py](./scripts/verify_nbt_and_anvil.py) — 严格离线 GZIP NBT 与 Anvil `.mca` 校验器（含 `NaN`/`Inf` 拦截）
- [scripts/test_phase0a_controls.py](./scripts/test_phase0a_controls.py) — 28 项正负对照自动化测试套件
