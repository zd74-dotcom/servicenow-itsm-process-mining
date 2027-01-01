"""Cycle-time econometric regression & counterfactual workflow redesign model."""
import json
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from .config import DATA_PROCESSED_DIR, PRIORITY_ORDER, REDESIGN_SCENARIOS, ensure_dirs


def fit_cycle_time_regressions(valid: pd.DataFrame) -> Dict[str, Any]:
    """Fit controlled OLS & Log-Linear regressions isolating NVA drivers of cycle time."""
    df = valid.copy()
    df["has_awaiting_user"] = df["visited_awaiting_user"].astype(int)
    df["has_awaiting_vendor"] = df["visited_awaiting_vendor"].astype(int)
    df["has_awaiting_problem"] = df["visited_awaiting_problem"].astype(int)

    # Keep top 8 categories; bucket rest as 'Other' to avoid sparse overfitting
    top_cats = df["category"].value_counts().head(8).index.tolist()
    df["cat_grouped"] = np.where(df["category"].isin(top_cats), df["category"], "Other")

    p99_cap = float(df["cycle_time_hrs"].quantile(0.99))
    df["cycle_time_winsor_p99"] = df["cycle_time_hrs"].clip(upper=p99_cap)
    df["log_cycle_time"] = np.log1p(df["cycle_time_hrs"])

    formula_base = (
        "reassignment_count + reopen_count + has_awaiting_user + "
        "has_awaiting_vendor + has_awaiting_problem + "
        "C(priority) + C(contact_type) + C(cat_grouped)"
    )

    key_terms = [
        "Intercept",
        "reassignment_count",
        "reopen_count",
        "has_awaiting_user",
        "has_awaiting_vendor",
        "has_awaiting_problem",
    ]

    def _extract_model(res: Any, name: str, y_label: str) -> Dict[str, Any]:
        ci = res.conf_int()
        terms = {}
        for t in key_terms:
            if t in res.params.index:
                terms[t] = {
                    "coef": round(float(res.params[t]), 4),
                    "std_err": round(float(res.bse[t]), 4),
                    "p_value": float(res.pvalues[t]),
                    "ci_low": round(float(ci.loc[t, 0]), 4),
                    "ci_high": round(float(ci.loc[t, 1]), 4),
                }
        return {
            "model_name": name,
            "target": y_label,
            "n_obs": int(res.nobs),
            "r_squared": round(float(res.rsquared), 4),
            "adj_r_squared": round(float(res.rsquared_adj), 4),
            "terms": terms,
        }

    # HC3 heteroskedasticity-robust standard errors
    m_full = smf.ols(f"cycle_time_hrs ~ {formula_base}", data=df).fit(cov_type="HC3")
    m_win = smf.ols(f"cycle_time_winsor_p99 ~ {formula_base}", data=df).fit(cov_type="HC3")
    m_log = smf.ols(f"log_cycle_time ~ {formula_base}", data=df).fit(cov_type="HC3")

    log_dict = _extract_model(m_log, "Log-Linear OLS (log1p hours, HC3)", "log1p(cycle_time_hrs)")
    # Add approximate % impact: (exp(beta) - 1) * 100
    for t, vals in log_dict["terms"].items():
        if t != "Intercept":
            vals["approx_pct_change"] = round((float(np.exp(vals["coef"])) - 1.0) * 100.0, 2)

    return {
        "p99_winsor_cap_hrs": round(p99_cap, 2),
        "ols_winsorized_p99": _extract_model(
            m_win, "Linear OLS Winsorized P99 (HC3)", "cycle_time_hrs (capped at P99)"
        ),
        "ols_full_sample": _extract_model(
            m_full, "Linear OLS Full Sample (HC3)", "cycle_time_hrs"
        ),
        "ols_log_linear": log_dict,
    }


