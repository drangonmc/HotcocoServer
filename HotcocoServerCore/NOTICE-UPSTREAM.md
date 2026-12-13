# Upstream Attribution Ledger (`NOTICE-UPSTREAM`)

`HotcocoServerCore` maintains strict attribution for every upstream project referenced or built upon:

| Upstream Project | Repository | License | Role in Phase 0A | Pinned Reference |
| :--- | :--- | :--- | :--- | :--- |
| **PaperMC / Folia** | https://github.com/PaperMC/Folia | GNU GPLv3 (`PATCHES-LICENSE`) | Unmodified source anchor for Phase 0A baseline `U` | `acf6733ddebcb4b1cd07360d11370c530b8125a2` (external binary cross-check: build 7 / `14b7fee5c866fca9a40ede4a58998fb928140f65`) |
| **PaperMC / Paper** | https://github.com/PaperMC/Paper | GNU GPLv3 + per-file exceptions (`LICENSE.md`) | Upstream of Folia 26.2 | `5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746` |
| **PaperMC / paperweight** | https://github.com/PaperMC/paperweight | MIT | Gradle patcher/build toolchain | `2.0.0-beta.21` (Gradle `9.4.1`) |
| **OpenJDK JMH** | https://github.com/openjdk/jmh | GNU GPLv2 with Classpath Exception | External Phase 0C L6 hot-path microbenchmark harness (downloaded into sandbox only; never committed to Git) | `1.37` (`jmh-core`, `jmh-generator-annprocess`) |
| **Mojang Studios / Minecraft** | https://www.minecraft.net/ | Proprietary (Minecraft EULA) | Official Vanilla 26.2 runtime (downloaded locally on build/boot; never committed to Git) | `26.2` (Protocol `776`, Data Version `4903`, outer JAR SHA-1 `823e2250d24b3ddac457a60c92a6a941943fcd6a`) |

### Design-Reference-Only Projects (Zero Code Copied in Phase 0A)
- **LophineLabs / Lophine** & **LophineLabs / Lecithin** (public design reference only; documented in `docs/08-reference-cores-lophine-lecithin.md`).
- **CraftCanvasMC / Canvas**, **CaffeineMC / Lithium**, **MultiPaper / ShreddedPaper** (public architectural research references only).
