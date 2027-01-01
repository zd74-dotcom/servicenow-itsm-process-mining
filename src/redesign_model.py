"""Cycle-time econometric regression & counterfactual workflow redesign model."""
import json
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from .config import DATA_PROCESSED_DIR, REDESIGN_SCENARIOS, ensure_dirs


def fit_cycle_time_regressions(valid: pd.DataFrame) -> Dict[str, Any]:
    """Describe adjusted associations. The audit log does not identify causal effects."""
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
    """Subtract disjoint eligible intervals, preserving protected hours on every ticket."""
    for fraction in (routing_capture_eff, user_wait_reduction, vendor_wait_reduction, rework_reduction):
        if not np.isfinite(fraction) or not 0 <= fraction <= 1:
            raise ValueError("Reduction fractions must be finite and in [0, 1]")
    if max_reassignments is not None and (
        not isinstance(max_reassignments, (int, np.integer)) or max_reassignments < 0
    ):
        raise ValueError("Use a nonnegative integer reassignment cap or None")

    elapsed = valid.cycle_time_hrs.to_numpy(dtype=float)
    count = valid.reassignment_count.to_numpy(dtype=float)
    excess = np.zeros_like(count) if max_reassignments is None else (
        np.maximum(count - max_reassignments, 0.0) / np.maximum(count, 1.0)
    )
    # Routing includes only observed pre-final New and other waiting intervals.
    # Reminders use the tail of each uninterrupted wait after its first 24 hours.
    saved = (
        valid.routing_eligible_hrs.to_numpy() * excess * routing_capture_eff
        + valid.reminder_eligible_hrs.to_numpy() * user_wait_reduction
        + valid.hrs_awaiting_vendor.to_numpy() * vendor_wait_reduction
        + valid.hrs_rework.to_numpy() * rework_reduction
    )
    protected = (valid.hrs_active_first_pass + valid.hrs_administrative
                 + valid.hrs_awaiting_user - valid.reminder_eligible_hrs).to_numpy()
    if (np.any(saved < -1e-8) or not np.isfinite(saved).all()
            or np.any(elapsed - saved < protected - 1e-8)):
        raise ValueError("Overlapping or invalid eligible hours")
    return np.maximum(elapsed - saved, 0.0)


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
            }
        )

    scenarios_df = pd.DataFrame(rows)

    # Also build exact empirical cross-check: excess median hrs for reassignment >= 2 vs 1
    re1_med = float(valid.loc[valid["reassignment_count"] == 1, "cycle_time_hrs"].median())
    re2_med = float(valid.loc[valid["reassignment_count"] >= 2, "cycle_time_hrs"].median())
    re1_mean = float(valid.loc[valid["reassignment_count"] == 1, "cycle_time_hrs"].mean())
    re2_mean = float(valid.loc[valid["reassignment_count"] >= 2, "cycle_time_hrs"].mean())

    # The model is linear conditional on the exact counter. Its mean can be
    # reconstructed from these aggregates without exposing ticket-level data.
    sim_agg = valid.groupby("reassignment_count", as_index=False).agg(
        n=("cycle_time_hrs", "size"),
        sum_ct=("cycle_time_hrs", "sum"),
        sum_user=("reminder_eligible_hrs", "sum"),
        sum_vendor=("hrs_awaiting_vendor", "sum"),
        sum_rework=("hrs_rework", "sum"),
        sum_routing=("routing_eligible_hrs", "sum"),
    )

    result = {
        "scenarios": scenarios_df,
        "regression_summary": regression_summary,
        "empirical_crosscheck": {
            "reassignment_1_median_hrs": round(re1_med, 2),
            "reassignment_2plus_median_hrs": round(re2_med, 2),
            "reassignment_1_mean_hrs": round(re1_mean, 2),
            "reassignment_2plus_mean_hrs": round(re2_mean, 2),
        },
        "simulator_bins": sim_agg.round(9).to_dict(orient="records"),
    }

    if save:
        scenarios_df.to_csv(DATA_PROCESSED_DIR / "redesign_scenarios.csv", index=False)
        with open(DATA_PROCESSED_DIR / "regression_summary.json", "w", encoding="utf-8") as f:
            json.dump(regression_summary, f, indent=2)

    return result