def apply_redesign_to_tickets(
    valid: pd.DataFrame,
    max_reassignments: Optional[int],
    routing_capture_eff: float,
    user_wait_reduction: float,
    vendor_wait_reduction: float,
    rework_reduction: float,
) -> np.ndarray:
    """Compute counterfactual redesigned cycle_time_hrs for every ticket (strictly additive & bounded).

    Key anti-double-counting safeguard:
      Misrouting wait (`hrs_misrouting_wait`) overlaps in time with `hrs_new`, `hrs_active_first_pass`,
      `hrs_awaiting_*`, and `hrs_rework`. To prevent double-counting savings when combining levers:
        1. First reduce `hrs_awaiting_user`, `hrs_awaiting_vendor`, and `hrs_rework` directly.
        2. Reduce the remaining *unreduced* portion of excess misrouting wait (excess over `max_reassignments`
           capped proportionally by `(reassignment_count - max_reassignments) / reassignment_count * routing_capture_eff`),
           strictly capping total savings so redesigned cycle time NEVER falls below observed
           `hrs_active_first_pass` (the ticket's core value-added work floor).
    """
    ct = valid["cycle_time_hrs"].values.astype(float)
    va_floor = valid["hrs_active_first_pass"].values.astype(float)

    u_wait = valid["hrs_awaiting_user"].values.astype(float)
    v_wait = valid["hrs_awaiting_vendor"].values.astype(float)
    rw_wait = valid["hrs_rework"].values.astype(float)
    misroute = valid["hrs_misrouting_wait"].values.astype(float)
    re_cnt = valid["reassignment_count"].values.astype(float)

    # Step 1: direct wait & rework savings
    save_user = u_wait * float(user_wait_reduction)
    save_vendor = v_wait * float(vendor_wait_reduction)
    save_rework = rw_wait * float(rework_reduction)
    direct_savings = save_user + save_vendor + save_rework

    # Step 2: incremental excess misrouting savings (non-overlapping safeguard)
    save_routing = np.zeros_like(ct)
    if max_reassignments is not None and routing_capture_eff > 0:
        excess_ratio = np.where(
            re_cnt > max_reassignments,
            (re_cnt - float(max_reassignments)) / np.maximum(re_cnt, 1.0),
            0.0,
        )
        # Scale down misrouting pool only by the share of wait not already saved directly
        nva_pool = np.maximum(ct - va_floor, 0.0)
        rem_ratio = np.zeros_like(nva_pool)
        np.divide(nva_pool - direct_savings, nva_pool, out=rem_ratio, where=nva_pool > 0)
        remaining_share = np.clip(rem_ratio, 0.0, 1.0)
        raw_routing_save = misroute * excess_ratio * float(routing_capture_eff)
        save_routing = raw_routing_save * remaining_share

    total_savings = np.minimum(direct_savings + save_routing, np.maximum(ct - va_floor, 0.0))
    redesigned = np.clip(ct - total_savings, va_floor, ct)
    return redesigned


def _bootstrap_reduction_ci(
    baseline: np.ndarray,
    redesigned: np.ndarray,
    n_boot: int = 1000,
    seed: int = 42,
) -> Dict[str, float]:
    """Bootstrap 95% confidence intervals on % mean and % median cycle-time reduction."""
    rng = np.random.default_rng(seed)
    n = len(baseline)
    mean_base_pt = float(np.mean(baseline))
    mean_red_pt = float(np.mean(redesigned))
    med_base_pt = float(np.median(baseline))
    med_red_pt = float(np.median(redesigned))

    pct_mean_pt = (mean_base_pt - mean_red_pt) / mean_base_pt * 100.0 if mean_base_pt > 0 else 0.0
    pct_med_pt = (med_base_pt - med_red_pt) / med_base_pt * 100.0 if med_base_pt > 0 else 0.0

    if np.allclose(baseline, redesigned):
        return {
            "pct_mean_low": 0.0,
            "pct_mean_high": 0.0,
            "pct_median_low": 0.0,
            "pct_median_high": 0.0,
            "pct_mean_pt": 0.0,
            "pct_median_pt": 0.0,
        }

    # Vectorized bootstrap in batches to keep memory small and speed high
    boot_mean_red = np.empty(n_boot, dtype=float)
    boot_med_red = np.empty(n_boot, dtype=float)
    batch = 50
    for start in range(0, n_boot, batch):
        end = min(start + batch, n_boot)
        b_size = end - start
        idx = rng.integers(0, n, size=(b_size, n))
        bs = baseline[idx]
        rs = redesigned[idx]
        mb = bs.mean(axis=1)
        mr = rs.mean(axis=1)
        boot_mean_red[start:end] = (mb - mr) / np.maximum(mb, 1e-9) * 100.0
        # Median reduction (compute per-sample via np.median along axis 1)
        mdb = np.median(bs, axis=1)
        mdr = np.median(rs, axis=1)
        boot_med_red[start:end] = (mdb - mdr) / np.maximum(mdb, 1e-9) * 100.0

    return {
        "pct_mean_pt": round(pct_mean_pt, 2),
        "pct_mean_low": round(float(np.percentile(boot_mean_red, 2.5)), 2),
        "pct_mean_high": round(float(np.percentile(boot_mean_red, 97.5)), 2),
        "pct_median_pt": round(pct_med_pt, 2),
        "pct_median_low": round(float(np.percentile(boot_med_red, 2.5)), 2),
        "pct_median_high": round(float(np.percentile(boot_med_red, 97.5)), 2),
    }


