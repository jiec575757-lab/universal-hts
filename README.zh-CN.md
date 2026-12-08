<div align="center">

# Universal HTS

**面向计算材料学的全栈高通量筛选（Stages -1 到 6 独立闭环）工程级 [Agent Skill](https://agentskills.io) — 零密钥公开库拉取 + 10 领域离线标准基准库 + `G0–G8` 硬验收门 + 防泄漏 `chemsys` Group-CV + APS/PRL 矢量出图 + 零依赖交互看板。**

[English](./README.md) · [简体中文](./README.zh-CN.md)

</div>

---

### 30 秒看懂：4 大物理形态真机实测总览 + 真实交互看板

<p align="center">
  <img src="./docs/assets/universal_hts_benchmarks.png" alt="APS/PRL 三联跨形态顶刊实测总览图" width="96%"/>
  <br/>
  <em>由 <code>universal-hts</code> 内置 APS/PRL 矢量出图引擎生成的 600 dpi 双栏总览图：(a) 3D 非谐声子热导（Seko PRL 2015）、(b) 电催化 HER 表面 Slab 火山图（Nørskov 2005 / Greeley Nature Mater. 2006）、(c) 高温固态电解质 MD 与 G8 防融化守卫（Kahle EES 2020）— 全部实现 Recall 1.00、Specificity 1.00 与硬 QA 全绿通过。</em>
</p>

<p align="center">
  <img src="./docs/assets/dashboard_preview.png" alt="Universal HTS 零依赖离线交互看板实拍截图" width="92%"/>
  <br/>
  <em>基于 Seko (PRL 2015) 10 标准基准实测数据，由 <code>run_hts.py report --export-dashboard</code> 一键导出的单文件离线交互看板实拍。</em>
</p>

---

## 30 秒一键体验 & 安装

把本仓库链接发给 **Antigravity / Claude Code / Cursor / Codex / Gemini CLI**，直接说：

> **「从 `https://github.com/jiec575757-lab/universal-hts` 帮我安装 `universal-hts` Skill，然后套用固定 7 阶段高通量范式对我的 CIF 结构池做筛选（或从 OPTIMADE/MP 拉结构、把这篇高通量文献一键蒸馏为可复用配方）。」**

或者 `git clone` 后**一条命令**在 5 秒内跑通完整 Stage 0–6（含防泄漏 Group-CV、APS/PRL 矢量图与离线 HTML 看板）：

```bash
git clone https://github.com/jiec575757-lab/universal-hts.git && cd universal-hts
sh examples/quickstart_seko2015.sh              # ~5 秒免 GPU 快速跑通全流程并生成看板 + PRL 矢量图
# sh examples/quickstart_seko2015.sh --full-gpu # 调用 MatterSim-5M + Phono3py 真机跑通 10 标准基准体系
```

手动安装 Skill：

```bash
# 方式 A：通过社区 skills CLI 安装
npx skills add jiec575757-lab/universal-hts --skill universal-hts

# 方式 B：Antigravity 全局安装（所有工作区自动生效）
mkdir -p ~/.gemini/config/skills
ln -s /path/to/universal-hts/skills/universal-hts ~/.gemini/config/skills/universal-hts

# 方式 C：单项目安装
mkdir -p .agents/skills
cp -r /path/to/universal-hts/skills/universal-hts .agents/skills/
```

---

## 核心理念：85% 固定范式 + 15% 可插拔领域配方

计算材料学中绝大多数高通量筛选工作共享同一套 7 阶段固定骨架（晶池清洗 $\to$ 基准标定 🛑 $\to$ 分片多级漏斗与 `/tmp` 隔离 $\to$ 硬验收门 $\to$ 机制与多晶型对照 $\to$ 防泄漏 `chemsys` Group-CV 描述符 $\to$ 顶刊制图与源数据打包）。

`universal-hts` 支持两种工作模式：
- **模式 A（直接套配方开跑）**：从内置 6 大领域配方选择或定制 `recipe.yaml`，一键脚手架生成项目与 `BaseHTSEvaluator` 插件，通过 `run_hts.py` 串联执行。
- **模式 B（文献 / 旧项目一键蒸馏）**：把任意一篇高通量顶刊论文或课题组旧代码目录丢给 Agent，按 [`ingest-paper-to-recipe.md`](./skills/universal-hts/references/ingest-paper-to-recipe.md) 自动抽取成标准化 `recipe.yaml` + 插件 + `pytest` 回归测试。

---

## 内置 10 大领域配方（+ 800 篇顶刊文献知识库与思维导图）

| 配方文件 | 适用领域（知识库编号） | Tier-1 快速初筛 | Tier-2 第一性原理终审 | 核心目标指标 |
| :--- | :--- | :--- | :--- | :--- |
| [`phase_stability_hull.yaml`](./skills/universal-hts/references/recipes/phase_stability_hull.yaml) | 晶体相稳定性与凸包（`D01`） | `MLIP` 弛豫 + `pymatgen` 凸包 | `VASP PBE/r2SCAN` 凸包 $E_{\text{hull}}$ | $E_{\text{hull}} < 50$ meV/atom |
| [`alloy_mechanics.yaml`](./skills/universal-hts/references/recipes/alloy_mechanics.yaml) | 合金与力学性能（`D02`） | `MLIP` 有限应变 $C_{ij}$ | `VASP IBRION=6` 弹性张量 | 剪切模量 $G_{\text{VRH}}$ (GPa) |
| [`finite_temp_bandgap.yaml`](./skills/universal-hts/references/recipes/finite_temp_bandgap.yaml) | 有限温半导体带隙（`D03`） | `MatterSim NPT+TDEP+A-SDM` + `Uni-HamGNN` | `VASP PAW (ICORELEVEL=1, LORBIT=11)` | $\Delta E_g(100\to 500\text{ K})$ |
| [`photovoltaic_bandgap.yaml`](./skills/universal-hts/references/recipes/photovoltaic_bandgap.yaml) | 光电与无铅双钙钛矿（`D04`） | `PBE` 带隙与跃迁宇称初筛 | `VASP HSE06+SOC` 与 SLME | 直接带隙 $E_g \in [1.0, 1.8]$ eV |
| [`thermoelectric_zt.yaml`](./skills/universal-hts/references/recipes/thermoelectric_zt.yaml) | 热电材料（`D05`） | `MLIP` 德拜/格林艾森 Slack 代理 | `VASP + Phono3py / ShengBTE` | 晶格热导 $\kappa_L$ 与 $ZT$ |
| [`2d_magnetism.yaml`](./skills/universal-hts/references/recipes/2d_magnetism.yaml) | 二维本征磁性（`D06`） | 2D 剥离 + 多磁序 `FM/AFM` 分支 | `GPAW/VASP +U + SOC` MAE 与 $J$ | 居里温度 $T_C$ (K) |
| [`ferroelectric_polar.yaml`](./skills/universal-hts/references/recipes/ferroelectric_polar.yaml) | 铁电与极化翻转（`D07`） | 非极性/极性配对 `MLIP` + Born $Z^*$ | `VASP Berry Phase (LCALCPOL)`（`G9`） | 自发极化 $P_s$ ($\mu\text{C/cm}^2$) |
| [`superconductor_topological.yaml`](./skills/universal-hts/references/recipes/superconductor_topological.yaml) | 常规超导与量子材料（`D08`） | $N(E_F)$ + `MLIP` 德拜温度 $\omega_D$ | `QE DFPT` Eliashberg / Allen-Dynes | 超导临界温度 $T_C$ (K) |
| [`solid_electrolyte.yaml`](./skills/universal-hts/references/recipes/solid_electrolyte.yaml) | 固态电解质（`D09`） | `BVSE` + `MLIP` NVT-MD（`G8` 防融化） | `VASP AIMD / CI-NEB` | 迁移势垒 $E_a$ (eV) |
| [`catalysis_adsorption.yaml`](./skills/universal-hts/references/recipes/catalysis_adsorption.yaml) | 多相电催化（`D10`） | `MLIP` 表面弛豫 + 谐振 ZPE（`G7`） | `VASP (ISPIN, vdW-D3, ZPE)` | $|\Delta G_{\text{ads}} - \Delta G_{\text{opt}}|$ |
| [`_template.yaml`](./skills/universal-hts/references/recipes/_template.yaml) | 任意新性质 / 文献蒸馏（`D11/D12`） | 自定义 | 自定义 | 自定义 |

> **配套专项 Skill**：深度 Wannier90/LOBSTER 微观紧束缚分解可无缝联动 [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills)。

---

## 工程级安全与核心特性（`v2.9.0` — 800 篇文献知识库 + 5 大形态真机实测）

- **800 篇高通量文献数据库 & 在线交互式思维导图（[🌐 在线访问](https://jiec575757-lab.github.io/hts-literature-atlas/) · [`hts-literature-atlas`](https://github.com/jiec575757-lab/hts-literature-atlas) · [`knowledge_base/`](./knowledge_base/README.md)）**：完整收录 2010–2025 顶刊结构化 SQLite 目录（`HTS_literature_800.sqlite`，覆盖 12 领域 × 107 方向 × 36 精读工作流 × 62 标准基准）与在线交互式思维导图、62 标准基准对照库，并蒸馏出仅 51 KB 的轻量 Agent 知识索引（[`literature_knowledge_index.yaml`](./skills/universal-hts/references/literature_knowledge_index.yaml)），通过 `run_hts.py knowledge --domain D07` 1 秒检索顶刊范式与工具链。
- **5 篇跨物理形态真机实测通过的顶刊案例（[`references/literature_cases/`](./skills/universal-hts/references/literature_cases/INDEX.md)）**：
  1. **3D 非谐声子热输运**（[`seko_2015_prl_kappa_l`](./skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/README.md)，*PRL* 2015）：10 个 MP 标准基准，`MatterSim + Phonopy Slack + Phono3py BTE`（**Recall 1.00、Spec 1.00**，`log10MAE = 0.29`，`G0–G6` 全绿）。
  2. **多相催化表面 Slab**（[`norskov_2005_her_volcano`](./skills/universal-hts/references/literature_cases/norskov_2005_her_volcano/README.md)，*JES* 2005 / *Nature Mater.* 2006）：6 个 MP 金属，`MatterSim fcc(111) + 多位点搜索 + 谐振 ZPE`（**Recall 1.00、Spec 1.00**，`MAE = 0.042 eV`、$\rho = 1.00$，`G0–G5, G7` 全绿）。
  3. **高温固态电解质 MD**（[`kahle_2020_solid_electrolyte_md`](./skills/universal-hts/references/literature_cases/kahle_2020_solid_electrolyte_md/README.md)，*EES* 2020 / 2017）：5 个 MP 锂化合物，`MatterSim 多温 NVT-MD + MSD Arrhenius`（**Recall 1.00、Spec 1.00**，`MAE = 0.122 eV`、$\rho = 0.92$，`G0–G5, G8` 全绿）。
  4. **双结构配对铁电极化**（[`smidt_2020_ferroelectric_pairs`](./skills/universal-hts/references/literature_cases/smidt_2020_ferroelectric_pairs/README.md)，*Sci. Data* 2020 / *PRB* 2018）：非极性↔极性配对端点（`BaTiO3`, `PbTiO3`, `LiNbO3`, `BiFeO3`）+ MatterSim-5M 10 点绝热路径与 Born $Z^*$ 积分（**Recall 1.00、Spec 1.00**，`log10MAE = 0.042`、$\rho = 0.94$，`G0–G5, G9` 全绿，且在 Tier-1 精准拦截 `BiFeO3 #90` 金属插值路径）。
  5. **二维多磁序居里温度**（[`torelli_2020_2d_magnetic_tc`](./skills/universal-hts/references/literature_cases/torelli_2020_2d_magnetic_tc/README.md)，*npj Comput. Mater.* 2020）：键图 BFS 最小像 2D 单层剥离 + MatterSim-5M 弛豫 + 标准化多构型分支（`FM_z`/`FM_x`/`AFM_z`/`NM`）+ Torelli-Olsen Mermin-Wagner $T_C$（**Recall 1.00、Spec 1.00**，`log10MAE = 0.057`、$\rho = 1.00$，`G0–G5` 全绿）。
- **10 大领域离线标准基准库（[`references/golden_sentinels/`](./skills/universal-hts/references/golden_sentinels/INDEX.md)）**：内置 **67 个真实晶体 CIF**（57 个 MP 结构 + 10 个 Smidt 2020 铁电端点对）与文献参考真值，`ingest_recipe.py` 自动拷入，离线开箱即跑 Stage 1 标定。
- **热力学凸包 CLI（`run_hts.py hull`）、多构型分支评估与 `G0–G10` 全景硬 QA 门**：基于 `pymatgen.analysis.phase_diagram` 计算 $E_{\text{hull}}$ 与分解相并对接 `G10_THERMODYNAMIC_STABILITY`；新增 `G9_POLAR_BRANCH_CONTINUITY`（金属路径/分支跳变拦截）与 `BaseHTSEvaluator.build_configuration_summary` 多构型分支接口。
- **Stage 5 防泄漏 `chemsys` Group-CV + SHAP 归因（`run_hts.py descriptors`）& Stage 6 APS/PRL 矢量出图（`run_hts.py plot`）**：全周期镜像配位数提取纯 0 K 静态特征，Nested `StratifiedGroupKFold(groups=chemsys)` 强制同时报告 `ROC-AUC` 与 `PR-AUC` 并自动导出 SHAP / 置换特征归因 `feature_attributions.csv`，一键输出 600 dpi PNG + Type-42 PDF + 可编辑 SVG 顶刊三格式图件。

---

## 自检与测试

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/check_env.py --recipe skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/recipe.yaml
python3 scripts/package_release.py
```
