<div align="center">

# Universal HTS

**面向计算材料学的通用高通量筛选（HTS）工程级 [Agent Skill](https://agentskills.io) — 用一套固定 7 阶段科研元范式 + 可插拔领域配方库，告别换课题就重造轮子。**

[English](./README.md) · [简体中文](./README.zh-CN.md)

</div>

---

## 一句话安装与使用

把本仓库链接发给 **Antigravity / Claude Code / Cursor / Codex / Gemini CLI**，直接说：

> **「从 `https://github.com/jiec575757-lab/universal-hts` 帮我安装 `universal-hts` Skill，然后套用固定 7 阶段高通量范式对我的 CIF 结构池做筛选（或把这篇高通量文献一键蒸馏为可复用配方）。」**

或手动安装：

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

## 工程级核心亮点（`v2.0.0`）

- **内置 4 大开箱即用计算插件**：`builtin_demo`（零依赖干跑）、`ase_mlip`（支持 EMT / LJ / MatterSim / MACE 真实结构弛豫）、`vasp_hpc`（自动写 `ICORELEVEL=1 / LORBIT=11`、`ALGO=All` 失败重试、算完即删 `WAVECAR/CHGCAR`）、`qe_hpc`（`pw.x` `disk_io='none'` + `tmp_out` 清理），亦支持任意自定义 `BaseHTSEvaluator` 插件。
- **零依赖实时 Web 看板 + 离线单文件 HTML 报告**：执行 `run_hts.py dashboard --project <slug>` 在本地浏览器实时查看 7 阶段进度、漏斗转化率、哨兵计分板、硬验收红绿灯、多晶型对照表和可搜索结果表；在无浏览器的超算上用 `--export-html qa/dashboard.html` 一键导出离线交互报告。
- **生产级 Slurm 阵列脚本生成与断点续算**：`run_hts.py submit` 一键生成带节点本地 `/tmp` 隔离、`trap` 清理、PMI/MPI 剥离和每材料 JSON 断点续算的 `.slurm` 脚本。
- **自动化科研审计报告**：`run_hts.py report` 自动挖掘同组分多晶型正反开关、统计小响应灰区，并生成审稿防御清单 `qa/audit_log.md`。
- **GitHub Releases 自动打 `.zip` 包**：每次推送 `v*` 版本标签自动全量验收并发布干净的 `universal-hts-<version>.zip`。

---

## 自检与测试

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 scripts/package_release.py
```