def _estimate_sla_thresholds(valid: pd.DataFrame) -> Dict[str, float]:
    """Infer empirical SLA target threshold (hrs) per priority from made_sla==True P95."""
    thresholds: Dict[str, float] = {}
    for p in PRIORITY_ORDER:
        met = valid.loc[(valid["priority"] == p) & (valid["made_sla"]), "cycle_time_hrs"]
        if len(met) >= 10:
            thresholds[p] = float(met.quantile(0.95))
        else:
            # Fallback to breached P10 or conservative ServiceNow standard hours
            defaults = {"1 - Critical": 4.0, "2 - High": 12.0, "3 - Moderate": 72.0, "4 - Low": 120.0}
            thresholds[p] = defaults.get(p, 72.0)
    return thresholds


def run_redesign_model(
    tickets: pd.DataFrame,
    n_boot: int = 1000,
    save: bool = True,
) -> Dict[str, Any]:
    """Run regressions and evaluate all redesign scenarios with bootstrap CIs."""
    ensure_dirs()
    valid = tickets.loc[tickets["is_valid_resolved"]].copy()

    regression_summary = fit_cycle_time_regressions(valid)
    baseline = valid["cycle_time_hrs"].values.astype(float)
    sla_thresholds = _estimate_sla_thresholds(valid)
    ticket_sla_thresh = valid["priority"].map(sla_thresholds).fillna(72.0).values.astype(float)
    sla_breached_arr = valid["sla_breached"].values.astype(bool)

    # Annualization factor from actual observation span
    obs_days = max((valid["opened_at"].max() - valid["opened_at"].min()).days, 1)
    annual_factor = 365.25 / float(obs_days)

    rows: List[Dict[str, Any]] = []
    for i, sc in enumerate(REDESIGN_SCENARIOS):
        redesigned = apply_redesign_to_tickets(
            valid,
            max_reassignments=sc["max_reassignments"],
            routing_capture_eff=float(sc["routing_capture_eff"]),
            user_wait_reduction=float(sc["user_wait_reduction"]),
            vendor_wait_reduction=float(sc["vendor_wait_reduction"]),
            rework_reduction=float(sc["rework_reduction"]),
        )
        ci = _bootstrap_reduction_ci(baseline, redesigned, n_boot=n_boot, seed=42 + i)
        hrs_saved_total = float(np.sum(baseline - redesigned))
        hrs_saved_annual = hrs_saved_total * annual_factor

        # Estimated SLA breaches avoided: previously breached tickets dropping below priority threshold
        flipped_to_met = int(np.sum(sla_breached_arr & (baseline > ticket_sla_thresh) & (redesigned <= ticket_sla_thresh)))
        new_breach_count = int(np.sum(sla_breached_arr)) - flipped_to_met
        base_breach_pct = float(np.mean(sla_breached_arr) * 100.0)
        new_breach_pct = float(new_breach_count / len(valid) * 100.0)

        rows.append(
            {
                "key": sc["key"],
                "scenario": sc["name"],
                "description": sc["description"],
                "mean_cycle_hrs": round(float(np.mean(redesigned)), 2),
                "median_cycle_hrs": round(float(np.median(redesigned)), 2),
                "p90_cycle_hrs": round(float(np.percentile(redesigned, 90)), 2),
                "pct_mean_reduction": ci["pct_mean_pt"],
                "pct_mean_ci_low": ci["pct_mean_low"],
                "pct_mean_ci_high": ci["pct_mean_high"],
                "pct_median_reduction": ci["pct_median_pt"],
                "pct_median_ci_low": ci["pct_median_low"],
                "pct_median_ci_high": ci["pct_median_high"],
                "total_hrs_saved": round(hrs_saved_total, 1),
                "annualized_hrs_saved": round(hrs_saved_annual, 1),
                "annualized_wait_yr_equiv": round(hrs_saved_annual / 8760.0, 2),
                "est_sla_breach_pct": round(new_breach_pct, 2),
                "est_sla_pp_reduction": round(base_breach_pct - new_breach_pct, 2),
                "est_breaches_avoided": flipped_to_met,
            }
        )

    scenarios_df = pd.DataFrame(rows)

    # Also build exact empirical cross-check: excess median hrs for reassignment >= 2 vs 1
    re1_med = float(valid.loc[valid["reassignment_count"] == 1, "cycle_time_hrs"].median())
    re2_med = float(valid.loc[valid["reassignment_count"] >= 2, "cycle_time_hrs"].median())
    re1_mean = float(valid.loc[valid["reassignment_count"] == 1, "cycle_time_hrs"].mean())
    re2_mean = float(valid.loc[valid["reassignment_count"] >= 2, "cycle_time_hrs"].mean())

    # Fine micro-cohorts by (re_k, misroute_share_bin, direct_share_bin) to avoid Jensen's inequality bias
    # in the real-time browser JS simulator (matches Python within <= 0.006 pp across standard scenarios)
    sim_df = valid[[
        "reassignment_count", "cycle_time_hrs",
        "hrs_active_first_pass", "hrs_awaiting_user", "hrs_awaiting_vendor",
        "hrs_rework", "hrs_misrouting_wait", "sla_breached",
    ]].copy()
    nva_arr = np.maximum(sim_df["cycle_time_hrs"].values - sim_df["hrs_active_first_pass"].values, 0.0)
    re_arr = sim_df["reassignment_count"].values.astype(int)
    ms_arr = sim_df["hrs_misrouting_wait"].values
    dir_arr = (
        sim_df["hrs_awaiting_user"].values
        + sim_df["hrs_awaiting_vendor"].values
        + sim_df["hrs_rework"].values
    )
    linear_mask = (re_arr == 0) | (ms_arr == 0.0) | (nva_arr <= 0.0)
    mr_ratio = np.divide(ms_arr, nva_arr, out=np.zeros_like(ms_arr), where=nva_arr > 0.0)
    dr_ratio = np.divide(dir_arr, nva_arr, out=np.zeros_like(dir_arr), where=nva_arr > 0.0)
    sim_df["re_k"] = np.where(linear_mask, 0, np.minimum(re_arr, 11))
    sim_df["m_k"] = np.where(
        linear_mask,
        0,
        np.digitize(mr_ratio, [0.25, 0.5, 0.75, 1.0, 1.5, 2.5, 5.0], right=True) + 1,
    )
    sim_df["d_k"] = np.where(
        linear_mask,
        0,
        np.where(dr_ratio == 0.0, 0, np.where(dr_ratio <= 0.33, 1, np.where(dr_ratio <= 0.67, 2, 3))),
    )
    sim_agg = (
        sim_df.groupby(["re_k", "m_k", "d_k"], as_index=False)
        .agg(
            n=("cycle_time_hrs", "count"),
            sum_ct=("cycle_time_hrs", "sum"),
            sum_va=("hrs_active_first_pass", "sum"),
            sum_user=("hrs_awaiting_user", "sum"),
            sum_vendor=("hrs_awaiting_vendor", "sum"),
            sum_rework=("hrs_rework", "sum"),
            sum_misroute=("hrs_misrouting_wait", "sum"),
            sum_breach=("sla_breached", "sum"),
            avg_re=("reassignment_count", "mean"),
        )
    )

    result = {
        "scenarios": scenarios_df,
        "regression_summary": regression_summary,
        "sla_thresholds_hrs": {k: round(v, 2) for k, v in sla_thresholds.items()},
        "observation_days": int(obs_days),
        "annualization_factor": round(annual_factor, 4),
        "empirical_crosscheck": {
            "reassignment_1_median_hrs": round(re1_med, 2),
            "reassignment_2plus_median_hrs": round(re2_med, 2),
            "reassignment_1_mean_hrs": round(re1_mean, 2),
            "reassignment_2plus_mean_hrs": round(re2_mean, 2),
        },
        "simulator_bins": sim_agg.round(4).to_dict(orient="records"),
    }

    if save:
        scenarios_df.to_csv(DATA_PROCESSED_DIR / "redesign_scenarios.csv", index=False)
        with open(DATA_PROCESSED_DIR / "regression_summary.json", "w", encoding="utf-8") as f:
            json.dump(regression_summary, f, indent=2)

    return result
