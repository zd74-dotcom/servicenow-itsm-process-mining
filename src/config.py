"""Shared configuration, constants, and swimlane actor mappings."""
from pathlib import Path
from typing import Dict, List, Set

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_RAW_DIR: Path = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR: Path = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR: Path = PROJECT_ROOT / "reports"
FIGURES_DIR: Path = REPORTS_DIR / "figures"
DASHBOARD_DIR: Path = PROJECT_ROOT / "dashboard"
DASHBOARD_ASSETS_DIR: Path = DASHBOARD_DIR / "assets"

RAW_CSV_PATH: Path = DATA_RAW_DIR / "incident_event_log.csv"
TICKET_SUMMARY_PATH: Path = DATA_PROCESSED_DIR / "ticket_summary.csv"
DATA_QUALITY_PATH: Path = DATA_PROCESSED_DIR / "data_quality.json"
EXECUTIVE_SUMMARY_PATH: Path = REPORTS_DIR / "executive_summary.json"

DATE_FORMAT: str = "%d/%m/%Y %H:%M"
TIMESTAMP_COLS: List[str] = [
    "opened_at",
    "sys_created_at",
    "sys_updated_at",
    "resolved_at",
    "closed_at",
]
BOOL_COLS: List[str] = ["active", "made_sla", "knowledge"]

WAITING_USER_STATES: Set[str] = {"Awaiting User Info"}
WAITING_VENDOR_STATES: Set[str] = {"Awaiting Vendor"}
WAITING_OTHER_STATES: Set[str] = {"Awaiting Problem", "Awaiting Evidence", "Unknown/System"}
WAITING_STATES: Set[str] = WAITING_USER_STATES | WAITING_VENDOR_STATES | WAITING_OTHER_STATES
ACTIVE_STATES: Set[str] = {"Active"}
INTAKE_STATES: Set[str] = {"New"}
TERMINAL_STATES: Set[str] = {"Resolved", "Closed"}

SWIMLANE_ORDER: List[str] = [
    "End User / Caller",
    "Service Desk / Intake (L1)",
    "Support Groups (L2/L3)",
    "External Vendor / Problem Mgmt",
]

PRIORITY_ORDER: List[str] = [
    "1 - Critical",
    "2 - High",
    "3 - Moderate",
    "4 - Low",
]

REASSIGNMENT_BUCKET_ORDER: List[str] = ["0", "1", "2", "3", "4+"]

# Redesign scenario parameters: conservative, base, optimistic
REDESIGN_SCENARIOS: List[Dict[str, object]] = [
    {
        "name": "Baseline (As-Is)",
        "key": "baseline",
        "max_reassignments": None,
        "routing_capture_eff": 0.0,
        "user_wait_reduction": 0.0,
        "vendor_wait_reduction": 0.0,
        "rework_reduction": 0.0,
        "description": "Current observed ServiceNow resolution process.",
    },
    {
        "name": "Lever 1: Auto-Routing (Cap <= 1)",
        "key": "lever_routing",
        "max_reassignments": 1,
        "routing_capture_eff": 0.80,
        "user_wait_reduction": 0.0,
        "vendor_wait_reduction": 0.0,
        "rework_reduction": 0.0,
        "description": "ML/rule-based intake routing capping reassignments at <= 1 (80% capture of excess misrouting wait).",
    },
    {
        "name": "Lever 2: User Follow-Up Nudges",
        "key": "lever_user_nudge",
        "max_reassignments": None,
        "routing_capture_eff": 0.0,
        "user_wait_reduction": 0.40,
        "vendor_wait_reduction": 0.0,
        "rework_reduction": 0.0,
        "description": "Automated intake checklists & 24h/48h user follow-up nudges reducing Awaiting User Info wait by 40%.",
    },
    {
        "name": "Lever 3: Vendor SLA Escalation",
        "key": "lever_vendor",
        "max_reassignments": None,
        "routing_capture_eff": 0.0,
        "user_wait_reduction": 0.0,
        "vendor_wait_reduction": 0.25,
        "rework_reduction": 0.0,
        "description": "Automated vendor SLA alerts & escalation reducing Awaiting Vendor wait by 25%.",
    },
    {
        "name": "Lever 4: Resolution QA Gate",
        "key": "lever_rework",
        "max_reassignments": None,
        "routing_capture_eff": 0.0,
        "user_wait_reduction": 0.0,
        "vendor_wait_reduction": 0.0,
        "rework_reduction": 0.35,
        "description": "Pre-closure QA checklist & KB article link requirement reducing rework loop time by 35%.",
    },
    {
        "name": "Combined: Conservative",
        "key": "combined_conservative",
        "max_reassignments": 1,
        "routing_capture_eff": 0.60,
        "user_wait_reduction": 0.25,
        "vendor_wait_reduction": 0.15,
        "rework_reduction": 0.20,
        "description": "Low-end adoption across all 4 workflow levers.",
    },
    {
        "name": "Combined: Base (Recommended)",
        "key": "combined_base",
        "max_reassignments": 1,
        "routing_capture_eff": 0.80,
        "user_wait_reduction": 0.40,
        "vendor_wait_reduction": 0.25,
        "rework_reduction": 0.35,
        "description": "Target rollout across intake routing, user nudges, vendor escalations, and QA gate.",
    },
    {
        "name": "Combined: Optimistic",
        "key": "combined_optimistic",
        "max_reassignments": 1,
        "routing_capture_eff": 0.95,
        "user_wait_reduction": 0.55,
        "vendor_wait_reduction": 0.35,
        "rework_reduction": 0.50,
        "description": "High-maturity automation & full SOP adherence across all 4 levers.",
    },
]

# Consistent visual palette (executive slate / teal / coral / amber)
PALETTE: Dict[str, str] = {
    "navy": "#1B2A4A",
    "slate": "#475569",
    "muted": "#94A3B8",
    "light_bg": "#F8FAFC",
    "border": "#E2E8F0",
    "teal": "#0D9488",
    "blue": "#2563EB",
    "sky": "#38BDF8",
    "amber": "#D97706",
    "orange": "#EA580C",
    "coral": "#DC2626",
    "purple": "#7C3AED",
    "emerald": "#059669",
}


def map_event_to_swimlane(
    incident_state: str,
    reassignment_count: float,
    has_vendor: bool,
) -> str:
    """Map a ServiceNow event row to one of the 4 process swimlanes."""
    if incident_state in WAITING_USER_STATES:
        return "End User / Caller"
    if incident_state in WAITING_VENDOR_STATES or incident_state in {"Awaiting Problem", "Awaiting Evidence"}:
        return "External Vendor / Problem Mgmt"
    if has_vendor and incident_state not in TERMINAL_STATES and incident_state not in INTAKE_STATES:
        return "External Vendor / Problem Mgmt"
    if incident_state in INTAKE_STATES and (reassignment_count == 0):
        return "Service Desk / Intake (L1)"
    return "Support Groups (L2/L3)"


def bucket_reassignments(count: float) -> str:
    """Group integer reassignment counts into analytical buckets."""
    c = int(round(count))
    if c <= 0:
        return "0"
    if c == 1:
        return "1"
    if c == 2:
        return "2"
    if c == 3:
        return "3"
    return "4+"


def ensure_dirs() -> None:
    """Create all output directories if they do not exist."""
    for d in (DATA_PROCESSED_DIR, REPORTS_DIR, FIGURES_DIR, DASHBOARD_DIR, DASHBOARD_ASSETS_DIR):
        d.mkdir(parents=True, exist_ok=True)
