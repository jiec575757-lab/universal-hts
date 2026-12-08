---
name: universal-hts
description: >-
  Run streamlined 7-step high-throughput materials screening (HTS) campaigns: (1) define target,
  (2) design protocol via 800-paper KB / built-in cases / custom plan, (3) build unified crystal
  pool from public DBs including classic reference controls, (4) discover local screening tools &
  pre-trained models, (5) build/calibrate evaluator on references, (6) execute resumable screening
  with automatic QA guards, and (7) deliver a 3-panel PRL overview figure and 7-step Markdown
  report with full tool provenance. Use when screening crystal pools for target physical properties
  or turning an HTS paper into a reusable screening workflow.
---

# `universal-hts` — 精简 7 步高通量材料筛选框架（`v2.9.0`）

**前台 7 步直线闭环，后台自动去重、防泄漏与硬质检兜底。**
内置 **800 篇顶刊文献索引**、**10 大领域配方**、**67 个离线标准基准晶体 CIF**、**5 篇真机验证案例**，以及**自动三联汇总图 + 7 步完整筛选报告（含本地已训练模型检索与每步工具来源溯源）**。

---

## 标准 7 步筛选主线（`S=<skill>/scripts`）

### 第 1 步：确定筛选目标
与用户明确核心筛选指标、单位、阳性判定规则（如 `|ΔG_H*| < 0.28 eV`、`κ_L < 2 W/(m·K)`、`Tc > 300 K`）与候选化学空间，确定项目目录 `<slug>`。

### 第 2 步：设计筛选流程与方案（🛑 确认方案后开跑）
按需从以下 3 条路径生成方案（可混合组合）并脚手架化 `<slug>/recipe.yaml`：
- **查内置 800 篇文献库**：`python3 $S/run_hts.py knowledge --query <关键词> [--domain D01..D12]`
- **复用内置配方或 5 大真机案例**：`python3 $S/list_recipes.py`，查阅 [`references/recipes/INDEX.md`](./references/recipes/INDEX.md) 与 [`references/literature_cases/INDEX.md`](./references/literature_cases/INDEX.md)
- **Agent 自主设计方案**：基于物理原理拟定 Tier-1（快筛代理）→ Tier-2（精密复算）漏斗，并用 `ingest_recipe.py` 初始化项目目录：
```bash
python3 $S/ingest_recipe.py --recipe <skill>/references/recipes/<recipe_name>.yaml --out-dir <slug>
```

### 第 3 步：从数据库选材并建总池（含经典对照材料）
从公开库拉取候选晶体（OPTIMADE 免密钥 / Materials Project / JARVIS），并直接把已知的经典正/负对照材料并入总池（自动去重、去放射性、原胞标准化，并对经典材料打 `is_reference=True` 标记，不重复添加）：
```bash
# 3a) 拉取候选晶体（无 MP_API_KEY 时自动用 --source optimade）
python3 $S/run_hts.py fetch --source optimade --provider mp --elements <Els> --out-dir <slug>/raw_cifs

# 3b) 后台自动清洗去重 + 并入经典对照材料进入统一总池
python3 $S/run_hts.py pool \
  --recipe <slug>/recipe.yaml \
  --input-dir <slug>/raw_cifs \
  --references-csv <slug>/sentinel/sentinel_pool.csv \
  --out <slug>/pool/clean_pool.csv \
  --dropped-out <slug>/pool/dropped.csv
```

### 第 4 步：检索本地可用工具与已训练模型
在动手写计算器之前，**必须先扫描本机可用资源**——包括 GPU/CPU 硬件、已安装的开源计算库/MLIP 框架、**本机已下载或已训练好的模型权重（`.pt/.pth/.ckpt/.model/.onnx/.pkl/.joblib` 等）**、外部 DFT 二进制（`vasp_std`/`pw.x`/`lmp`）及框架内置插件：
```bash
python3 $S/run_hts.py tools --project <slug> [--scan-dir <本地模型目录>]
```
- 扫描结果自动保存至 `<slug>/local_tools_inventory.json`，后续自动写入筛选报告第 4 节。
- **安全红线**：若缺少轻量 Python 包，可通过 `check_env.py --recipe <slug>/recipe.yaml --install-python --venv <slug>/.venv` 隔离安装；**绝不未经用户确认私自下载重型 MLIP 权重（需用户批准后显式传 `--confirm-heavy`）或商业 DFT 软件**。

### 第 5 步：制作筛选工具并优先用经典材料校准
优先选用本机已有工具/预训练模型或内置插件（`ase_mlip` / `vasp_hpc` / `qe_hpc`），或实现 `<slug>/evaluator.py`（继承 `BaseHTSEvaluator` 并声明 `SUPPORTED_METRICS` 物理契约，防止指标错配）。

