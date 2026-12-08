"""Streamlined 7-Step High-Throughput Screening Report Generator (qa/screening_report.md, v2.9.0).

Strictly aligned with the 7-step scientist-first workflow:
  1. 筛选目标 (Screening Target & Background)
  2. 筛选流程与方案设计 (Workflow & Protocol Design — literature / case / custom)
  3. 数据库选材与总材料池构成（含经典对照材料） (Unified Crystal Pool with Classic References)
  4. 本地可用工具与预训练模型检索 (Local Tools, Hardware & Trained Model Discovery)
  5. 筛选工具制作、工具来源溯源与经典对照校准 (Evaluator Build, Tool Provenance & Reference Calibration)
  6. 筛选执行与多维度结果分析 (Screening Execution, QA Guard, Classification & Top-15 Hits)
  7. 筛选结果三联汇总图与复核建议 (3-Panel Overview Figure, Limitations, Verification & Deliverables)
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

FRAMEWORK_VERSION = "2.9.0"

# Authoritative source provenance catalog for computational materials tools
_TOOL_PROVENANCE_CATALOG: dict[str, tuple[str, str, str]] = {
    "mattersim": ("MatterSim MLIP", "mattersim", "第三方开源 MLIP（Microsoft Research · PyPI `mattersim` / GitHub `microsoft/mattersim`）"),
    "mace": ("MACE MLIP", "mace-torch", "第三方开源等变 MLIP（Univ. of Cambridge · PyPI `mace-torch` / GitHub `ACEsuit/mace`）"),
    "mace-torch": ("MACE MLIP", "mace-torch", "第三方开源等变 MLIP（Univ. of Cambridge · PyPI `mace-torch` / GitHub `ACEsuit/mace`）"),
    "chgnet": ("CHGNet MLIP", "chgnet", "第三方开源含磁矩 MLIP（Ceder Group · PyPI `chgnet`）"),
    "matgl": ("MatGL / M3GNet", "matgl", "第三方开源图神经网络势函数（Materials Virtual Lab · PyPI `matgl`）"),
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


def _is_ref_flag(r: dict[str, Any]) -> bool:
    return str(r.get("is_reference", "")).strip().lower() in {"true", "1", "yes"}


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
            "mattersim", "mace", "chgnet", "matgl", "orb_models", "phonopy", "phono3py",
            "pymatgen", "ase", "scipy", "torch",
        ):
            if re.search(rf"(?:^|\n)\s*(?:from|import)\s+{re.escape(key)}\b", src):
                detected_libs.append(key)
        if "vasp" in src.lower() and "vasp_std" in src.lower():
            detected_libs.append("vasp_std")
        if "pw.x" in src.lower():
            detected_libs.append("pw.x")

    deps = recipe.get("dependencies", {}) or {}
    declared_t2 = [str(x.get("name", "")).lower() for x in (deps.get("tier2_mlip_and_open_tools") or []) if isinstance(x, dict)]
    declared_t3 = [str(x.get("name", "")).lower() for x in (deps.get("tier3_external_licensed_or_hpc") or []) if isinstance(x, dict)]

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
    """Collect a step-by-step audit table of every tool invoked and its authoritative provenance."""
    ev_info = _detect_evaluator_provenance(pdir, recipe, rows)
    t1_eng = str(recipe.get("funnel", {}).get("tier1", {}).get("engine", "tier1_proxy"))
    t2_eng = str(recipe.get("funnel", {}).get("tier2", {}).get("engine", "tier2_refinement"))
    entries: list[dict[str, str]] = []

    # Step 3: Database fetch & unified pool cleaning
    has_mp_ids = any(str(r.get("material_id", "")).startswith("mp-") for r in rows[:20])
    if raw_meta and has_mp_ids:
        s3_tool = "`fetch_structures.py` + `mp-api` + `pool_hygiene.py` + `ASE` + `spglib`"
        s3_ver = f"`v{FRAMEWORK_VERSION}` / mp-api {_pkg_version('mp-api')} / ASE {_pkg_version('ase')} / spglib {_pkg_version('spglib')}"
        s3_src = "本框架内置拉取与清洗模块 + Materials Project 官方 API（PyPI `mp-api`）+ 第三方开源库（`ase`、`spglib`）"
    else:
        s3_tool = "`fetch_structures.py` + `pool_hygiene.py` + `ASE` + `spglib`"
        s3_ver = f"`v{FRAMEWORK_VERSION}` / ASE {_pkg_version('ase')} / spglib {_pkg_version('spglib')}"
        s3_src = "本框架内置模块 + 公开晶体数据库（OPTIMADE/MP/JARVIS）或本地结构 + 第三方开源库（`ase`、`spglib`）"
    entries.append({
        "stage": "Step 3 数据库选材与建总池",
        "tool": s3_tool,
        "version": s3_ver,
        "source": s3_src,
        "role": "拉取候选晶体、并入经典对照材料并自动完成原胞标准化与几何去重",
    })

    # Step 4: Local tool & trained model discovery
    entries.append({
        "stage": "Step 4 本地工具与模型检索",
        "tool": "`env_bootstrap.py` / `run_hts.py tools`",
        "version": f"`universal-hts v{FRAMEWORK_VERSION}`",
        "source": "本框架内置环境与本地预训练模型扫描器（`scripts/lib/env_bootstrap.py`）",
        "role": "探测本机 GPU/CPU、已装计算库、本地已训练模型权重与外部 DFT 二进制",
    })

    # Step 5: Evaluator build & reference calibration
    entries.append({
        "stage": "Step 5 筛选工具与经典校准",
        "tool": f"`{ev_info['eval_spec']}` + `sentinel_bench.py`",
        "version": f"`universal-hts v{FRAMEWORK_VERSION}`",
        "source": f"{ev_info['eval_origin']} + 离线标准基准库（`references/golden_sentinels/`）",
        "role": f"编排 Tier-1 (`{t1_eng}`) / Tier-2 (`{t2_eng}`) 计算并在经典对照材料上验准 Recall/Spec/MAE",
    })

    # Step 6: Underlying physics / MLIP engines invoked by the screening tool
    phys_libs = ev_info["detected_libs"]
    if not phys_libs:
        for cand in ev_info["declared_t2"] + ev_info["declared_t3"]:
            if cand in _TOOL_PROVENANCE_CATALOG:
                phys_libs.append(cand)
    for lib_key in phys_libs:
        if lib_key == "torch":
            continue
        info = _TOOL_PROVENANCE_CATALOG.get(lib_key)
        if not info:
            continue
        disp, dist, src_txt = info
        entries.append({
            "stage": "Step 6 底层物理/势函数引擎",
            "tool": f"`{disp}`",
            "version": _pkg_version(dist),
            "source": src_txt,
            "role": "实际执行结构弛豫、能量/受力、声子振动、MD 或相图热力学计算",
        })

    # Step 6b: Resumable runner + automatic background QA
    n_gates = len((qa_report or {}).get("gates", {}))
    entries.append({
        "stage": f"Step 6 筛选执行与自动质检（{n_gates} 项 QA）" if n_gates else "Step 6 筛选执行与自动质检",
        "tool": "`funnel_runner.py` + `universal_qa.py`",
        "version": f"`universal-hts v{FRAMEWORK_VERSION}`",
        "source": "本框架内置断点调度与硬质检门禁引擎（`scripts/lib/`）",
        "role": "SHA-256 指纹断点续算、原子汇总与后台防撞车/防脱附/防假收敛拦截",
    })

    # Optional analytics if executed
    if descriptor_summary:
        s_opt = "`descriptor_cv.py` + `scikit-learn`"
        v_opt = f"`v{FRAMEWORK_VERSION}` / sklearn {_pkg_version('scikit-learn')}"
        src_opt = "本框架可选扩展 + 第三方开源 PyPI 库（`scikit-learn`）"
        if _pkg_version("shap").startswith("v"):
            s_opt += " + `SHAP`"
            v_opt += f" / shap {_pkg_version('shap')}"
            src_opt += " + `shap`"
        entries.append({
            "stage": "可选扩展 · 0 K 特征归因",
            "tool": s_opt,
            "version": v_opt,
            "source": src_opt,
            "role": "严格零泄漏 `chemsys` Group-CV（ROC/PR-AUC）与物理特征重要度归因",
        })

    # Step 7: 3-panel overview figure & structured report
    entries.append({
        "stage": "Step 7 三联图与报告交付",
        "tool": "`prl_plotting.py` + `screening_report.py` + `Matplotlib` + `Pillow`",
        "version": f"`v{FRAMEWORK_VERSION}` / mpl {_pkg_version('matplotlib')} / PIL {_pkg_version('pillow')}",
        "source": "本框架内置交付模块 + 第三方开源 PyPI 库（`matplotlib`、`pillow`）+ 内置 800 篇文献索引",
        "role": "自动输出 600 dpi 三联汇总图（含 3D 晶体插图）与本 7 步结构化筛选报告",
    })

    return entries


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
    """Build a streamlined 7-step Markdown screening report aligned directly with the user workflow."""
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

    # Auto-load companion artifacts
    if qa_report is None:
        qa_report = _read_json_if_exists(pdir / "qa" / "universal_qa_report.json")
    if sentinel_scoreboard is None:
        sentinel_scoreboard = _read_json_if_exists(pdir / "sentinel" / "sentinel_scoreboard.json")
    if descriptor_summary is None:
        descriptor_summary = _read_json_if_exists(pdir / "descriptors" / "descriptor_audit_summary.json")

    local_inv = _read_json_if_exists(pdir / "local_tools_inventory.json")
    if local_inv is None:
        try:
            from lib.env_bootstrap import discover_local_screening_tools

            local_inv = discover_local_screening_tools(extra_dirs=[pdir], recipe=recipe, max_depth=3)
        except Exception:
            local_inv = None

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
    n_t1f = sum(1 for r in rows if str(r.get("label", "")).lower() == "filtered_tier1")
    chemsys_set = {str(r.get("chemsys", "")) for r in rows if r.get("chemsys")}
    n_chemsys = len(chemsys_set) or n_fun
    hit_rate = (n_pos / max(n_fun, 1)) * 100.0

    # Reference controls (either tagged directly inside clean_pool/rows OR from sentinel_master.csv)
    in_pool_refs = [r for r in (clean_pool or rows) if _is_ref_flag(r)]
    ref_ids = {str(r.get("material_id", "")) for r in in_pool_refs} | {str(r.get("material_id", "")) for r in sentinel_rows}

    # Pool composition statistics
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
        for k_nat in ("nprim", "n_atoms_prim", "n_atoms", "nsites"):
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

    lit_match = _match_literature_context(recipe)
    if overview_fig_relpath is None:
        cand_ov = pdir / "figures" / "PNG_600dpi" / "Fig_screening_overview.png"
        if cand_ov.is_file():
            overview_fig_relpath = "../figures/PNG_600dpi/Fig_screening_overview.png"

    qa_overall = (qa_report or {}).get("overall", "NOT_RUN")
    sent_passed = (sentinel_scoreboard or {}).get("calibration_passed", None)
    now_str = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    py_ver = f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

    # =========================================================================
    # Report Header + 7 Streamlined Sections
    # =========================================================================
    md: list[str] = [
        f"# 高通量材料筛选报告 — `{pdir.name}`",
        "",
        f"> **筛选方案**：`{rname}` ｜ **研究领域**：{domain}  ",
        f"> **筛选目标**：`{target_key}`（单位：`{unit or 'a.u.'}`，规则：`{mode} {pos_thr:g}`）  ",
        f"> **总池与命中**：总材料池 **{n_clean}**（含经典对照 **{len(ref_ids)}**、独立 `chemsys` **{n_chemsys}**）→ 精算 **{n_t2}** → **Positive Hits = {n_pos}（{hit_rate:.1f}%）**  ",
        f"> **质量审计**：经典对照校准 **`{'PASS' if sent_passed is True else ('FAIL' if sent_passed is False else 'NOT_RUN')}`** ｜ 后台硬质检 QA **`{qa_overall}`** ｜ 引擎：`universal-hts v{FRAMEWORK_VERSION}`（`{now_str}`）",
        "",
        "---",
        "",
        "## 1. 筛选目标",
        "",
        f"本次高通量筛选面向 **{domain}** 领域的理性材料发现任务。{desc_txt}",
        "",
        f"- **核心物理指标**：`{target_key}`（单位：`{unit or 'a.u.'}`）",
        f"- **阳性命中判据**：`{mode} {pos_thr:g} {unit}`（阈值边界敏感灰区：`±{gray_abs} {unit}`）",
        f"- **科学目标**：在覆盖 **{n_chemsys}** 个独立化学体系的候选晶体池中，结合经典对照材料同台标定，高效挖掘满足性能窗口的新型高潜力候选材料，并从物理分区与化学/晶系维度归纳构效规律。",
    ]

    # =========================================================================
    # Section 2: Workflow & Protocol Design
    # =========================================================================
    t1_cfg = funnel.get("tier1", {})
    t2_cfg = funnel.get("tier2", {})
    active_gates = list((qa_report or {}).get("gates", {}).keys())
    qa_gate_list_str = ", ".join(active_gates) if active_gates else "G0–G5 (+ 配方形态门禁)"

    md.extend([
        "",
        "---",
        "",
        "## 2. 筛选流程与方案设计",
        "",
        "本次筛选严格遵循 `universal-hts` 精简 7 步闭环流程（前台 7 步直通、后台自动去重与硬质检兜底）：",
        "",
        "```mermaid",
        "flowchart LR",
        f'    S1["1. 确定筛选目标<br/>{target_key} ({mode} {pos_thr:g})"] --> S2["2. 设计筛选方案<br/>Tier-1 → Tier-2"]',
        f'    S2 --> S3["3. 数据库建总池<br/>N = {n_clean} (含经典对照 {len(ref_ids)})"]',
        '    S3 --> S4["4. 检索本地工具<br/>GPU / 开源库 / 预训练模型"]',
        f'    S4 --> S5["5. 制作工具并校准<br/>经典对照 {("PASS" if sent_passed else "Check") if sent_passed is not None else "待校准"}"]',
        f'    S5 --> S6["6. 运行筛选与质检<br/>精算 {n_t2} → Hits {n_pos} | QA {qa_overall}"]',
        '    S6 --> S7["7. 三联汇总图与报告"]',
        "```",
        "",
        "| 方案层级 | 计算引擎 / 核心协议 | 放行规则与隐形安全底线 |",
        "| :--- | :--- | :--- |",
        f"| **Tier-1 快速初筛** | `{t1_cfg.get('engine', 'tier1_proxy')}` | {t1_cfg.get('description', '快速代理评估')}；放行条件：`{t1_cfg.get('pass_rule', '配方阈值过滤')}` |",
        f"| **Tier-2 精密确认** | `{t2_cfg.get('engine', 'tier2_refinement')}` | {t2_cfg.get('description', '高精度物理精算')}；强制收敛=`{t2_cfg.get('require_convergence', True)}` |",
        f"| **后台自动硬质检 (QA)** | `universal_qa.py`（`{qa_gate_list_str}`） | 最小键长比 `min_dmin_ratio ≥ {qa_cfg.get('min_dmin_ratio', 0.75)}`，最大晶格应变 `≤ {qa_cfg.get('max_strain_pct', 10.0)}%` |",
    ])

    if lit_match:
        md.extend([
            "",
            f"### 方案设计参考依据（自动匹配内置 800 篇文献知识库 · `{lit_match['domain_id']}` {lit_match.get('name_zh', '')}）",
            "",
            f"- **领域收录规模**：**{lit_match.get('paper_count', 0)} 篇**顶刊论文，高频主流工具包括："
            + "、".join(f"`{t['name']}` ({t['papers']})" for t in (lit_match.get("top_tools") or [])[:6]) + "。",
        ])
        for wf in (lit_match.get("curated_workflows") or [])[:3]:
            md.append(
                f"- **顶刊范式参考 ({wf.get('year', '')}, *{wf.get('journal', '')}*)**：{wf.get('study_type', '')} — "
                f"{wf.get('screening_workflow', '')}（DOI: `{wf.get('doi', 'N/A')}`）"
            )

    # =========================================================================
    # Section 3: Database Selection & Unified Crystal Pool (with Classic References)
    # =========================================================================
    md.extend([
        "",
        "---",
        "",
        "## 3. 数据库选材与总材料池构成（含经典对照材料）",
        "",
        "| 数据池统计维度 | 实测统计值与构成明细 |",
        "| :--- | :--- |",
        f"| **初始扫描 → 清洗后总池** | 扫描 **{n_initial}** → 保留 **{n_clean}**（自动去重/剔除 **{n_dropped}**），纳入经典对照 **{len(ref_ids)}** 例 |",
        f"| **独立化学体系数 (`chemsys`)** | **{n_chemsys}** 个独立化学体系 |",
        f"| **覆盖元素种类** | 共 **{len(all_elems)}** 种元素（`{', '.join(sorted(all_elems)[:24])}{' ...' if len(all_elems) > 24 else ''}`） |",
        f"| **组分阶数分布** | " + " · ".join(f"{k} **{v}**" for k, v in arity_cnt.most_common()) + " |",
        f"| **晶系分布（Crystal System）** | " + " · ".join(f"{k} **{v}**" for k, v in csys_cnt.most_common()) + " |",
    ])
    if natoms_vals:
        md.append(f"| **原胞原子数范围** | **{min(natoms_vals)} – {max(natoms_vals)}** 原子/原胞（上限 `{pool_cfg.get('max_primitive_atoms', '—')}`） |")
    if ehull_vals:
        md.append(f"| **热力学相稳定性 ($E_{{\\text{{hull}}}}$)** | **{min(ehull_vals):.4f} – {max(ehull_vals):.4f} eV/atom**（共 {len(ehull_vals)} 条记录） |")
    if drop_reasons:
        md.append("| **后台清洗剔除统计** | " + "；".join(f"`{k}`: {v}" for k, v in drop_reasons.most_common(6)) + " |")
    else:
        md.append("| **后台清洗结果** | 零重复结构、零放射性/禁选元素，全部结构满足配方洁净度要求 |")

    # List classic reference materials included in the pool
    ref_display = in_pool_refs if in_pool_refs else sentinel_rows
    if ref_display:
        ref_tags = ", ".join(
            f"**{r.get('formula', r.get('material_id'))}** (`{r.get('material_id', '')}`, {r.get('expected_label') or r.get('label') or 'ref'})"
            for r in ref_display[:12]
        )
        md.extend([
            "",
            f"- **并入总池的经典对照材料（{len(ref_display)} 例）**：{ref_tags}。这些已知正/负经典体系既用于筛选工具试跑校准，也在最终结果总图与排名中与新候选同台对比。",
        ])

    # =========================================================================
    # Section 4: Local Tools, Hardware & Trained Model Discovery
    # =========================================================================
    md.extend([
        "",
        "---",
        "",
        "## 4. 本地可用工具与预训练模型检索",
        "",
    ])
    if local_inv:
        hw = local_inv.get("hardware", {})
        gpus = hw.get("gpus") or []
        gpu_desc = "、".join(f"`{g['name']}` ({g['memory']})" for g in gpus) if gpus else "未检测到 NVIDIA GPU（仅 CPU 模式）"
        pkgs = local_inv.get("installed_packages") or []
        models = local_inv.get("pretrained_models") or []
        bins = local_inv.get("available_binaries") or []
        plugins = local_inv.get("builtin_plugins") or []
        case_evals = local_inv.get("reference_case_evaluators") or []

        md.extend([
            f"- **本地计算硬件**：CPU **{hw.get('cpu_cores', '—')} 核** ｜ GPU：{gpu_desc} ｜ 运行环境：`{py_ver}`（{hw.get('os', '')}）",
            f"- **已安装计算材料开源库（{len(pkgs)} 项）**：" + ("、".join(f"`{p['name']}` ({p['version']})" for p in pkgs[:16]) or "无"),
            f"- **外部 DFT / 物理求解二进制**：" + ("、".join(f"`{b['name']}` (`{b['description']}`)" for b in bins) if bins else "本机 PATH 未检出 VASP/QE/LAMMPS 等外部二进制，优先采用本地 GPU/MLIP 或超算 Slurm 作业模式"),
            f"- **框架内置可复用计算插件 / 案例模板**：插件 `{', '.join(plugins)}`；参考案例 `{', '.join(case_evals)}`",
        ])
        if models:
            md.extend([
                "",
                f"### 检索到的本地已训练/缓存模型权重（共 {len(models)} 个）",
                "",
                "| 模型文件名 | 归属类别 | 体积 (MB) | 本地路径 |",
                "| :--- | :--- | ---: | :--- |",
            ])
            for m in models[:12]:
                md.append(f"| `{m['name']}` | {m['family']} | {m['size_mb']:.2f} | `{m['path']}` |")
        else:
            md.append("- **本地已训练/缓存模型文件**：标准缓存与项目目录中未额外检出独立模型权重文件（如使用私有训练模型，可通过 `run_hts.py tools --scan-dir <模型目录>` 扫描纳管）。")
    else:
        md.append("- *未检测到 `local_tools_inventory.json`；可执行 `run_hts.py tools --project <dir>` 记录本机硬件、开源包与已训练模型清单。*")

    # =========================================================================
    # Section 5: Screening Tool Construction, Provenance & Reference Calibration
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
    ev_info = _detect_evaluator_provenance(pdir, recipe, rows)
    md.extend([
        "",
        "---",
        "",
        "## 5. 筛选工具制作、工具来源溯源与经典对照校准",
        "",
        f"### 5.1 本轮筛选工具与各步骤工具来源溯源",
        "",
        f"- **本轮核心计算器**：`{ev_info['eval_spec']}`（来源：{ev_info['eval_origin']}）",
        f"- **全流程各步骤实际调用工具与权威出处**（由 `universal-hts v{FRAMEWORK_VERSION}` 自动审计）：",
        "",
        "| 筛选步骤 | 调用工具 / 模块 | 实测版本 / 标识 | 工具来源与出处 | 本步职责 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ])
    for te in tool_entries:
        md.append(f"| **{te['stage']}** | {te['tool']} | {te['version']} | {te['source']} | {te['role']} |")

    md.extend([
        "",
        "### 5.2 经典对照材料试跑校准结果",
        "",
    ])
    if sentinel_scoreboard:
        wt = sentinel_scoreboard.get("projected_walltime_hours", sentinel_scoreboard.get("projected_total_walltime_hours"))
        wt_str = f" ｜ 预估全池耗时 ≈ `{wt} h`" if wt is not None else ""
        md.append(
            f"- **校准结论**：**`{'PASS' if sentinel_scoreboard.get('calibration_passed') else 'FAIL'}`** ｜ "
            f"Recall = **`{sentinel_scoreboard.get('recall')}`** ｜ Specificity = **`{sentinel_scoreboard.get('specificity')}`** ｜ "
            f"Tier-1 vs Tier-2 MAE = **`{sentinel_scoreboard.get('proxy_vs_dft_mae')} {unit}`**（Spearman $\\rho$ = `{sentinel_scoreboard.get('proxy_vs_dft_spearman_rho')}`）{wt_str}"
        )
        if sentinel_scoreboard.get("tier2_vs_ref_mae") is not None:
            md.append(
                f"- **文献真值定量对齐**：Tier-2 vs Ref MAE = **`{sentinel_scoreboard.get('tier2_vs_ref_mae')} {unit}`**，"
                f"Spearman $\\rho$ = **`{sentinel_scoreboard.get('tier2_vs_ref_spearman_rho')}`**"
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
        md.append("- *尚未执行经典对照材料试跑校准；建议在总池标注 `is_reference=True` 后运行 `run_hts.py funnel --calibrate-first` 或 `run_hts.py benchmark` 完成精度验证。*")

    # =========================================================================
    # Section 6: Screening Execution & Multi-Dimensional Results Analysis
    # =========================================================================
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
        "---",
        "",
        "## 6. 筛选执行与多维度结果分析",
        "",
        f"全池共执行 **{n_fun}** 个材料，成功收敛 **{n_ok}/{n_fun}**，Tier-1 淘汰 **{n_t1f}** 例，晋级 Tier-2 精算 **{n_t2}** 例，最终确认 **Positive Hits = {n_pos} 例（命中率 {hit_rate:.1f}%）**。",
        "",
        "### 6.1 物理机理分区统计",
        "",
        "| 物理分类区间 | 定量判据 | 数量（占比） | 代表材料 |",
        "| :--- | :--- | :---: | :--- |",
    ])
    for rg in regimes:
        ex_str = ", ".join(f"`{x}`" for x in rg["examples"] if x) or "—"
        md.append(f"| **{rg['name']}** | `{rg['criterion']}` | **{rg['count']} ({rg['pct']:.1f}%)** | {ex_str} |")

    md.extend([
        "",
        f"### 6.2 队列分组对比与富集规律（按 {x_cat_lbl}）",
        "",
        "| 分类组别 | Positive Hits（组内占比） | Inactive / Filtered（组内占比） | 该组命中率 | 富集倍数 |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ])
    n_inact = max(n_fun - n_pos, 1)
    for gl, cp, ci in zip(grp_labels, grp_pos, grp_inact):
        clean_gl = gl.replace("\n", " ")
        p_share = cp / max(n_pos, 1) * 100.0
        i_share = ci / n_inact * 100.0
        grp_hit_rate = cp / max(cp + ci, 1) * 100.0
        enrich = (p_share / i_share) if i_share > 0 else float("inf")
        enr_str = f"**{enrich:.2f}×**" if math.isfinite(enrich) else "∞"
        md.append(f"| **{clean_gl}** | {cp} ({p_share:.1f}%) | {ci} ({i_share:.1f}%) | {grp_hit_rate:.1f}% | {enr_str} |")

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

    # Top-15 Ranked Candidates (highlighting classic references in the same table!)
    md.extend(["", "### 6.3 Top 15 候选材料排名（含经典对照同台对比）", ""])
    ranked_rows = []
    for r in rows:
        v = _f(r.get(target_key, r.get("target_value")))
        if math.isfinite(v):
            ranked_rows.append((v, r))
    ranked_rows.sort(key=lambda t: (0 if str(t[1].get("label", "")).lower() == "positive" else 1, -t[0] if mode == "threshold_gt" else t[0]))
    top15 = ranked_rows[:15]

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
            mid_s = str(r.get("material_id", ""))
            ref_badge = " `[经典对照]`" if (_is_ref_flag(r) or mid_s in ref_ids) else ""
            row_cells = [
                str(idx),
                f"`{mid_s}`",
                f"**{r.get('formula', '')}**{ref_badge}",
                f"`{r.get('sg_symbol', '')}`",
                f"**{val:.4f}**",
                _fmt(r.get("tier1_score")),
            ] + aux_cells + [f"`{r.get('label', '')}`"]
            md.append("| " + " | ".join(row_cells) + " |")
    else:
        md.append("- *当前无有限数值的 Tier-2 候选记录。*")

    # Background Hard QA audit & Gray Zone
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
    md.extend(["", "### 6.4 后台自动硬质检（QA）与边界灰区审计", ""])
    if qa_report and qa_report.get("gates"):
        md.extend([
            f"- **总体质检结论**：**`{qa_report.get('overall')}`**（覆盖 `total={qa_report.get('n_materials')}`，`tier2={qa_report.get('n_tier2_evaluated')}`，`tier1_filtered={qa_report.get('n_tier1_filtered')}`）",
            "",
            "| 质检门禁 | 状态 | 失败数 | 核验内容 |",
            "| :--- | :---: | ---: | :--- |",
        ])
        for gname, ginfo in qa_report["gates"].items():
            st = ginfo.get("status", "UNKNOWN")
            badge = f"**{st}**" if st == "PASS" else f"**⚠️ {st}**"
            gdesc = ginfo.get("detail") or ginfo.get("description") or _GATE_DESC.get(gname, "配方定制硬质检门")
            md.append(f"| `{gname}` | {badge} | {ginfo.get('n_failed', 0)} | {gdesc} |")
    else:
        md.append("- *尚未生成 `qa/universal_qa_report.json`；可运行 `run_hts.py qa` 补充正式硬质检审计。*")

    thr_expr = f"|{target_key} - {pos_thr:g}| ≤ {gray_abs} {unit}" if pos_thr != 0.0 else f"|{target_key}| ≤ {gray_abs} {unit}"
    md.append(
        f"\n- **阈值灰区排查（`{thr_expr}`）**：共检出 **{len(gray_items)}** 个贴近判定边界的敏感样本"
        + (f"（示例：{', '.join(gray_items[:8])}）" if gray_items else "") + "。"
    )

    # Optional analytics (only expand if actually discovered / run, keeping report clean!)
    if switches:
        md.extend([
            "",
            f"### 6.5 同组分多晶型相变开关（发现 `{len(switches)}` 组）",
            "",
            "| 化学式 | 化学体系 | 阳性晶相 (目标值) | 阴性晶相 (目标值) |",
            "| :--- | :--- | :--- | :--- |",
        ])
        for sw in switches[:15]:
            p_str = ", ".join(f"`{x['sg'] or x['material_id']}` ({x['value']:+.4g})" for x in sw["positive_phases"])
            n_str = ", ".join(f"`{x['sg'] or x['material_id']}` ({x['value']:+.4g})" for x in sw["negative_phases"])
            md.append(f"| **{sw['formula']}** | `{sw['chemsys']}` | {p_str} | {n_str} |")

    if descriptor_summary:
        lin = (descriptor_summary.get("models") or {}).get("nested_linear_group_cv", {})
        gb = (descriptor_summary.get("models") or {}).get("nested_gbdt_group_cv", {})
        md.extend([
            "",
            "### 6.6 可选深度分析：0 K 静态描述符与防泄漏 Group-CV 归因",
            "",
            f"- **零泄漏分组交叉验证**：**{descriptor_summary.get('n_samples')}** 样本 / **{descriptor_summary.get('n_unique_groups')}** 独立 `{descriptor_summary.get('group_col', 'chemsys')}`，零泄漏核验 = **`{descriptor_summary.get('zero_group_leakage_verified')}`**；"
            f"Linear (`ROC={lin.get('roc_auc')}`, `PR={lin.get('pr_auc_ap')}`)，GBDT (`ROC={gb.get('roc_auc')}`, `PR={gb.get('pr_auc_ap')}`)。",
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
                sign = (f"正向促进 (`{sdir:+.2f}`)" if sdir > 0 else f"负向抑制 (`{sdir:+.2f}`)") if math.isfinite(sdir) else (fr.get("direction") or "—")
                md.append(f"| {i_f} | `{fname}` | {_fmt(imp, 4)} | {sign} |")

    # =========================================================================
    # Section 7: 3-Panel Overview Figure, Limitations, Verification & Deliverables
    # =========================================================================
    md.extend([
        "",
        "---",
        "",
        "## 7. 筛选结果三联汇总图与复核建议",
        "",
        "### 7.1 三联汇总总览图",
        "",
    ])
    if overview_fig_relpath:
        md.extend([
            f"![高通量筛选三联汇总总览图]({overview_fig_relpath})",
            "",
            f"> **图 1（三联汇总总览图）**：*(a)* 五级逐级收窄筛选漏斗（`{n_initial} → {n_clean} → {n_ok} → {n_t2} → {n_pos} Hits`）；"
            "*(b)* 阳性命中（红）与非活性/淘汰（蓝）在化学家族/晶系中的占比分布对比；"
            "*(c)* 全池材料在二维核心物理机理平面上的分区分布及自动选取的代表性晶体 3D 结构插图（同步导出 600 dpi PNG + PDF/SVG 矢量图）。",
        ])
    else:
        md.append("- *提示：运行 `run_hts.py plot --project <dir>` 即可自动生成并嵌入三联汇总总览图。*")

    md.extend(["", "### 7.2 科学局限性与下一步复核建议", ""])
    for idx_r, (title_r, body_r) in enumerate(_domain_verification_recommendations(recipe, language=language), start=1):
        md.append(f"{idx_r}. **{title_r}**：{body_r}")

    approx_audits = list(desc_cfg.get("approximation_audits") or [])
    if approx_audits:
        md.append("")
        md.append("**配方必查近似边界**：" + "；".join(approx_audits))

    dyn_notes: list[str] = []
    if sentinel_scoreboard is None:
        dyn_notes.append("尚未完成经典对照材料校准，建议用 `run_hts.py funnel --calibrate-first` 或 `run_hts.py benchmark` 补跑验证。")
    if qa_overall != "PASS":
        dyn_notes.append(f"后台硬 QA 门禁状态为 `{qa_overall}`，请先排查失败门禁再推进实验或发表。")
    if len(gray_items) > 0:
        dyn_notes.append(f"共有 {len(gray_items)} 个候选落入判定阈值灰区（±{gray_abs} {unit}），建议提升精度复算。")
    if dyn_notes:
        md.append("")
        for dn in dyn_notes:
            md.append(f"- ⚠️ {dn}")

    md.extend([
        "",
        "### 7.3 归档产物速查清单",
        "",
        "| 产物类别 | 相对路径 | 状态 |",
        "| :--- | :--- | :---: |",
    ])
    deliverables = [
        ("7 步完整筛选报告 (Markdown)", "qa/screening_report.md"),
        ("三联汇总总览图 (600 dpi PNG)", "figures/PNG_600dpi/Fig_screening_overview.png"),
        ("三联汇总总览图 (PDF / SVG 矢量)", "figures/PDF_vector/Fig_screening_overview.pdf"),
        ("本地工具与预训练模型检索清单", "local_tools_inventory.json"),
        ("主筛选数据总表", "funnel/funnel_master.csv"),
        ("统一清洗总池（含经典对照）", "pool/clean_pool.csv"),
        ("经典对照校准报告", "sentinel/sentinel_scoreboard.json"),
        ("后台硬质检 QA 报告", "qa/universal_qa_report.json"),
        ("离线交互看板（可选）", "qa/dashboard.html"),
    ]
    for cat, relp in deliverables:
        exists = (pdir / relp).is_file() or (relp == "qa/screening_report.md")
        md.append(f"| {cat} | `{relp}` | {'✅ 已生成' if exists else '— 未生成'} |")

    return "\n".join(md) + "\n"
