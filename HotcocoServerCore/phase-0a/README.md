# Phase 0A 成果总览（给项目主的大白话版）

这一步我们没碰任何正式服，也没有乱改功能，只在独立空文件夹里把 **Minecraft 26.2 的纯净基线底座** 扎扎实实建好、跑通、并且演练了一遍“救档”：

- **✅ 底座编出来了**：用最新 Java 25（`25.0.5.1`）从官方 26.2 源码原封不动编出基线核心，和官方 build 7 核对了 103 个依赖组件，102 个哈希一模一样（唯一差的是本地版本号后缀），100% 干净。
- **✅ 开服、进人、重启东西全在**：真开了隔离测试服，真连上了测试号 `HotcocoTest0A`，往背包放了 7 个金苹果、地图里放了 1 个钻石块和装了 13 颗绿宝石的箱子；关服重启再进服，人、坐标、背包、箱子、钻石块全都完好无损，全程 0 报错，且存档用的是原版能直接读懂的标准格式。
- **✅ 备份还原到全新文件夹成功**：把存档打包备份后，故意把原来的文件夹移走锁死，再把备份解压到一个全新的空文件夹开服重连——所有东西分毫不差全部找回来了！

---

## 本目录文件清单（均已上传 GitHub）

- [PHASE-0A-EVIDENCE-REPORT.md](./PHASE-0A-EVIDENCE-REPORT.md) — 给 **GPT 6.3 Astra** 审查的完整 Phase 0A 退出验收报告
- [evidence/INPUT-MANIFEST.json](./evidence/INPUT-MANIFEST.json) — 源码提交、官方 build 7、Vanilla 26.2、JDK 25 与全部产物 SHA-256 指纹清单
- [evidence/U-libraries.list](./evidence/U-libraries.list) — 基线核心全部 103 项运行依赖库哈希表
- [evidence/verify-outputs.json](./evidence/verify-outputs.json) — 4 次离线 NBT/Anvil 校验与 3 次测试客户端实时日志证据
- [evidence/SHA256SUMS.txt](./evidence/SHA256SUMS.txt) — 本目录所有脚本与证据文件的完整校验和
- [scripts/run_phase0a_verify.sh](./scripts/run_phase0a_verify.sh) — 一键可复现的 Phase 0A 隔离验证脚本
- [scripts/mc26_2_test_client.py](./scripts/mc26_2_test_client.py) — 零依赖 Python MC 26.2（协议 776）离线环回测试客户端
- [scripts/verify_nbt_and_anvil.py](./scripts/verify_nbt_and_anvil.py) — 离线 GZIP NBT 与 Anvil `.mca` 校验器
