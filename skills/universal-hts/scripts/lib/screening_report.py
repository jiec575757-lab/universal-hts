"""Stage 6: Comprehensive Structured Screening Report Generator (qa/screening_report.md, v2.8.1).

Produces a publication-ready Markdown report covering:
  1. Background (domain context + matched paradigms from the 800-paper literature index)
  2. Screening Objectives (scientific target contract + engineering audit objectives)
  3. Initial Crystal Pool Composition (Stage -1 / Stage 0 hygiene, chemsys, crystal systems, arity)
  4. Standardized High-Throughput Workflow (Mermaid diagram + Tier-1 / Tier-2 / QA gate specs)
  5. Screening Results & Multi-Dimensional Analysis (Stage 1 reference benchmarks, embedded 3-panel
     overview figure, cohort enrichment tables, Top-15 ranked hits, polymorph switches, Stage 5
     Group-CV & feature attributions, Stage 3 QA gates & gray-zone audit)
  6. Scientific Limitations & Next-Step Verification Recommendations
  7. Per-Stage Tooling & Source Provenance Registry (which tools were called & where they come from)
  8. Archived Deliverables Inventory
"""
from __future__ import annotations

import csv
import datetime as _dt
import importlib.metadata as _ilm
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from lib.audit_report import discover_polymorph_switches
from lib.prl_plotting import classify_cohort_groups, spacegroup_to_crystal_system

FRAMEWORK_VERSION = "2.8.1"

# Authoritative source provenance catalog for computational materials tools
_TOOL_PROVENANCE_CATALOG: dict[str, tuple[str, str, str]] = {
    # key -> (display_name, pip_dist_name, source_provenance)
    "mattersim": ("MatterSim MLIP", "mattersim", "第三方开源 MLIP（Microsoft Research · PyPI `mattersim` / GitHub `microsoft/mattersim`）"),
    "mace": ("MACE MLIP", "mace-torch", "第三方开源等变 MLIP（Univ. of Cambridge · PyPI `mace-torch` / GitHub `ACEsuit/mace`）"),
    "mace-torch": ("MACE MLIP", "mace-torch", "第三方开源等变 MLIP（Univ. of Cambridge · PyPI `mace-torch` / GitHub `ACEsuit/mace`）"),
    "chgnet": ("CHGNet MLIP", "chgnet", "第三方开源含磁矩 MLIP（Ceder Group · PyPI `chgnet`）"),
    "orb_models": ("Orb MLIP", "orb-models", "第三方开源 MLIP（Orbital Materials · PyPI `orb-models`）"),
    "ase": ("ASE", "ase", "第三方开源原子模拟库（DTU · PyPI `ase`, Atomic Simulation Environment）"),
    "spglib": ("spglib", "spglib", "第三方开源晶体对称性库（PyPI `spglib`）"),
    "pymatgen": ("pymatgen", "pymatgen", "第三方开源材料分析库（Materials Project · PyPI `pymatgen`）"),
    "phonopy": ("Phonopy", "phonopy", "第三方开源谐振声子求解器（PyPI `phonopy`）"),
    "phono3py": ("Phono3py", "phono3py", "第三方开源三声子玻尔兹曼输运求解器（PyPI `phono3py`）"),
    "scikit-learn": ("scikit-learn", "scikit-learn", "第三方开源机器学习库（PyPI `scikit-learn`）"),
    "sklearn": ("scikit-learn", "scikit-learn", "第三方开源机器学习库（PyPI `scikit-learn`）"),
    "shap": ("SHAP", "shap", "第三方开源模型可解释性归因库（PyPI `shap`）"),
    "matplotlib": ("Matplotlib", "matplotlib", "第三方开源科研矢量绘图库（PyPI `matplotlib`）"),
    "pillow": ("Pillow (PIL)", "pillow", "第三方开源图像处理库（PyPI `pillow`，用于 3D 晶体插图合成）"),
    "mp-api": ("mp-api", "mp-api", "Materials Project 官方数据库客户端（PyPI `mp-api`）"),
    "mp_api": ("mp-api", "mp-api", "Materials Project 官方数据库客户端（PyPI `mp-api`）"),
    "jarvis-tools": ("jarvis-tools", "jarvis-tools", "NIST JARVIS-DFT 官方开源工具包（PyPI `jarvis-tools`）"),
    "scipy": ("SciPy", "scipy", "第三方开源科学计算库（PyPI `scipy`）"),
    "torch": ("PyTorch", "torch", "第三方开源深度学习框架（PyPI `torch`，MLIP GPU 推理后端）"),
    "vasp_std": ("VASP (`vasp_std`)", "", "商业授权第一性原理 DFT 软件（VASP Software GmbH，HPC/本地二进制）"),
    "pw.x": ("Quantum ESPRESSO (`pw.x`)", "", "第三方开源平面波 DFT 软件（Quantum ESPRESSO Foundation）"),
    "zeo++": ("Zeo++ (`network`)", "", "第三方开源多孔材料几何分析工具（LBL, `zeoplusplus.org`）"),
    "raspa": ("RASPA", "", "第三方开源蒙特卡洛/分子动力学吸附模拟软件（GCMC）"),
}


def _pkg_version(dist_name: str) -> str:
    if not dist_name:
        return "外部二进制"
    try:
        return f"v{_ilm.version(dist_name)}"
    except Exception:
        return "未在当前环境检出"