制作完成后，直接用总池里标有 `is_reference=True` 的经典材料试跑校准（也可与第 6 步合并通过 `--calibrate-first` 一键完成）：
```bash
python3 $S/run_hts.py benchmark \
  --recipe <slug>/recipe.yaml \
  --pool <slug>/pool/clean_pool.csv \
  --evaluator <slug>/evaluator.py \
  --out-dir <slug>/sentinel
```
核验 Recall、Specificity、MAE 与 Spearman $\rho$ 达标后再放行全池。

### 第 6 步：开始筛选，后台自动质检并得到结果
一键运行统一总池筛选（带 SHA-256 指纹断点续算）；若传入 `--calibrate-first`，会自动先拿总池中的经典对照材料验准，通过后**复用已算缓存**无缝跑完其余全池，结束时**后台自动完成硬质检（`G0–G10` 防不收敛/原子撞车/大应变/脱附/骨架熔化）**：
```bash
python3 $S/run_hts.py funnel \
  --recipe <slug>/recipe.yaml \
  --pool <slug>/pool/clean_pool.csv \
  --evaluator <slug>/evaluator.py \
  --out-dir <slug>/funnel \
  --calibrate-first
```

### 第 7 步：输出三联汇总图与 7 步筛选报告（强制交付物）
第 6 步单机跑完后已自动生成；如需结合新增分析或离线看板刷新，运行：
```bash
python3 $S/run_hts.py report --project <slug> [--export-dashboard]
```
默认必产出两项核心交付物：
1. **三联汇总总览图**：`<slug>/figures/{PNG_600dpi,PDF_vector,SVG_vector}/Fig_screening_overview.{png,pdf,svg}`
   - *(a)* 五级逐级收窄筛选漏斗；*(b)* 阳性命中 vs 非活性/淘汰分组红蓝柱状图；*(c)* 二维核心物理机理散点图 + 自动挑选代表性真实晶体的 3D 高光球棍插图。
2. **7 步结构化筛选报告**：`<slug>/qa/screening_report.md`
   严格包含：**1. 筛选目标 → 2. 筛选流程与方案设计 → 3. 数据库选材与总池构成（含经典对照） → 4. 本地可用工具与预训练模型检索 → 5. 筛选工具制作、工具来源溯源与经典对照校准 → 6. 筛选执行与多维度结果分析（含自动质检与 Top 15） → 7. 三联汇总图与复核建议**。

---

## 后台自动隐形护航（不可绕过的科研红线）

- **物理契约防错（`MetricContractError`）**：评估器必须声明 `SUPPORTED_METRICS`，禁止拿能带插件去算极化/吸附等不匹配指标；演示桩仅在显式 `--allow-demo` 下允许干跑。
- **真空感知化学计量+几何去重**：自动保留 `Si2O3` vs `Si3O2` 与同空间群多晶型，同时对不同真空层厚度的相同 2D/Slab 正确去重。
- **缺字段即判失败的硬质检（`G0–G10`）**：`min_dmin_ratio` / `max_strain_pct` 缺失或超限一律拦下；按配方自动启用声子虚频（`G6`）、表面防脱附（`G7`）、MD 骨架防熔化（`G8`）、铁电极化连续性（`G9`）、凸包稳定窗口（`G10`）。

---

## 可选高阶扩展命令（按需启用，不阻塞主流程）

| 扩展能力 | 命令 |
| :--- | :--- |
| 0 K 描述符防泄漏 Group-CV + SHAP 归因 | `python3 $S/run_hts.py descriptors --project <slug>` |
| 热力学凸包能量 $E_{\text{hull}}$ 计算 | `python3 $S/run_hts.py hull --candidates <csv> --out <csv>` |
| 超算 Slurm 多节点分片 + 原子合并 | `python3 $S/run_hts.py submit --project <slug> --num-shards 16` · `run_hts.py merge --out-dir <slug>/funnel` |
| 单独补跑硬质检 / 额外 APS 标定排序图 | `python3 $S/run_hts.py qa --recipe <yaml> --results-csv <csv> --out-dir <slug>/qa` · `run_hts.py plot --project <slug>` |
| 离线 / 本地实时交互式 Web 看板 | `python3 $S/run_hts.py dashboard --project <slug> [--port 8765 \| --export-html <file>]` |
| 文献/代码库入库转为可复用配方（Mode B） | 阅读 [references/ingest-paper-to-recipe.md](./references/ingest-paper-to-recipe.md) |

## 按需查阅的参考手册

- [references/literature_knowledge_index.yaml](./references/literature_knowledge_index.yaml) — 800 篇顶刊 12 领域 51 KB 蒸馏知识索引
- [references/recipes/INDEX.md](./references/recipes/INDEX.md) — 10 大领域配方索引
- [references/golden_sentinels/INDEX.md](./references/golden_sentinels/INDEX.md) — 67 个离线标准基准晶体 CIF 库
- [references/literature_cases/INDEX.md](./references/literature_cases/INDEX.md) — 5 篇跨物理形态真机验证案例
- [references/hpc-engine-contract.md](./references/hpc-engine-contract.md) — `BaseHTSEvaluator` 开发契约与多构型接口
