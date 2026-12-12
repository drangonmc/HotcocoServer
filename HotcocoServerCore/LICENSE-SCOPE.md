# HotcocoServerCore Licensing Scope Notice

This repository contains two distinct licensing scopes (see `docs/00-executive-summary-and-decisions.md` §二 and ADR-005):

1. **Layer 1 Original Clean-Room Modules & Documentation (MIT License)**
   - Files authored independently for `HotcocoServerCore` with zero Paper, Folia, CraftBukkit, or Mojang source/bytecode dependencies (including `docs/`, `phase-0a/scripts/`, and future `hotcoco-spi`, `hotcoco-scheduler`, `hotcoco-redstone-core`, `hotcoco-compat-audit`, `hotcoco-telemetry`, `hotcoco-oracle` modules) are licensed under the **MIT License** (see repository root `../../LICENSE`).

2. **Layer 2 Derived Host Core, Patches & Paperclip Distributions (GNU GPLv3)**
   - Any code or patches derived from or modifying `PaperMC/Folia` (`PATCHES-LICENSE`, GNU GPLv3) or `PaperMC/Paper` (`LICENSE.md`, GNU GPLv3 and per-file upstream exceptions) are governed by the **GNU General Public License v3.0 (GPLv3)** together with all upstream copyright notices and per-file exceptions.
   - Official GNU GPLv3 text: https://www.gnu.org/licenses/gpl-3.0.txt
   - Upstream Folia license: https://github.com/PaperMC/Folia/blob/acf6733ddebcb4b1cd07360d11370c530b8125a2/PATCHES-LICENSE
   - Upstream Paper license: https://github.com/PaperMC/Paper/blob/5d4f9bd0e4f6b1ef70d07feb411580cef7d1a746/LICENSE.md

3. **Mojang / Minecraft EULA Notice**
   - Neither this repository nor any release archive contains or redistributes proprietary Mojang source code, decompiled classes, or official Minecraft server JAR binaries.
   - All Minecraft software usage remains subject to the Minecraft End User License Agreement: https://www.minecraft.net/en-us/eula
   - Before any public binary release, full archive contents, corresponding source availability, and diff provenance must be audited independently.