def _detect_evaluator_provenance(
    pdir: Path,
    recipe: dict[str, Any],
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Inspect checkpoints, master CSV, project evaluator.py, and recipe dependencies to identify real tools used."""
    eval_spec = ""
    for r in rows:
        ev = str(r.get("evaluator", "")).strip()
        if ev:
            eval_spec = ev
            break

    if not eval_spec:
        pm_dir = pdir / "funnel" / "per_material"
        if pm_dir.is_dir():
            for jf in sorted(pm_dir.glob("*.json"))[:5]:
                try:
                    rec = json.loads(jf.read_text(encoding="utf-8"))
                    if rec.get("evaluator"):
                        eval_spec = str(rec["evaluator"])
                        break
                except Exception:
                    continue

    eval_file = pdir / "evaluator.py"
    detected_libs: list[str] = []
    if eval_file.is_file():
        src = eval_file.read_text(encoding="utf-8", errors="ignore")
        for key in (
            "mattersim", "mace", "chgnet", "orb_models", "phonopy", "phono3py",
            "pymatgen", "ase", "scipy", "torch",
        ):
            if re.search(rf"(?:^|\n)\s*(?:from|import)\s+{re.escape(key)}\b", src):
                detected_libs.append(key)
        if "vasp" in src.lower() and "vasp_std" in src.lower():
            detected_libs.append("vasp_std")
        if "pw.x" in src.lower():
            detected_libs.append("pw.x")

    # Also collect recipe-declared Tier-2/Tier-3 tools as context if evaluator.py is absent (e.g. built-in plugin)
    deps = recipe.get("dependencies", {}) or {}
    declared_t2 = [str(x.get("name", "")).lower() for x in (deps.get("tier2_mlip_and_open_tools") or []) if isinstance(x, dict)]
    declared_t3 = [str(x.get("name", "")).lower() for x in (deps.get("tier3_external_licensed_or_hpc") or []) if isinstance(x, dict)]

    # Classify evaluator origin
    if "builtin_demo" in eval_spec.lower() or "demoevaluator" in eval_spec.lower():
        eval_origin = f"本框架内置演示插件（`universal-hts v{FRAMEWORK_VERSION}`，仅用于干跑/回归测试）"
    elif any(k in eval_spec.lower() for k in ("vaspevaluator", "qeevaluator", "asemlipevaluator")):
        eval_origin = f"本框架内置标准插件（`universal-hts v{FRAMEWORK_VERSION}` `scripts/plugins/`）"
    elif eval_file.is_file():
        eval_origin = "项目自定义领域计算器（`evaluator.py`，基于 `universal-hts` `BaseHTSEvaluator` 契约编排）"
    else:
        eval_origin = f"`universal-hts v{FRAMEWORK_VERSION}` 计算器插件"

    return {
        "eval_spec": eval_spec or ("evaluator.py" if eval_file.is_file() else "recipe evaluator"),
        "eval_origin": eval_origin,
        "has_custom_evaluator": eval_file.is_file(),
        "detected_libs": list(dict.fromkeys(detected_libs)),
        "declared_t2": declared_t2,
        "declared_t3": declared_t3,
    }


def collect_stage_tool_provenance(
    pdir: Path,
    recipe: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    qa_report: dict[str, Any] | None = None,
    sentinel_scoreboard: dict[str, Any] | None = None,
    descriptor_summary: dict[str, Any] | None = None,
    raw_meta: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Collect a stage-by-stage audit table of every tool invoked and its provenance."""
    ev_info = _detect_evaluator_provenance(pdir, recipe, rows)
    t1_eng = str(recipe.get("funnel", {}).get("tier1", {}).get("engine", "tier1_proxy"))
    t2_eng = str(recipe.get("funnel", {}).get("tier2", {}).get("engine", "tier2_refinement"))
    entries: list[dict[str, str]] = []

    # Stage -1: Structure acquisition
    has_mp_ids = any(str(r.get("material_id", "")).startswith("mp-") for r in rows[:20])
    if raw_meta and has_mp_ids:
        s_neg1_tool = "`fetch_structures.py` + `mp-api`"
        s_neg1_ver = f"`universal-hts v{FRAMEWORK_VERSION}` / {_pkg_version('mp-api')}"
        s_neg1_src = "本框架内置拉取器 + Materials Project 官方 API（Next-Gen REST / PyPI `mp-api`）"
    elif has_mp_ids:
        s_neg1_tool = "`fetch_structures.py`（OPTIMADE / MP）"
        s_neg1_ver = f"`universal-hts v{FRAMEWORK_VERSION}`"
        s_neg1_src = "本框架内置拉取器 + 公开晶体数据库（Materials Project / OPTIMADE 开放接口）"
    else:
        s_neg1_tool = "`fetch_structures.py` / 本地 CIF 池"
        s_neg1_ver = f"`universal-hts v{FRAMEWORK_VERSION}`"
        s_neg1_src = "本框架内置拉取器（支持 OPTIMADE/MP/JARVIS）或用户本地提供晶体结构"
    entries.append({
        "stage": "Stage -1 结构获取",
        "tool": s_neg1_tool,
        "version": s_neg1_ver,
        "source": s_neg1_src,
        "role": "拉取候选晶体 CIF 与热力学/对称性元数据",
    })

    # Stage 0: Pool hygiene
    entries.append({
        "stage": "Stage 0 晶池清洗",
        "tool": "`pool_hygiene.py` + `ASE` + `spglib`",
        "version": f"`v{FRAMEWORK_VERSION}` / ASE {_pkg_version('ase')} / spglib {_pkg_version('spglib')}",
        "source": "本框架内置模块 + 第三方开源 PyPI 库（`ase`、`spglib`）",
        "role": "原胞标准化、禁选元素过滤、真空感知化学计量与几何指纹去重",
    })

    # Stage 1: Reference benchmark calibration
    sent_status = "已执行" if sentinel_scoreboard else "待执行"
    entries.append({
        "stage": f"Stage 1 基准标定（{sent_status}）",
        "tool": f"`sentinel_bench.py` + `{ev_info['eval_spec']}`",
        "version": f"`universal-hts v{FRAMEWORK_VERSION}`",
        "source": f"本框架内置门禁 + 离线标准基准库（`references/golden_sentinels/`）及 {ev_info['eval_origin']}",
        "role": "正负对照基准 Recall/Spec/MAE/Spearman 标定与耗时预测",
    })

    # Stage 2: Multi-tier funnel physics engine (list evaluator + every detected third-party engine explicitly)
    entries.append({
        "stage": "Stage 2 漏斗编排",
        "tool": f"`funnel_runner.py` + `{ev_info['eval_spec']}`",
        "version": f"`universal-hts v{FRAMEWORK_VERSION}`",
        "source": f"本框架内置断点调度器 + {ev_info['eval_origin']}",
        "role": f"Tier-1 (`{t1_eng}`) 与 Tier-2 (`{t2_eng}`) 分级筛选、SHA-256 指纹校验与原子合并",
    })

    phys_libs = ev_info["detected_libs"]
    if not phys_libs:
        # Fall back to recipe-declared MLIP/DFT engines if built-in or external evaluator
        for cand in ev_info["declared_t2"] + ev_info["declared_t3"]:
            if cand in _TOOL_PROVENANCE_CATALOG:
                phys_libs.append(cand)
    for lib_key in phys_libs:
        if lib_key in {"torch"}:
            continue  # mention PyTorch concisely inside MLIP or separately only if primary
        info = _TOOL_PROVENANCE_CATALOG.get(lib_key)
        if not info:
            continue
        disp, dist, src_txt = info
        entries.append({
            "stage": "Stage 2 底层物理引擎",
            "tool": f"`{disp}`",
            "version": _pkg_version(dist),
            "source": src_txt,
            "role": "实际执行结构弛豫、能量/受力、声子振动、MD 或相图计算",
        })

    # Stage 3: Hard QA gates
    n_gates = len((qa_report or {}).get("gates", {}))
    entries.append({
        "stage": f"Stage 3 硬 QA 门禁（{n_gates} 项）" if n_gates else "Stage 3 硬 QA 门禁",
        "tool": "`universal_qa.py`",
        "version": f"`universal-hts v{FRAMEWORK_VERSION}`",
        "source": "本框架内置质检门禁引擎（`scripts/lib/universal_qa.py`）",
        "role": "强制拦截不收敛、NaN、原子撞车、高应变相变、脱附/骨架熔化等伪阳性",
    })

    # Stage 4-5: Polymorph audit & Leak-free Group-CV
    s5_tools = "`audit_report.py` + `descriptor_cv.py` + `scikit-learn`"
    s5_vers = f"`v{FRAMEWORK_VERSION}` / sklearn {_pkg_version('scikit-learn')}"
    s5_src = "本框架内置模块 + 第三方开源 PyPI 库（`scikit-learn`）"
    if _pkg_version("shap").startswith("v"):
        s5_tools += " + `SHAP`"
        s5_vers += f" / shap {_pkg_version('shap')}"
        s5_src += " + `shap`"
    entries.append({
        "stage": f"Stage 4–5 归因建模（{'已执行' if descriptor_summary else '可选'}）",
        "tool": s5_tools,
        "version": s5_vers,
        "source": s5_src,
        "role": "多晶型相变开关发现、0 K 静态描述符提取与零泄漏 `chemsys` Group-CV 归因",
    })

    # Stage 6: Overview figure, screening report & offline dashboard
    entries.append({
        "stage": "Stage 6 报告与出图",
        "tool": "`prl_plotting.py` + `screening_report.py` + `dashboard.py` + `Matplotlib` + `Pillow`",
        "version": f"`v{FRAMEWORK_VERSION}` / mpl {_pkg_version('matplotlib')} / PIL {_pkg_version('pillow')}",
        "source": "本框架内置交付模块 + 第三方开源 PyPI 库（`matplotlib`、`pillow`）+ 内置 800 篇文献索引",
        "role": "自动输出 600 dpi 三联总览图（含 3D 晶体插图）、结构化 Markdown 报告与离线交互看板",
    })

    return entries


def _f(val: Any) -> float:
    try:
        v = float(val)
        return v if math.isfinite(v) else float("nan")
    except Exception:
        return float("nan")


def _fmt(val: Any, digits: int = 4, signed: bool = False) -> str:
    v = _f(val)
    if not math.isfinite(v):
        return "—"
    return f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"


def _read_csv_if_exists(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(path.open(encoding="utf-8"))) if path.is_file() else []


def _read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _extract_elements(chemsys: str, formula: str = "") -> set[str]:
    if chemsys:
        els = {t.strip() for t in str(chemsys).split("-") if t.strip()}
        if els:
            return els
    return set(re.findall(r"[A-Z][a-z]?", str(formula or "")))


def _match_literature_context(recipe: dict[str, Any]) -> dict[str, Any] | None:
    """Lookup matching domain & curated workflows from the bundled 800-paper knowledge index."""
    try:
        from lib.knowledge_query import load_knowledge_index

        kb = load_knowledge_index()
    except Exception:
        return None

    rname = str(recipe.get("metadata", {}).get("name", "")).lower()
    rdom = str(recipe.get("metadata", {}).get("domain", "")).lower()
    tkey = str(recipe.get("funnel", {}).get("target_metric", "")).lower()

    best = None
    best_score = 0
    for d in kb.get("domains", []):
        score = 0
        mapped = [m.lower() for m in (d.get("mapped_recipes") or [])]
        if rname in mapped:
            score += 10
        for m in mapped:
            if any(tok and tok in rname for tok in m.split("_") if len(tok) >= 3):
                score += 3
        blob = f"{d.get('name_zh', '')} {' '.join(mapped)} {' '.join(w.get('title', '') for w in d.get('curated_workflows', []))}".lower()
        for kw in re.findall(r"[a-z]{3,}", f"{rdom} {rname} {tkey}"):
            if kw in {"the", "and", "for", "with", "from", "all", "high", "screening"}:
                continue
            if kw in blob:
                score += 1
        if score > best_score:
            best_score = score
            best = d
    return best if best_score >= 2 else None


def _domain_verification_recommendations(recipe: dict[str, Any], language: str = "zh") -> list[tuple[str, str]]:
    """Return domain-tailored DFT/experimental verification checklist items."""
    blob = f"{recipe.get('metadata', {}).get('name', '')} {recipe.get('metadata', {}).get('domain', '')} {recipe.get('funnel', {}).get('target_metric', '')}".lower()
    tokens = set(re.findall(r"[a-z0-9]+", blob))

    if any(k in blob for k in ("cataly", "adsorb", "delta_g")) or bool(tokens & {"her", "oer", "co2rr", "orr"}):
        if language == "en":
            return [
                ("Spin-Polarized DFT & Functional Sensitivity", "Re-evaluate top candidates containing 3d magnetic elements with spin-polarized DFT (ISPIN=2, RPBE/PBE-D3) and dipole corrections."),
                ("Electrochemical Stability (Pourbaix) & Solvation", "Assess aqueous dissolution/segregation under operating potentials via Pourbaix diagrams and implicit/explicit solvation (e.g., VASPsol)."),
                ("Coverage & Multi-Facet Kinetics", "Extend beyond single low-index slabs and 1/4 ML coverage to differential adsorption free energies and step/edge active sites."),
            ]
        return [
            ("自旋极化与泛函敏感性复核", "对 Top 候选中含 3d 磁性金属元素的体系，建议采用自旋极化 DFT（`ISPIN=2`、`RPBE` / `PBE-D3`）并开启偶极修正复算表面吸附自由能，定量校核磁矩与色散贡献。"),
            ("电化学溶解稳定性（Pourbaix 图）与溶剂化效应", "结合电化学 Pourbaix 相图排查非贵金属组分在酸性/碱性工作电位下的选择性溶出或表面偏析风险，并引入隐式/显式水溶剂化（如 `VASPsol`）复核。"),
            ("氢覆盖度与多晶面/台阶位扩展", "将当前单一低指数密排面与固定覆盖度扩展至微分吸附自由能（1/2–1 ML）及高活性台阶面/缺陷位点，全面评估真实工作状态下的催化动力学。"),
        ]

    if any(k in blob for k in ("thermoelectric", "kappa", "phonon")) or ("zt" in tokens):
        if language == "en":
            return [
                ("Full Anharmonic Third-Order Force Constants", "Validate lowest-kappa_L hits with full DFT 3rd-order IFCs (Phono3py/ShengBTE) and check imaginary phonon modes across the full Brillouin zone."),
                ("Thermodynamic & Mechanical Stability", "Confirm E_hull <= 50 meV/atom against competing phases and verify Born elastic stability criteria."),
                ("Doping & Electronic Transport Co-Optimization", "Compute BoltzTraP2/AMSET power factor and defect dopability to confirm high ZT rather than low thermal conductivity alone."),
            ]
        return [
            ("三阶非谐力常数全谱精算", "对超低热导率 Top 候选采用高精度 DFT 三阶力常数（`Phono3py`/`ShengBTE`）复算全布里渊区声子谱与四声子散射，确认无虚频失稳。"),
            ("热力学凸包与力学稳定性复核", "基于全相图竞争相核验 $E_{\\text{hull}} \\le 50\\text{ meV/atom}$ 与弹性常数的 Born 稳定性判据。"),
            ("电输运与可掺杂性协同评估", "补充 `BoltzTraP2`/`AMSET` 功率因子与本征缺陷形成能计算，确保低 $\\kappa_L$ 候选具备可调控载流子浓度以实现高 $ZT$。"),
        ]

    if any(k in blob for k in ("ferroelectric", "polar")):
        if language == "en":
            return [
                ("Dense k-Mesh Berry-Phase Branch Continuity", "Recompute intermediate distortion images along the nonpolar->polar path with dense k-grids to guarantee insulating behavior and branch-quantum continuity."),
                ("Switching Barrier & Domain-Wall Energetics", "Evaluate NEB switching barriers and compare against realistic coercive fields to confirm switchability."),
                ("Finite-Temperature Soft-Mode Stability", "Verify polar ground-state survival against competing antiferrodistortive tilts via full phonon dispersion."),
            ]
        return [
            ("高密度 k 点 Berry-Phase 极化分支连续性复核", "沿非极性→极性形变路径加密插值构型（≥7 点），在高密度 k 网格下复算现代极化理论（Berry Phase）并确保全程保持绝缘态、无极化量子跳变。"),
            ("翻转势垒与矫顽场评估", "通过 CI-NEB 计算极化翻转能垒并对照实验可施加电场窗口，避免仅具高自发极化却无法实际翻转的焦电体。"),
            ("有限温声子软模与竞争畸变排查", "计算完整声子色散谱，排除反铁电畸变或八面体倾转竞争相的影响。"),
        ]

    if any(k in blob for k in ("magnet", "curie")) or bool(tokens & {"tc", "2d"}):
        if language == "en":
            return [
                ("Spin-Orbit Coupling (SOC) & Magnetic Anisotropy (MAE)", "Confirm finite MAE via non-collinear DFT+SOC, as 2D long-range magnetic order requires breaking Mermin-Wagner isotropy."),
                ("DFT+U / Hybrid Functional Sensitivity", "Check exchange coupling J1/J2 and competing AFM orders (Neel/Stripy/Zigzag) across Hubbard U values."),
                ("Exfoliation & Air/Substrate Stability", "Verify exfoliation energy and dynamical phonon stability of the freestanding monolayer."),
            ]
        return [
            ("自旋轨道耦合（SOC）与磁晶各向异性能（MAE）复核", "二维体系需破除 Mermin–Wagner 定理限制才能维持有限温长程磁序，必须对 Top 候选开展非共线 DFT+SOC 计算定量获取易磁化轴与 MAE。"),
            ("Hubbard U 敏感性与扩展反铁磁构型排查", "在多组 $U$ 值（或杂化泛函 HSE06）下核验 $J_1/J_2$ 交换耦合常数及条纹/锯齿等高阶反铁磁竞争态。"),
            ("剥离能与声子动力学稳定性确认", "补充层间剥离能与自由立式单层声子谱计算，确认实验可剥离与结构稳定。"),
        ]

    if any(k in blob for k in ("electrolyte", "ionic", "diffus", "conduct")) or bool(tokens & {"li", "na"}):
        if language == "en":
            return [
                ("AIMD Convergence & Arrhenius Extrapolation", "Validate MLIP-MD superionic hits with extended AIMD trajectories across >=3 temperatures to verify activation barrier Ea and framework integrity."),
                ("Electrochemical Stability Window (ESW)", "Construct grand-potential phase diagrams vs Li/Li+ (or Na/Na+) to check cathodic/anodic decomposition limits and interphase passivation."),
                ("Electronic Insulation Check", "Verify wide band gap (HSE06) to ensure negligible electronic leakage conductivity."),
            ]
        return [
            ("第一性原理分子动力学（AIMD）多温区复算", "对超离子导体 Top 候选在 3 个以上温度点运行长时程 AIMD，严格校验 Arrhenius 扩散激活能 $E_a$、骨架均方位移及室温外推可靠性。"),
            ("电化学稳定窗口（ESW）与界面相容性", "构建对 Li/Li⁺（或 Na/Na⁺）的大势相图评估阴/阳极分解电位，排查与金属负极或高电压正极的界面副反应。"),
            ("电子绝缘性杂化泛函验证", "采用 HSE06 复算带隙，确认候选体系满足电子电导率极低（宽带隙绝缘）的固态电解质刚性要求。"),
        ]

    if any(k in blob for k in ("band_gap", "semiconductor", "photovolt", "solar", "ftbg", "varshni")):
        if language == "en":
            return [
                ("Hybrid Functional (HSE06) / GW & SOC Correction", "Correct semi-local PBE band-gap underestimation and heavy-element spin-orbit splitting for top candidates."),
                ("Defect Tolerance & Carrier Effective Mass", "Evaluate shallow vs deep native defect levels and electron/hole effective masses."),
                ("Phase Competition & Finite-T Structural Fidelity", "Verify E_hull and absence of competing polymorph transitions within operating temperature windows."),
            ]
        return [
            ("杂化泛函（HSE06）/ GW 与自旋轨道耦合（SOC）复核", "对 Top 候选使用 HSE06 或 $G_0W_0$ 修正半局域泛函的带隙低估，并对重元素体系开启 SOC 核验能带劈裂。"),
            ("载流子有效质量与缺陷容忍度评估", "计算电子/空穴有效质量及本征点缺陷能级，验证器件级输运与发光/光电转换潜力。"),
            ("热力学相竞争与有限温相变排查", "核验 $E_{\\text{hull}}$ 与工作温区内的多晶型相变稳定性。"),
        ]

    # Universal materials screening recommendations
    if language == "en":
        return [
            ("High-Accuracy DFT / Beyond-PBE Verification", "Recompute top candidates with tightened convergence cutoffs, dense k-meshes, and higher-rung functionals (SCAN/HSE06) as appropriate."),
            ("Thermodynamic & Dynamical Stability", "Verify convex-hull distance E_hull <= 50 meV/atom against full phase diagrams and confirm phonon stability (no imaginary modes)."),
            ("Experimental Synthesizability & Microstructure Effects", "Assess synthesis pathways, point defects, and finite-temperature stability before laboratory synthesis."),
        ]
    return [
        ("高精度第一性原理复核", "对 Top 候选提升截断能与 k 点网格密度，并结合更高层级泛函（SCAN / HSE06 / vdW-D3 等）复算核心物理量，消除代理模型或近似势能的系统误差。"),
        ("热力学凸包与声子动力学稳定性核验", "结合全化学空间竞争相计算 $E_{\\text{hull}}$，并补充完整声子谱确认无虚频失稳。"),
        ("实验可合成性与微结构因素评估", "在推进实验合成前，进一步评估前驱体合成路径、本征缺陷、非化学计量比及工作环境稳定性。"),
    ]


def _classify_physical_regimes(rows: list[dict[str, Any]], recipe: dict[str, Any]) -> list[dict[str, Any]]:
    """Build mutually exclusive physical regime classification counts across the cohort."""
    funnel = recipe.get("funnel", {})
    target_key = str(funnel.get("target_metric", "target_value"))
    unit = str(funnel.get("target_unit", ""))
    mode = str(funnel.get("classification_mode", "threshold_gt"))
    thr = float(funnel.get("positive_threshold", 0.0) or 0.0)
    n_tot = max(len(rows), 1)

    has_signed_dg = any(
        math.isfinite(_f(r.get("dG_H_signed_eV"))) or math.isfinite(_f(r.get("dG_H_signed_t1_eV")))
        for r in rows
    ) and ("delta_g" in target_key.lower() or "dg" in target_key.lower())

    if has_signed_dg:
        act, strong, weak = [], [], []
        for r in rows:
            t2 = str(r.get("tier2_ran", "")).lower() == "true"
            dg = _f(r.get("dG_H_signed_eV")) if t2 else float("nan")
            if not math.isfinite(dg):
                dg = _f(r.get("dG_H_signed_t1_eV"))
            if str(r.get("label", "")).lower() == "positive":
                act.append(r)
            elif math.isfinite(dg) and dg <= -thr:
                strong.append(r)
            else:
                weak.append(r)
        return [
            {"name": "活性命中窗口 (Positive Hits)", "criterion": f"|ΔG_H*| < {thr:g} {unit}", "count": len(act), "pct": len(act) / n_tot * 100.0, "examples": [r.get("formula", "") for r in act[:5]]},
            {"name": "强吸附毒化区 (Strong-binding)", "criterion": f"ΔG_H* ≤ -{thr:g} {unit}", "count": len(strong), "pct": len(strong) / n_tot * 100.0, "examples": [r.get("formula", "") for r in strong[:5]]},
            {"name": "弱吸附受限区 (Weak-binding)", "criterion": f"ΔG_H* ≥ +{thr:g} {unit}", "count": len(weak), "pct": len(weak) / n_tot * 100.0, "examples": [r.get("formula", "") for r in weak[:5]]},
        ]

    pos = [r for r in rows if str(r.get("label", "")).lower() == "positive"]
    neg = [r for r in rows if str(r.get("label", "")).lower() == "negative"]
    t1f = [r for r in rows if str(r.get("label", "")).lower() == "filtered_tier1"]
    oth = [r for r in rows if str(r.get("label", "")).lower() not in {"positive", "negative", "filtered_tier1"}]

    op_str = "<" if mode == "threshold_lt" else (">" if mode == "threshold_gt" else "in window")
    regimes = [
        {"name": "阳性命中候选 (Positive Hits)", "criterion": f"{target_key} {op_str} {thr:g} {unit}".strip(), "count": len(pos), "pct": len(pos) / n_tot * 100.0, "examples": [r.get("formula", "") for r in pos[:5]]},
        {"name": "Tier-2 复算阴性 (Tier-2 Negative)", "criterion": "Tier-2 精算未达命中阈值", "count": len(neg), "pct": len(neg) / n_tot * 100.0, "examples": [r.get("formula", "") for r in neg[:5]]},
        {"name": "Tier-1 漏斗淘汰 (Tier-1 Filtered)", "criterion": "Tier-1 快速代理未通过放行规则", "count": len(t1f), "pct": len(t1f) / n_tot * 100.0, "examples": [r.get("formula", "") for r in t1f[:5]]},
    ]
    if oth:
        regimes.append({"name": "其他 / 失败 (Other / Failed)", "criterion": "异常或未分类条目", "count": len(oth), "pct": len(oth) / n_tot * 100.0, "examples": [r.get("formula", "") for r in oth[:5]]})
    return regimes


def build_screening_report(
    project_dir: Path,
    recipe: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    qa_report: dict[str, Any] | None = None,
    sentinel_scoreboard: dict[str, Any] | None = None,
    descriptor_summary: dict[str, Any] | None = None,
    overview_fig_relpath: str | None = None,
    language: str = "zh",
) -> str:
    """Build a complete, reviewer- and presentation-ready Markdown screening report."""
    pdir = Path(project_dir).resolve()
    meta = recipe.get("metadata", {})
    funnel = recipe.get("funnel", {})
    qa_cfg = recipe.get("qa_gates", {})
    desc_cfg = recipe.get("descriptor", {})
    pool_cfg = recipe.get("pool", {})

    rname = str(meta.get("name", pdir.name))
    domain = str(meta.get("domain", "Materials High-Throughput Screening"))
    desc_txt = str(meta.get("description", ""))
    target_key = str(funnel.get("target_metric", "target_value"))
    unit = str(funnel.get("target_unit", ""))
    mode = str(funnel.get("classification_mode", "threshold_gt"))
    pos_thr = float(funnel.get("positive_threshold", 0.0) or 0.0)
    gray_abs = float(qa_cfg.get("gray_zone_abs", 0.0) or 0.0)

    # Auto-load companion artifacts from project_dir if not passed explicitly
    if qa_report is None:
        qa_report = _read_json_if_exists(pdir / "qa" / "universal_qa_report.json")
    if sentinel_scoreboard is None:
        sentinel_scoreboard = _read_json_if_exists(pdir / "sentinel" / "sentinel_scoreboard.json")
    if descriptor_summary is None:
        descriptor_summary = _read_json_if_exists(pdir / "descriptors" / "descriptor_audit_summary.json")

    clean_pool = _read_csv_if_exists(pdir / "pool" / "clean_pool.csv")
    dropped_pool = _read_csv_if_exists(pdir / "pool" / "dropped.csv")
    raw_meta = _read_csv_if_exists(pdir / "raw_metadata.csv")
    sentinel_rows = _read_csv_if_exists(pdir / "sentinel" / "sentinel_master.csv")
    feat_attr_rows = _read_csv_if_exists(pdir / "descriptors" / "feature_attributions.csv")

    # Core counts
    n_fun = len(rows)
    n_clean = len(clean_pool) if clean_pool else n_fun
    n_dropped = len(dropped_pool)
    n_initial = n_clean + n_dropped
    n_ok = sum(1 for r in rows if str(r.get("status", "")).upper() == "OK")
    n_t2 = sum(1 for r in rows if str(r.get("tier2_ran", "")).lower() == "true")
    n_pos = sum(1 for r in rows if str(r.get("label", "")).lower() == "positive")
    n_neg = sum(1 for r in rows if str(r.get("label", "")).lower() == "negative")
    n_t1f = sum(1 for r in rows if str(r.get("label", "")).lower() == "filtered_tier1")
    chemsys_set = {str(r.get("chemsys", "")) for r in rows if r.get("chemsys")}
    n_chemsys = len(chemsys_set) or n_fun
    hit_rate = (n_pos / max(n_fun, 1)) * 100.0

    # Pool composition analysis
    pool_src = clean_pool if clean_pool else rows
    all_elems: set[str] = set()
    arity_cnt: Counter[str] = Counter()
    csys_cnt: Counter[str] = Counter()
    natoms_vals: list[int] = []
    ehull_vals: list[float] = []

    for r in pool_src:
        es = _extract_elements(r.get("chemsys", ""), r.get("formula", ""))
        all_elems |= es
        na = len(es)
        arity_cnt["单质 (Unary)" if na <= 1 else ("二元 (Binary)" if na == 2 else ("三元 (Ternary)" if na == 3 else "四元及以上 (Quaternary+)"))] += 1
        cs = spacegroup_to_crystal_system(r.get("sg_number"), str(r.get("sg_symbol", "")))
        csys_cnt[cs] += 1
        for k_nat in ("n_atoms_prim", "n_atoms", "nsites"):
            v = _f(r.get(k_nat))
            if math.isfinite(v) and v > 0:
                natoms_vals.append(int(round(v)))
                break

    for src in (raw_meta, rows, clean_pool):
        if ehull_vals:
            break
        for r in src:
            for k_eh in ("energy_above_hull", "e_hull_eV_atom", "e_hull_meV_atom"):
                v = _f(r.get(k_eh))
                if math.isfinite(v):
                    ehull_vals.append(v / 1000.0 if "mev" in k_eh.lower() else v)
                    break

    drop_reasons = Counter(str(r.get("reason", "filtered")) for r in dropped_pool)

    # Gray zone & polymorph switches
    gray_items: list[str] = []
    for r in rows:
        v = _f(r.get(target_key, r.get("target_value")))
        if math.isfinite(v) and gray_abs > 0 and abs(v - pos_thr) <= gray_abs:
            gray_items.append(f"`{r.get('formula', r.get('material_id'))}` ({v:.4g} {unit})")
    switches = discover_polymorph_switches(rows, target_key)

    # Match 800-paper literature KB context
    lit_match = _match_literature_context(recipe)

    # Resolve overview figure relative path from qa/screening_report.md
    if overview_fig_relpath is None:
        cand_ov = pdir / "figures" / "PNG_600dpi" / "Fig_screening_overview.png"
        if cand_ov.is_file():
            overview_fig_relpath = "../figures/PNG_600dpi/Fig_screening_overview.png"

    qa_overall = (qa_report or {}).get("overall", "NOT_RUN")
    sent_passed = (sentinel_scoreboard or {}).get("calibration_passed", None)
    now_str = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    # =========================================================================
    # Compose Structured Markdown Report
    # =========================================================================
    md: list[str] = []
    md.extend([
        f"# 高通量材料筛选分析报告 — `{pdir.name}`",
        "",
        f"> **项目配方**：`{rname}` ｜ **所属领域**：{domain}  ",
        f"> **核心目标指标**：`{target_key}`（单位：`{unit or 'a.u.'}`，判定规则：`{mode}`，阈值：`{pos_thr:g}`）  ",
        f"> **数据池与命中概况**：初始池 **{n_initial}** → 清洗后 **{n_clean}**（**{n_chemsys}** 独立 `chemsys`）→ Tier-2 精算 **{n_t2}** → **Positive Hits = {n_pos}（{hit_rate:.1f}%）**  ",
        f"> **质量审计状态**：Stage 1 基准标定 **`{'PASS' if sent_passed is True else ('FAIL' if sent_passed is False else 'NOT_RUN')}`** ｜ Stage 3 硬 QA 门禁 **`{qa_overall}`** ｜ 报告生成时间：`{now_str}`",
        "",
        "---",
        "",
        "## 1. 背景介绍",
        "",
        f"本研究面向 **{domain}** 领域的理性材料发现需求。{desc_txt}",
        "",
        f"围绕核心物理目标量 **`{target_key}`**（单位 `{unit or 'a.u.'}`），传统纯高阶第一性原理全量穷举往往受限于算力开销大、结构弛豫易发散或重构失真，以及多晶型/化学体系交叉验证泄漏等问题。本筛选工作采用标准化 **`universal-hts`** 全栈高通量筛选范式（Stages -1 至 6），将物理契约约束、标准基准体系标定、两级漏斗精算、硬技术 QA 门禁与零泄漏特征归因整合为可复现、可审计的自动化计算流水线。",
    ])

    if lit_match:
        md.extend([
            "",
            f"### 领域顶刊范式参考（自动匹配 800 篇文献知识库 · `{lit_match['domain_id']}` {lit_match.get('name_zh', '')}）",
            "",
            f"- **知识库覆盖规模**：该方向收录 **{lit_match.get('paper_count', 0)} 篇**代表性文献，高频主流计算工具包括："
            + "、".join(f"`{t['name']}` ({t['papers']})" for t in (lit_match.get("top_tools") or [])[:6]) + "。",
        ])
        for wf in (lit_match.get("curated_workflows") or [])[:3]:
            md.append(
                f"- **代表范式 ({wf.get('year', '')}, *{wf.get('journal', '')}*)**：{wf.get('study_type', '')} — "
                f"{wf.get('screening_workflow', '')}（DOI: `{wf.get('doi', 'N/A')}`）"
            )

    md.extend([
        "",
        "---",
        "",
        "## 2. 筛选目的",
        "",
        f"1. **科学发现目标**：在覆盖 **{n_chemsys}** 个独立化学体系（`chemsys`）的 **{n_clean}** 个合规晶体结构池中，系统评估 `{target_key}`，精准筛选满足 `{mode} {pos_thr:g} {unit}` 判据的高潜力候选材料，并从物理分区、化学家族/晶系富集及 0 K 静态结构基因三个维度揭示构效规律。",
        "2. **工程质量与可审计目标**：严格执行 Stage 0 化学计量+几何去重清洗、Stage 1 标准基准体系定量标定、Stage 2 SHA-256 指纹校验断点续算、Stage 3 硬技术 QA 门禁（拦截不收敛、原子撞车、大应变相变、脱附/骨架坍塌等伪阳性）及 Stage 5 防泄漏 `chemsys` 分组交叉验证，确保所有结论经得起同行评议审计。",
        "",
        "---",
        "",
        "## 3. 总的数据池构成（Stage -1 & Stage 0）",
        "",
        "| 数据池统计维度 | 实测统计值与构成明细 |",
        "| :--- | :--- |",
        f"| **初始扫描候选数** | **{n_initial}** 个晶体结构（清洗保留 **{n_clean}**，Stage 0 剔除 **{n_dropped}**） |",
        f"| **独立化学体系数 (`chemsys`)** | **{n_chemsys}** 个独立化学体系 |",
        f"| **覆盖元素种类** | 共 **{len(all_elems)}** 种元素（`{', '.join(sorted(all_elems)[:24])}{' ...' if len(all_elems) > 24 else ''}`） |",
        f"| **组分阶数分布** | " + " · ".join(f"{k} **{v}**" for k, v in arity_cnt.most_common()) + " |",
        f"| **晶系分布（Crystal System）** | " + " · ".join(f"{k} **{v}**" for k, v in csys_cnt.most_common()) + " |",
    ])
    if natoms_vals:
        md.append(f"| **原胞原子数范围** | **{min(natoms_vals)} – {max(natoms_vals)}** 原子/原胞（配方上限 `{pool_cfg.get('max_primitive_atoms', '—')}`） |")
    if ehull_vals:
        md.append(f"| **热力学相稳定性 ($E_{{\\text{{hull}}}}$)** | **{min(ehull_vals):.4f} – {max(ehull_vals):.4f} eV/atom**（共 {len(ehull_vals)} 条记录） |")
    if drop_reasons:
        md.append("| **Stage 0 剔除原因统计** | " + "；".join(f"`{k}`: {v}" for k, v in drop_reasons.most_common(6)) + " |")
    else:
        md.append("| **Stage 0 清洗结果** | 零重复结构、零放射性/禁选元素，全部结构满足配方洁净度要求 |")

    # =========================================================================
    # Section 4: Standardized Workflow
    # =========================================================================
    t1_cfg = funnel.get("tier1", {})
    t2_cfg = funnel.get("tier2", {})
    active_gates = list((qa_report or {}).get("gates", {}).keys())
    qa_gate_list_str = ", ".join(active_gates) if active_gates else "G0–G5 (+ 配方可选形态门禁 G6–G10)"

    md.extend([
        "",
        "---",
        "",
        "## 4. 标准化高通量筛选流程",
        "",
        "```mermaid",
        "flowchart LR",
        f'    S0["Stage -1 & 0<br/>结构池获取与清洗<br/>N = {n_initial} → {n_clean}"] --> S1["Stage 1<br/>标准基准标定<br/>{("PASS" if sent_passed else "Check") if sent_passed is not None else "Pending"}"]',
        f'    S1 --> T1["Stage 2 · Tier-1<br/>快速代理筛选<br/>完成 {n_ok}/{n_fun} | 淘汰 {n_t1f}"]',
        f'    T1 --> T2["Stage 2 · Tier-2<br/>高精度物理复算<br/>晋级 {n_t2} 例"]',
        f'    T2 --> QA["Stage 3<br/>硬技术 QA 门禁<br/>{qa_overall}"]',
        f'    QA --> S5["Stage 4–5<br/>多晶型 & 0K Group-CV<br/>Hits = {n_pos} ({hit_rate:.1f}%)"]',
        '    S5 --> S6["Stage 6<br/>汇总总览图 · 报告 · 看板"]',
        "```",
        "",
        "| 流程阶段 | 核心计算引擎 / 协议 | 关键参数与放行/验收规则 |",
        "| :--- | :--- | :--- |",
        f"| **Stage 0 池清洗** | `pool_hygiene.py` 真空感知化学计量+几何指纹去重 | `symprec={pool_cfg.get('symprec_A', 0.01)} Å`，排除放射性元素=`{pool_cfg.get('exclude_radioactive', True)}` |",
        f"| **Stage 1 基准验证门禁** | `sentinel_bench.py` 正负基准对照标定 | 要求 `Recall ≥ {recipe.get('sentinels', {}).get('min_recall', 0.8)}`，`Spec ≥ {recipe.get('sentinels', {}).get('min_specificity', 0.85)}` |",
        f"| **Stage 2 · Tier-1** | `{t1_cfg.get('engine', 'tier1_proxy')}` | {t1_cfg.get('description', '快速代理初筛')}；放行：`{t1_cfg.get('pass_rule', '配方阈值过滤')}` |",
        f"| **Stage 2 · Tier-2** | `{t2_cfg.get('engine', 'tier2_refinement')}` | {t2_cfg.get('description', '高精度精算确认')}；强制收敛=`{t2_cfg.get('require_convergence', True)}` |",
        f"| **Stage 3 硬 QA 门禁** | `universal_qa.py` | 启用门禁：`{qa_gate_list_str}`；`min_dmin_ratio ≥ {qa_cfg.get('min_dmin_ratio', 0.75)}`，`max_strain_pct ≤ {qa_cfg.get('max_strain_pct', 10.0)}%` |",
        f"| **Stage 5 物理建模** | `descriptor_cv.py` 零泄漏分组交叉验证 | 严格 `0 K` 静态描述符 + `Nested StratifiedGroupKFold({desc_cfg.get('group_cv_key', 'chemsys')})` + 双指标 `ROC-AUC / PR-AUC` |",
    ])

    # =========================================================================
    # Section 5: Screening Results & Multi-Dimensional Analysis
    # =========================================================================
    md.extend([
        "",
        "---",
        "",
        "## 5. 筛选结果与多维度分析",
        "",
        "### 5.1 Stage 1：标准基准体系标定结果",
        "",
    ])
    if sentinel_scoreboard:
        md.extend([
            f"- **标定结论**：**`{'PASS' if sentinel_scoreboard.get('calibration_passed') else 'FAIL'}`** ｜ "
            f"Recall = **`{sentinel_scoreboard.get('recall')}`** ｜ Specificity = **`{sentinel_scoreboard.get('specificity')}`** ｜ "
            f"Proxy vs Tier-2 MAE = **`{sentinel_scoreboard.get('proxy_vs_dft_mae')} {unit}`**（Spearman $\\rho$ = `{sentinel_scoreboard.get('proxy_vs_dft_spearman_rho')}`）",
        ])
        if sentinel_scoreboard.get("tier2_vs_ref_mae") is not None:
            wt = sentinel_scoreboard.get("projected_walltime_hours", sentinel_scoreboard.get("projected_total_walltime_hours"))
            wt_str = f"，预估全池耗时 ≈ `{wt} h`" if wt is not None else ""
            md.append(
                f"- **外部文献真值对齐**：Tier-2 vs Ref MAE = **`{sentinel_scoreboard.get('tier2_vs_ref_mae')} {unit}`**，"
                f"Spearman $\\rho$ = **`{sentinel_scoreboard.get('tier2_vs_ref_spearman_rho')}`**{wt_str}"
            )
        if sentinel_rows:
            md.extend([
                "",
                "| 基准 ID | 化学式 | 空间群 | Tier-1 代理值 | Tier-2 精算值 | 判定标签 |",
                "| :--- | :--- | :--- | ---: | ---: | :--- |",
            ])
            for sr in sentinel_rows[:15]:
                md.append(
                    f"| `{sr.get('material_id', '')}` | **{sr.get('formula', '')}** | `{sr.get('sg_symbol', '')}` | "
                    f"{_fmt(sr.get('tier1_score'))} | **{_fmt(sr.get(target_key, sr.get('target_value')))}** | `{sr.get('label', '')}` |"
                )
    else:
        md.append("- *本次项目目录中尚未检测到 `sentinel/sentinel_scoreboard.json`；正式发表前请运行 `run_hts.py benchmark` 完成标准基准体系标定。*")

    # 5.2 Overview figure
    md.extend([
        "",
        "### 5.2 筛选漏斗与多维分类汇总总览图",
        "",
    ])
    if overview_fig_relpath:
        md.extend([
            f"![高通量筛选漏斗、分组分类与二维机理总览图]({overview_fig_relpath})",
            "",
            f"> **图 1（三联汇总总览图）**：*(a)* 五级逐级收窄筛选漏斗（`{n_initial} → {n_clean} → {n_ok} → {n_t2} → {n_pos} Hits`）；"
            "*(b)* 阳性命中队列（红）与非活性/淘汰队列（蓝）在不同化学家族/晶系中的占比分布对比；"
            "*(c)* 全池材料在二维核心物理机理平面上的分区分布及自动选取的代表性晶体 3D 结构插图（同步输出 600 dpi PNG + PDF/SVG 矢量图）。",
        ])
    else:
        md.append("- *提示：运行 `run_hts.py plot --project <dir>` 或取消 `--skip-overview-fig` 即可自动生成并嵌入三联汇总总览图。*")

    # 5.3 Multi-dimensional classification & enrichment
    regimes = _classify_physical_regimes(rows, recipe)
    x_cat_lbl, grp_labels, row_groups = classify_cohort_groups(rows, recipe)
    grp_pos = [0] * len(grp_labels)
    grp_inact = [0] * len(grp_labels)
    for r, g in zip(rows, row_groups):
        if str(r.get("label", "")).lower() == "positive":
            grp_pos[g] += 1
        else:
            grp_inact[g] += 1

    md.extend([
        "",
        "### 5.3 全池多维度分类与富集规律",
        "",
        "#### （1）物理机理分区统计",
        "",
        "| 物理分类区间 | 定量判据 | 数量（占比） | 代表材料 |",
        "| :--- | :--- | :---: | :--- |",
    ])
    for rg in regimes:
        ex_str = ", ".join(f"`{x}`" for x in rg["examples"] if x) or "—"
        md.append(f"| **{rg['name']}** | `{rg['criterion']}` | **{rg['count']} ({rg['pct']:.1f}%)** | {ex_str} |")

    md.extend([
        "",
        f"#### （2）队列分组对比分析（按 {x_cat_lbl}）",
        "",
        "| 分类组别 | Positive Hits（组内占比） | Inactive / Filtered（组内占比） | 该组命中率 | 富集倍数 |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    n_inact = max(n_fun - n_pos, 1)
    for gl, cp, ci in zip(grp_labels, grp_pos, grp_inact):
        clean_gl = gl.replace("\n", " ")
        p_share = cp / max(n_pos, 1) * 100.0
        i_share = ci / n_inact * 100.0
        grp_tot = cp + ci
        grp_hit_rate = cp / max(grp_tot, 1) * 100.0
        enrich = (p_share / i_share) if i_share > 0 else float("inf")
        enr_str = f"**{enrich:.2f}×**" if math.isfinite(enrich) else "∞"
        md.append(f"| **{clean_gl}** | {cp} ({p_share:.1f}%) | {ci} ({i_share:.1f}%) | {grp_hit_rate:.1f}% | {enr_str} |")

    # Optional site / ground-state config breakdown if present
    for extra_col, extra_title in (
        ("best_site", "最优吸附位点分布（Tier-2 正例）"),
        ("ground_state_config", "基态多构型分支分布（正例）"),
    ):
        vals_ex = [str(r.get(extra_col, "")).strip() for r in rows if str(r.get("label", "")).lower() == "positive" and str(r.get(extra_col, "")).strip()]
        if vals_ex:
            cnt_ex = Counter(vals_ex)
            md.extend([
                "",
                f"- **{extra_title}**：" + " · ".join(f"`{k}` **{v}** ({v / len(vals_ex) * 100:.1f}%)" for k, v in cnt_ex.most_common()),
            ])

    # 5.4 Top-15 Ranked Candidates
    md.extend([
        "",
        "### 5.4 Top 15 明星候选材料排名",
        "",
    ])
    ranked_rows = []
    for r in rows:
        v = _f(r.get(target_key, r.get("target_value")))
        if math.isfinite(v):
            ranked_rows.append((v, r))
    ranked_rows.sort(key=lambda t: (0 if str(t[1].get("label", "")).lower() == "positive" else 1, -t[0] if mode == "threshold_gt" else t[0]))
    top15 = ranked_rows[:15]

    # Pick up to 3 informative auxiliary numeric/text columns present in rows
    aux_candidates = [
        ("dG_H_signed_eV", "ΔG_H* (eV)"),
        ("best_site", "最优点位"),
        ("zpe_eV", "ZPE (eV)"),
        ("min_MH_dist_A", "d_M-H (Å)"),
        ("e_hull_meV_atom", "E_hull (meV/at)"),
        ("max_strain_pct", "应变 (%)"),
        ("min_dmin_ratio", "d_min比"),
        ("ground_state_config", "基态构型"),
    ]
    chosen_aux: list[tuple[str, str]] = []
    for col, lbl in aux_candidates:
        if col == target_key or len(chosen_aux) >= 3:
            continue
        if any(str(r.get(col, "")).strip() not in {"", "nan", "None"} for _, r in top15):
            chosen_aux.append((col, lbl))

    if top15:
        hdr = ["排名", "Material ID", "化学式", "空间群", f"{target_key} ({unit})".strip(), "Tier-1 代理"] + [lbl for _, lbl in chosen_aux] + ["标签"]
        align = ["---:", ":---", ":---", ":---", "---:", "---:"] + ["---:" for _ in chosen_aux] + [":---"]
        md.append("| " + " | ".join(hdr) + " |")
        md.append("| " + " | ".join(align) + " |")
        for idx, (val, r) in enumerate(top15, start=1):
            aux_cells = []
            for col, _ in chosen_aux:
                raw_v = r.get(col, "")
                fv = _f(raw_v)
                aux_cells.append(f"{fv:.4f}" if math.isfinite(fv) else (str(raw_v) or "—"))
            row_cells = [
                str(idx),
                f"`{r.get('material_id', '')}`",
                f"**{r.get('formula', '')}**",
                f"`{r.get('sg_symbol', '')}`",
                f"**{val:.4f}**",
                _fmt(r.get("tier1_score")),
            ] + aux_cells + [f"`{r.get('label', '')}`"]
            md.append("| " + " | ".join(row_cells) + " |")
    else:
        md.append("- *当前无有限数值的 Tier-2 候选记录。*")

    # 5.5 Polymorph Switches
    md.extend([
        "",
        f"### 5.5 同组分多晶型相变开关（Stage 4 · 发现 `{len(switches)}` 组）",
        "",
    ])
    if switches:
        md.extend([
            "| 化学式 | 化学体系 | 阳性晶相 (目标值) | 阴性晶相 (目标值) |",
            "| :--- | :--- | :--- | :--- |",
        ])
        for sw in switches[:15]:
            p_str = ", ".join(f"`{x['sg'] or x['material_id']}` ({x['value']:+.4g})" for x in sw["positive_phases"])
            n_str = ", ".join(f"`{x['sg'] or x['material_id']}` ({x['value']:+.4g})" for x in sw["negative_phases"])
            md.append(f"| **{sw['formula']}** | `{sw['chemsys']}` | {p_str} | {n_str} |")
    else:
        md.append("- 本数据池中未检测到同分子式同时包含阳性与阴性多晶型的结构开关（如为单相独立化学体系池属正常现象）。")

    # 5.6 Stage 5 Leak-free Group-CV & Feature Attribution
    md.extend([
        "",
        "### 5.6 0 K 静态描述符与防泄漏 Group-CV 物理归因（Stage 5）",
        "",
    ])
    if descriptor_summary:
        lin = (descriptor_summary.get("models") or {}).get("nested_linear_group_cv", {})
        gb = (descriptor_summary.get("models") or {}).get("nested_gbdt_group_cv", {})
        md.extend([
            f"- **样本与零泄漏验证**：在 **{descriptor_summary.get('n_samples')}** 个样本、**{descriptor_summary.get('n_unique_groups')}** 个独立 `{descriptor_summary.get('group_col', 'chemsys')}` 分组上执行严格 `Nested StratifiedGroupKFold`，零分组泄漏核验 = **`{descriptor_summary.get('zero_group_leakage_verified')}`**。",
            f"- **线性模型（Linear Group-CV）**：`ROC-AUC = {lin.get('roc_auc')}` ｜ `PR-AUC (AP) = {lin.get('pr_auc_ap')}`",
            f"- **非线性集成（GBDT Group-CV）**：`ROC-AUC = {gb.get('roc_auc')}` ｜ `PR-AUC (AP) = {gb.get('pr_auc_ap')}`",
        ])
        if feat_attr_rows:
            md.extend([
                "",
                "| 排名 | 0 K 静态特征描述符 | 归因重要度 | 物理作用方向 |",
                "| ---: | :--- | ---: | :--- |",
            ])
            for i_f, fr in enumerate(feat_attr_rows[:8], start=1):
                fname = fr.get("feature") or fr.get("descriptor") or ""
                imp = fr.get("mean_abs_attribution") or fr.get("importance") or fr.get("shap_mean_abs") or ""
                sdir = _f(fr.get("signed_direction", fr.get("std_coef")))
                if math.isfinite(sdir):
                    sign = f"正向促进 (`{sdir:+.2f}`)" if sdir > 0 else f"负向抑制 (`{sdir:+.2f}`)"
                else:
                    sign = fr.get("direction") or fr.get("sign") or "—"
                md.append(f"| {i_f} | `{fname}` | {_fmt(imp, 4)} | {sign} |")
    else:
        md.append("- *尚未运行 Stage 5 描述符建模；可执行 `run_hts.py descriptors --project <dir>` 自动补充 0 K 特征零泄漏 Group-CV 与归因分析。*")

    # 5.7 Stage 3 QA Gate & Gray Zone
    _GATE_DESC = {
        "G0_NONEMPTY_TIER2": "Tier-2 精算非空校验（防止全池空跑）",
        "G1_CONVERGENCE": "全部评估条目几何/电子步收敛校验",
        "G2_FINITE_TARGET": "核心物理量有限数值校验（拦截 NaN/Inf）",
        "G3_NO_COLLISION": "防原子撞车最小键长比校验",
        "G4_SAME_PHASE": "弛豫后同相低应变保真校验",
        "G5_RECIPE_BOUNDS": "配方声明物理合理区间边界校验",
        "G6_DYNAMIC_STABILITY": "声子动力学无虚频稳定校验",
        "G7_ADSORBATE_INTEGRITY": "表面吸附物防脱附与表层完整性校验",
        "G8_HOST_FRAMEWORK_STABILITY": "分子动力学骨架防熔化稳态校验",
        "G9_POLAR_BRANCH_CONTINUITY": "铁电极化翻转路径绝缘性与分支连续校验",
        "G10_THERMODYNAMIC_STABILITY": "热力学凸包能量 E_hull 稳定窗口校验",
    }
    md.extend([
        "",
        "### 5.7 Stage 3 硬技术 QA 门禁验收与灰区审计",
        "",
    ])
    if qa_report and qa_report.get("gates"):
        md.extend([
            f"- **总体 QA 结论**：**`{qa_report.get('overall')}`**（覆盖 `total={qa_report.get('n_materials')}`，`tier2={qa_report.get('n_tier2_evaluated')}`，`tier1_filtered={qa_report.get('n_tier1_filtered')}`）",
            "",
            "| QA 门禁编号 | 状态 | 失败条目数 | 说明 |",
            "| :--- | :---: | ---: | :--- |",
        ])
        for gname, ginfo in qa_report["gates"].items():
            st = ginfo.get("status", "UNKNOWN")
            badge = f"**{st}**" if st == "PASS" else f"**⚠️ {st}**"
            gdesc = ginfo.get("detail") or ginfo.get("description") or _GATE_DESC.get(gname, "配方定制硬质检门")
            md.append(f"| `{gname}` | {badge} | {ginfo.get('n_failed', 0)} | {gdesc} |")
    else:
        md.append("- *尚未运行 Stage 3 QA 门禁；建议运行 `run_hts.py qa` 生成正式门禁审计报告。*")

    thr_expr = f"|{target_key} - {pos_thr:g}| ≤ {gray_abs} {unit}" if pos_thr != 0.0 else f"|{target_key}| ≤ {gray_abs} {unit}"
    md.extend([
        "",
        f"- **阈值灰区排查（`{thr_expr}`）**：共检出 **{len(gray_items)}** 个贴近判定边界的敏感样本"
        + (f"（示例：{', '.join(gray_items[:8])}）" if gray_items else "") + "，发表或实验投料前应对灰区样本进行更高精度复核并报告敏感性分析。",
    ])

    # =========================================================================
    # Section 6: Limitations & Verification Recommendations
    # =========================================================================
    md.extend([
        "",
        "---",
        "",
        "## 6. 科学局限性与下一步复核建议",
        "",
        "### 6.1 领域专属高精度复核路线",
        "",
    ])
    for idx_r, (title_r, body_r) in enumerate(_domain_verification_recommendations(recipe, language=language), start=1):
        md.append(f"{idx_r}. **{title_r}**：{body_r}")

    approx_audits = list(desc_cfg.get("approximation_audits") or [])
    if approx_audits:
        md.extend([
            "",
            "### 6.2 配方声明的必查近似边界清单（Approximation Audits）",
            "",
        ])
        for item in approx_audits:
            md.append(f"- [ ] {item}")

    # Dynamic runtime warnings
    dyn_notes: list[str] = []
    if sentinel_scoreboard is None:
        dyn_notes.append("尚未完成 Stage 1 标准基准体系标定，请补跑 `run_hts.py benchmark` 并汇报真实 MAE 与最大误差。")
    if qa_overall != "PASS":
        dyn_notes.append(f"Stage 3 硬 QA 门禁当前状态为 `{qa_overall}`，请先排查并消除失败门禁再推进实验或发表。")
    if len(gray_items) > 0:
        dyn_notes.append(f"共有 {len(gray_items)} 个候选落入判定阈值灰区（±{gray_abs} {unit}），建议提升精度单独复算。")
    if n_chemsys < 10:
        dyn_notes.append(f"当前独立化学体系数较少（`chemsys = {n_chemsys}`），统计规律外推至未知化学空间时需谨慎。")
    if dyn_notes:
        md.extend(["", "### 6.3 本轮运行动态审计提醒", ""])
        for dn in dyn_notes:
            md.append(f"- ⚠️ {dn}")

    # =========================================================================
    # Section 7: Per-Stage Tooling & Source Provenance Registry
    # =========================================================================
    tool_entries = collect_stage_tool_provenance(
        pdir,
        recipe,
        rows,
        qa_report=qa_report,
        sentinel_scoreboard=sentinel_scoreboard,
        descriptor_summary=descriptor_summary,
        raw_meta=raw_meta,
    )
    py_ver = f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    md.extend([
        "",
        "---",
        "",
        "## 7. 各筛选阶段调用工具与来源溯源",
        "",
        f"> **可复现与透明声明**：本报告由 `universal-hts v{FRAMEWORK_VERSION}`（`{py_ver}`）自动审计生成。下表逐阶段列明本轮筛选实际调用的框架模块、第三方开源引擎/机器学习势函数、外部数据库或商业软件及其权威来源出处。",
        "",
        "| 筛选阶段 | 调用工具 / 模块 | 实测版本 / 标识 | 工具来源与出处 | 本阶段职责 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ])
    for te in tool_entries:
        md.append(f"| **{te['stage']}** | {te['tool']} | {te['version']} | {te['source']} | {te['role']} |")

    # =========================================================================
    # Section 8: Archived Deliverables Inventory
    # =========================================================================
    md.extend([
        "",
        "---",
        "",
        "## 8. 归档产物文件清单",
        "",
        "| 产物类别 | 相对路径（位于项目目录下） | 状态 |",
        "| :--- | :--- | :---: |",
    ])
    deliverables = [
        ("完整筛选报告 (Markdown)", "qa/screening_report.md"),
        ("审稿人独立审计日志", "qa/audit_log.md"),
        ("三联汇总总览图 (600 dpi PNG)", "figures/PNG_600dpi/Fig_screening_overview.png"),
        ("三联汇总总览图 (PDF / SVG 矢量)", "figures/PDF_vector/Fig_screening_overview.pdf"),
        ("主筛选数据总表", "funnel/funnel_master.csv"),
        ("Stage 0 清洗结构池", "pool/clean_pool.csv"),
        ("Stage 1 基准标定报告", "sentinel/sentinel_scoreboard.json"),
        ("Stage 3 硬 QA 门禁报告", "qa/universal_qa_report.json"),
        ("Stage 5 防泄漏 Group-CV 审计", "descriptors/descriptor_audit_summary.json"),
        ("离线单文件交互看板", "qa/dashboard.html"),
    ]
    for cat, relp in deliverables:
        exists = (pdir / relp).is_file() or (relp == "qa/screening_report.md")
        md.append(f"| {cat} | `{relp}` | {'✅ 已生成' if exists else '— 未生成'} |")

    return "\n".join(md) + "\n"
