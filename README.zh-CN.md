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

## 工程级安全与核心特性（`v2.2.0` — 审计加固 + 按配方三层依赖探测）

- **按配方三层依赖探测与安全自动引导（`check_env.py --recipe`）**：每份配方显式声明三层工具依赖——第 1 层轻量开源 Python 科学包（支持 `--install-python --venv <slug>/.venv` 在隔离虚拟环境中一键补齐，不污染全局环境）、第 2 层重型 MLIP/大模型权重（`mattersim`/`mace-torch`/`uni-hamgnn` 等，绝不静默下载，须用户确认体积并显式传 `--confirm-heavy`）、第 3 层受版权/集群限制 DFT 软件（`VASP`/`POTCAR`/`QE`，仅探测路径与环境变量，支持 `--write-env-template` 生成配置模板或自动切换 HPC Slurm 作业模式）。
- **严格物理量契约防错标（`MetricContractError`）**：每个计算插件必须声明 `SUPPORTED_METRICS`（`ase_mlip`: `energy_per_atom_eV`；`vasp_hpc`/`qe_hpc`: `band_gap_eV`, `total_energy_eV`；`builtin_demo`: 仅限 `--allow-demo` 干跑）。静态 DFT 插件绝不会把带隙错标为铁电极化或热导率；脚手架生成的 `evaluator.py` 默认抛出 `NotImplementedError`，杜绝假分数写入结果表。
- **精确化学计量 + 结构几何指纹去重**：Stage 0 按 `(精确化学计量, 空间群, 原胞原子数)` + 旋转/平移不变的晶格与周期近邻距离指纹去重，绝不误删 `Si2O3` vs `Si3O2` 或同空间群不同晶构。
- **非空哨兵强门控 & 缺失必拒 QA 门**：空哨兵或无标签哨兵强制不通过；`run_hts.py funnel` 默认检验 Stage 1 哨兵通过才放行；Stage 3 QA（`G0–G5`）对缺失碰撞/应变指标强制判 `FAIL`，同时正确区分正常被 Tier-1 淘汰的记录与 Tier-2 失败。
- **内容指纹校验的原子检查点 & 多分片延迟归并**：每条检查点绑定 `(配方, 插件版本/源码, CIF 字节, 模式)` 的 SHA-256 指纹并采用 `os.replace()` 原子写；改阈值或代码自动失效重算；多 Slurm 分片无锁并发，统一由 `run_hts.py merge` 原子归并。
- **零依赖看板、审计报告与自动 Release 打包**：实时 Web / 离线 HTML 看板、同组分多晶型开关自动发现（`qa/audit_log.md`）与 GitHub Releases 自动打 `.zip`。*(深度 Wannier 分解、Nested `chemsys` Group-CV 与 PRL 矢量制图由伴生仓库 [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills) 承担。)*

---

## 自检与测试

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/check_env.py --recipe skills/universal-hts/references/recipes/thermoelectric_zt.yaml
python3 scripts/package_release.py
```
