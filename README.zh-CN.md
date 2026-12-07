<div align="center">

# Universal HTS

**面向计算材料学的全栈高通量筛选（Stages -1 到 6 独立闭环）工程级 [Agent Skill](https://agentskills.io) — 零密钥公开库拉取 + 6 领域离线黄金哨兵 + `G0–G8` 硬验收门 + 防泄漏 `chemsys` Group-CV + APS/PRL 矢量出图 + 零依赖交互看板。**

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
  <em>基于 Seko (PRL 2015) 10 哨兵实测数据，由 <code>run_hts.py report --export-dashboard</code> 一键导出的单文件离线交互看板实拍。</em>
</p>

---

## 30 秒一键体验 & 安装

把本仓库链接发给 **Antigravity / Claude Code / Cursor / Codex / Gemini CLI**，直接说：

> **「从 `https://github.com/jiec575757-lab/universal-hts` 帮我安装 `universal-hts` Skill，然后套用固定 7 阶段高通量范式对我的 CIF 结构池做筛选（或从 OPTIMADE/MP 拉结构、把这篇高通量文献一键蒸馏为可复用配方）。」**

或者 `git clone` 后**一条命令**在 5 秒内跑通完整 Stage 0–6（含防泄漏 Group-CV、APS/PRL 矢量图与离线 HTML 看板）：

```bash
git clone https://github.com/jiec575757-lab/universal-hts.git && cd universal-hts
sh examples/quickstart_seko2015.sh              # ~5 秒免 GPU 快速跑通全流程并生成看板 + PRL 矢量图
# sh examples/quickstart_seko2015.sh --full-gpu # 调用 MatterSim-5M + Phono3py 真机跑通 10 哨兵基准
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

计算材料学中绝大多数高通量筛选工作共享同一套 7 阶段固定骨架（晶池清洗 $\to$ 哨兵标定 🛑 $\to$ 分片多级漏斗与 `/tmp` 隔离 $\to$ 硬验收门 $\to$ 机制与多晶型对照 $\to$ 防泄漏 `chemsys` Group-CV 描述符 $\to$ 顶刊制图与源数据打包）。

`universal-hts` 支持两种工作模式：
- **模式 A（直接套配方开跑）**：从内置 6 大领域配方选择或定制 `recipe.yaml`，一键脚手架生成项目与 `BaseHTSEvaluator` 插件，通过 `run_hts.py` 串联执行。
- **模式 B（文献 / 旧项目一键蒸馏）**：把任意一篇高通量顶刊论文或课题组旧代码目录丢给 Agent，按 [`ingest-paper-to-recipe.md`](./skills/universal-hts/references/ingest-paper-to-recipe.md) 自动抽取成标准化 `recipe.yaml` + 插件 + `pytest` 回归测试。

---

## 内置 6 大领域配方（+ 通用模板）

| 配方文件 | 适用领域 | Tier-1 快速初筛 | Tier-2 第一性原理终审 | 核心目标指标 |
| :--- | :--- | :--- | :--- | :--- |
| [`finite_temp_bandgap.yaml`](./skills/universal-hts/references/recipes/finite_temp_bandgap.yaml) | 有限温半导体带隙 | `MatterSim NPT+TDEP+A-SDM` + `Uni-HamGNN` | `VASP PAW (ICORELEVEL=1, LORBIT=11)` | $\Delta E_g(100\to 500\text{ K})$ |
| [`thermoelectric_zt.yaml`](./skills/universal-hts/references/recipes/thermoelectric_zt.yaml) | 热电材料 | `MLIP` 德拜/格林艾森 Slack 代理 | `VASP + Phono3py / ShengBTE` | 晶格热导 $\kappa_L$ 与 $ZT$ |
| [`solid_electrolyte.yaml`](./skills/universal-hts/references/recipes/solid_electrolyte.yaml) | 固态电解质 | `BVSE` + `MLIP` NVT-MD 扩散 | `VASP AIMD / CI-NEB` | 迁移势垒 $E_a$ (eV) |
| [`ferroelectric_polar.yaml`](./skills/universal-hts/references/recipes/ferroelectric_polar.yaml) | 铁电与极化翻转 | 极性点群过滤 + `MLIP` 双势阱 | `VASP Berry Phase (LCALCPOL)` | 自发极化 $P_s$ ($\mu\text{C/cm}^2$) |
| [`2d_magnetism.yaml`](./skills/universal-hts/references/recipes/2d_magnetism.yaml) | 二维本征磁性 | 剥离能 + 共线自旋分裂 | `VASP +U + SOC` MAE + 蒙特卡洛 | 居里温度 $T_C$ (K) |
| [`catalysis_adsorption.yaml`](./skills/universal-hts/references/recipes/catalysis_adsorption.yaml) | 多相电催化 | `MLIP` 表面弛豫 | `VASP (ISPIN, vdW-D3, ZPE)` | $|\Delta G_{\text{ads}} - \Delta G_{\text{opt}}|$ |
| [`_template.yaml`](./skills/universal-hts/references/recipes/_template.yaml) | 任意新性质 / 文献蒸馏 | 自定义 | 自定义 | 自定义 |

> **配套专项 Skill**：阶段 4–6 可无缝联动 [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills) 中的 `ftbg-hts`、`tb-mechanism-decomp`、`phys-descriptor-audit` 与 `prl-figure-studio`。

---

## 工程级安全与核心特性（`v2.6.0` — 全栈 Stages -1 到 6 独立闭环）

- **内置 Stage 5 防泄漏 `chemsys` Group-CV（`run_hts.py descriptors`）& Stage 6 APS/PRL 矢量出图引擎（`run_hts.py plot`）**：采用全周期镜像配位数（`ase.neighborlist.neighbor_list`，杜绝原胞 `CN=1` 漏洞）提取纯 0 K 静态描述符，执行零泄漏硬校验的 Nested `StratifiedGroupKFold(groups=chemsys)`，强制同时输出 `ROC-AUC` 与 `PR-AUC (AP)` 以及严格多晶型排序审计（`min(Pos) > max(Neg)`），并同步导出 600 dpi PNG + Type-42 PDF + 可编辑 SVG 顶刊三格式矢量图与图件 QA。
- **3 篇跨维度/跨物理形态真机实测通过的顶刊案例（[`references/literature_cases/`](./skills/universal-hts/references/literature_cases/INDEX.md)）**：
  1. **3D 非谐声子热输运**（[`seko_2015_prl_kappa_l`](./skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/README.md)，*PRL* 2015）：10 个 MP 哨兵（`0.8–285 W/mK`），`MatterSim + Phonopy Slack + Phono3py BTE`（**Recall 1.00、Spec 1.00**，`log10MAE = 0.29`，`G0–G6` 全绿）。
  2. **多相催化表面 Slab**（[`norskov_2005_her_volcano`](./skills/universal-hts/references/literature_cases/norskov_2005_her_volcano/README.md)，*JES* 2005 / *Nature Mater.* 2006）：6 个 MP 金属，`MatterSim fcc(111) + 多位点搜索 + 谐振声子 ZPE`（**Recall 1.00、Spec 1.00**，`MAE = 0.042 eV`、$\rho = 1.00$，`G0–G5, G7` 全绿）。
  3. **高温固态电解质 MD**（[`kahle_2020_solid_electrolyte_md`](./skills/universal-hts/references/literature_cases/kahle_2020_solid_electrolyte_md/README.md)，*EES* 2020 / 2017）：5 个 MP 锂化合物，`MatterSim 多温 NVT-MD + 滑窗 MSD Arrhenius`（**Recall 1.00、Spec 1.00**，`MAE = 0.122 eV`、$\rho = 0.92$，`G0–G5, G8` 全绿）。
- **Stage -1 统一公开晶体数据库拉取器（`run_hts.py fetch`）**：一键对接 **OPTIMADE**（零 API Key、零额外依赖，内置 `mp/oqmd/cod/aflow/mcloud/jarvis` 预设）、**Materials Project**（环境变量 `MP_API_KEY`）与 **JARVIS-DFT**（支持自动回退 OPTIMADE）。
- **全 6 大领域离线黄金哨兵微库（[`references/golden_sentinels/`](./skills/universal-hts/references/golden_sentinels/INDEX.md)）**：内置 29 个经典 MP 晶体 CIF + 文献参考真值表（仅 ~40 KB），`ingest_recipe.py` 自动拷入，离线开箱即跑 Stage 1 标定。
- **按配方三层安全依赖探测（`check_env.py --recipe`）**：第 1 层轻量包 `--install-python --venv` 隔离装齐；第 2 层重型 MLIP 须 `--confirm-heavy`；第 3 层 VASP/POTCAR/QE 输出环境模板或切 HPC 模式。
- **真空层感知 2D/Slab 去重、偏差审计哨兵与 `G0–G8` 全景硬 QA 门**：自动识别真空轴（不同真空层厚度的相同 Slab 准确去重）；哨兵新增带符号 `mean_bias`（当场捕获催化 PBE/RPBE 参考态偏移）与跨数量级 `log10_mae` / Spearman $\rho$；Stage 3 硬 QA 覆盖 `G6` 声子虚频、`G7` 吸附脱附与表面重构、`G8` 高温 MD 骨架防融化守卫。*(深度 Wannier90/LOBSTER 微观四项紧束缚分解由 [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills) 承担。)*

---

## 自检与测试

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/check_env.py --recipe skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/recipe.yaml
python3 scripts/package_release.py
```
