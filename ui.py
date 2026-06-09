"""
graph-kyc-mix Streamlit workspace.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import networkx as nx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.graph_ai import DataExporter, GraphBuilder, PRESETS, SyntheticDataGenerator
from src.integration.case_graph import attach_case_overlay, build_focus_subgraph, export_case_snapshot
from src.models.application import Application, ApplicationStatus, ApplicationType
from src.storage.db import get_session_factory, init_db
from src.storage.repositories import (
    ApplicationRepository,
    AuditRepository,
    DecisionRepository,
    ReviewRepository,
)
from src.tools.company_profile import classify_enterprise_size
from src.tools.regulatory_checks import PEP_PUBLIC_FUNCTION_ROLES
from src.tools.risk_scoring import build_kyc_review_schedule
from src.utils.ids import generate_reference
from src.workflows.onboarding_workflow import run_onboarding_workflow

st.set_page_config(
    page_title="graph-kyc-mix",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        :root {
            --mix-ink: #07131f;
            --mix-panel: #f6efe3;
            --mix-panel-strong: #fee4b8;
            --mix-accent: #c54f33;
            --mix-accent-dark: #8f2f1d;
            --mix-graph: #126782;
            --mix-soft: #dceef2;
        }
        .stApp {
            background:
                radial-gradient(circle at top left, rgba(197, 79, 51, 0.12), transparent 28%),
                radial-gradient(circle at top right, rgba(18, 103, 130, 0.16), transparent 22%),
                linear-gradient(180deg, #fbfaf6 0%, #f2eee6 100%);
            color: var(--mix-ink);
        }
        .mix-hero {
            padding: 1.4rem 1.6rem;
            border-radius: 22px;
            background: linear-gradient(135deg, rgba(7, 19, 31, 0.94), rgba(18, 103, 130, 0.92));
            color: #fff6e9;
            border: 1px solid rgba(255, 255, 255, 0.08);
            box-shadow: 0 22px 50px rgba(7, 19, 31, 0.18);
            margin-bottom: 1rem;
        }
        .mix-hero h1 {
            margin: 0;
            font-size: 2.3rem;
            letter-spacing: 0.02em;
        }
        .mix-hero p {
            margin: 0.45rem 0 0 0;
            max-width: 52rem;
            line-height: 1.45;
        }
        .mix-card {
            padding: 1rem 1.1rem;
            border-radius: 18px;
            background: rgba(255, 248, 237, 0.92);
            border: 1px solid rgba(7, 19, 31, 0.08);
            box-shadow: 0 10px 24px rgba(7, 19, 31, 0.06);
            min-height: 150px;
        }
        .mix-label {
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: #6a7784;
            margin-bottom: 0.45rem;
        }
        .mix-value {
            font-size: 1.7rem;
            font-weight: 700;
            color: var(--mix-ink);
        }
        .mix-note {
            padding: 0.95rem 1rem;
            border-radius: 16px;
            background: rgba(254, 228, 184, 0.6);
            border-left: 5px solid var(--mix-accent);
            margin-bottom: 1rem;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

DEMO_DIR = Path("mock_data/demo_applications")
ACCOUNT_PURPOSE_OPTIONS = [
    "Salary and everyday banking",
    "Savings and deposits",
    "Personal spending and card usage",
    "Family support / remittances",
    "Investment settlement account",
    "Property / rental income management",
    "Other",
]
ONBOARDING_CHANNEL_OPTIONS = [
    "digital_non_face_to_face",
    "branch_face_to_face",
    "relationship_manager_remote",
    "third_party_intermediary",
]


def _parse_csv_list(raw: str) -> list[str]:
    return [part.strip().upper() for part in raw.replace(";", ",").split(",") if part.strip()]


def _first_or_empty(values: list[str]) -> str:
    return values[0] if values else ""


def _parse_percentage(raw: str) -> float | None:
    cleaned = raw.strip().replace("%", "").replace(",", ".")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_shareholder_lines(raw: str) -> list[dict[str, Any]]:
    shareholders: list[dict[str, Any]] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        if not parts or not parts[0]:
            continue
        entry = {
            "name": parts[0],
            "ownership_percentage": _parse_percentage(parts[1]) if len(parts) > 1 else None,
            "jurisdiction": parts[2].upper() if len(parts) > 2 else "",
            "is_corporate": len(parts) > 3 and parts[3].strip().lower() in {"y", "yes", "true", "1"},
        }
        shareholders.append({key: value for key, value in entry.items() if value not in ("", None)})
    return shareholders


def _parse_signatory_lines(raw: str) -> list[dict[str, Any]]:
    signatories: list[dict[str, Any]] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        if not parts or not parts[0]:
            continue
        entry = {
            "name": parts[0],
            "title": parts[1] if len(parts) > 1 else "",
            "signing_rule": parts[2] if len(parts) > 2 else "",
        }
        signatories.append({key: value for key, value in entry.items() if value not in ("", None)})
    return signatories


def run_async(coro):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


@st.cache_resource
def _init_db_once():
    run_async(init_db())
    return True


def get_db_factory():
    _init_db_once()
    return get_session_factory()


def _serialize_application(application: Application, include_documents: bool = False) -> dict[str, Any]:
    payload = {
        "id": str(application.id),
        "reference": application.reference,
        "type": application.application_type.value,
        "status": application.status.value,
        "submitted_by": application.submitted_by or "ui-user",
        "created_at": str(application.created_at)[:19] if application.created_at else "—",
        "applicant_name": application.applicant_data.get("full_name")
        or application.applicant_data.get("company_legal_name", "—"),
        "applicant_data": application.applicant_data,
    }
    if include_documents:
        payload["documents"] = [
            {
                "id": str(document.id),
                "document_type": document.document_type.value,
                "filename": document.filename,
            }
            for document in application.documents
        ]
    else:
        payload["documents"] = []
    return payload


def _serialize_decision(decision) -> dict[str, Any]:
    schedule = build_kyc_review_schedule(decision.created_at, decision.risk_score)
    return {
        "outcome": decision.outcome.value,
        "risk_score": decision.risk_score,
        "risk_band": schedule["risk_band"],
        "kyc_review_period_years": schedule["kyc_review_period_years"],
        "next_kyc_review_due": schedule["next_kyc_review_due"],
        "next_kyc_review_due_display": schedule["next_kyc_review_due_display"],
        "kyc_review_time_remaining": schedule["kyc_review_time_remaining"],
        "confidence_score": round(decision.confidence_score * 100, 1),
        "human_review_required": decision.human_review_required,
        "reasons": decision.reasons or [],
        "triggered_rules": decision.triggered_rules or [],
        "missing_documents": decision.missing_documents or [],
        "evidence_references": decision.evidence_references or [],
        "sanctions_hit": decision.sanctions_hit,
        "pep_hit": decision.pep_hit,
        "adverse_media_hit": decision.adverse_media_hit,
        "ai_summary": decision.ai_summary or "",
        "created_at": str(decision.created_at)[:19] if decision.created_at else "—",
    }


async def _list_cases() -> list[dict[str, Any]]:
    factory = get_db_factory()
    async with factory() as session:
        applications = await ApplicationRepository(session).list_all(limit=200)
        rows = []
        for application in applications:
            row = _serialize_application(application)
            decision = application.decision
            row["outcome"] = decision.outcome.value if decision else "—"
            row["risk_score"] = decision.risk_score if decision else None
            rows.append(row)
        return rows


async def _get_case_details(application_id: str) -> dict[str, Any] | None:
    factory = get_db_factory()
    async with factory() as session:
        app_repo = ApplicationRepository(session)
        application = await app_repo.get_by_id(application_id)
        if not application:
            return None

        decision = await DecisionRepository(session).get_by_application(application_id)
        reviews = await ReviewRepository(session).get_by_application(application_id)
        audits = await AuditRepository(session).get_by_application(application_id)

        return {
            "application": _serialize_application(application, include_documents=True),
            "decision": _serialize_decision(decision) if decision else None,
            "reviews": [
                {
                    "status": review.status.value,
                    "outcome": review.outcome.value if review.outcome else "—",
                    "assigned_to": review.assigned_to or "—",
                    "routing_reason": review.routing_reason or "—",
                    "reviewer_note": review.reviewer_note or "",
                    "created_at": str(review.created_at)[:19] if review.created_at else "—",
                }
                for review in reviews
            ],
            "audit_logs": [
                {
                    "timestamp": str(log.created_at)[:19] if log.created_at else "—",
                    "event_type": log.event_type,
                    "actor": log.actor or "—",
                    "step": log.step or "—",
                    "notes": log.notes or "",
                }
                for log in audits
            ],
        }


async def _submit_application(application_type: str, applicant_data: dict[str, Any], submitted_by: str) -> str:
    factory = get_db_factory()
    async with factory() as session:
        application = Application(
            id=str(uuid.uuid4()),
            reference=generate_reference(),
            application_type=ApplicationType(application_type),
            status=ApplicationStatus.PENDING,
            applicant_data=applicant_data,
            submitted_by=submitted_by,
        )
        session.add(application)
        await session.commit()
        await session.refresh(application)
        return str(application.id)


async def _run_workflow(application_id: str, actor: str) -> dict[str, Any]:
    factory = get_db_factory()
    async with factory() as session:
        repo = DecisionRepository(session)
        existing = await repo.get_by_application(application_id)
        if existing:
            return _serialize_decision(existing)

        decision = await run_onboarding_workflow(application_id, session, actor=actor)
        await session.commit()
        return _serialize_decision(decision)


async def _seed_demo_cases() -> list[str]:
    factory = get_db_factory()
    seeded: list[str] = []
    async with factory() as session:
        app_repo = ApplicationRepository(session)
        for demo_file in sorted(DEMO_DIR.glob("*.json")):
            payload = json.loads(demo_file.read_text(encoding="utf-8"))
            existing = await app_repo.get_by_reference(payload.get("reference", ""))
            if existing:
                continue
            application = Application(
                id=str(uuid.uuid4()),
                reference=payload.get("reference", generate_reference()),
                application_type=ApplicationType(payload["application_type"]),
                status=ApplicationStatus.PENDING,
                applicant_data=payload["applicant_data"],
                submitted_by=payload.get("submitted_by", "seed"),
            )
            session.add(application)
            seeded.append(application.reference)
        await session.commit()
    return seeded


def _build_transactions_dataframe(transactions: list[Any]) -> pd.DataFrame:
    rows = [
        {
            "id": txn.id,
            "from_account": txn.from_account,
            "to_account": txn.to_account,
            "amount": txn.amount,
            "timestamp": txn.timestamp,
            "currency": txn.currency,
            "channel": txn.channel,
            "suspicious_flag": txn.suspicious_flag,
            "typology": txn.typology or "normal",
            "analyst_note": txn.analyst_note or "",
        }
        for txn in transactions
    ]
    return pd.DataFrame(rows)


def _format_amount(value: Any) -> str:
    if value in (None, ""):
        return "—"
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def _derive_account_owner(graph: nx.MultiDiGraph, node_id: str) -> str:
    owners: list[str] = []
    for source, _, edge_data in graph.in_edges(node_id, data=True):
        if edge_data.get("relation") == "OWNS":
            owners.append(graph.nodes[source].get("label", source))
    return ", ".join(owners) if owners else "—"


def _build_account_rows(
    graph: nx.MultiDiGraph,
    highlight_ids: set[str] | None = None,
    detail_graph: nx.MultiDiGraph | None = None,
) -> list[dict[str, Any]]:
    highlight_ids = highlight_ids or set()
    detail_graph = detail_graph or graph
    rows: list[dict[str, Any]] = []
    for node_id, data in graph.nodes(data=True):
        if data.get("type") != "Account":
            continue

        detail_data = detail_graph.nodes[node_id] if node_id in detail_graph.nodes else data

        suspicious_inbound = 0
        suspicious_outbound = 0
        typologies: set[str] = set()

        for _, _, edge_data in graph.in_edges(node_id, data=True):
            if edge_data.get("relation") != "TRANSFERRED_TO":
                continue
            if edge_data.get("suspicious_flag"):
                suspicious_inbound += 1
            if edge_data.get("typology"):
                typologies.add(edge_data["typology"])

        for _, _, edge_data in graph.out_edges(node_id, data=True):
            if edge_data.get("relation") != "TRANSFERRED_TO":
                continue
            if edge_data.get("suspicious_flag"):
                suspicious_outbound += 1
            if edge_data.get("typology"):
                typologies.add(edge_data["typology"])

        rows.append(
            {
                "Node ID": node_id,
                "Account": detail_data.get("label", node_id),
                "Owner": _derive_account_owner(detail_graph, node_id),
                "Balance": _format_amount(detail_data.get("balance")),
                "Currency": detail_data.get("currency", "—"),
                "Dormant": "Yes" if detail_data.get("dormant") else "No",
                "High Risk Flag": "Yes" if detail_data.get("high_risk_flag") else "No",
                "Suspicious Inbound": suspicious_inbound,
                "Suspicious Outbound": suspicious_outbound,
                "Typologies": ", ".join(sorted(typologies)) if typologies else "—",
                "Case Linked": "Yes" if node_id in highlight_ids or detail_data.get("is_case") else "No",
            }
        )

    return sorted(rows, key=lambda row: (row["Case Linked"] != "Yes", row["Account"]))


def _build_case_bridge_rows(graph: nx.MultiDiGraph, case_account_ids: set[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for source, target, edge_data in graph.edges(data=True):
        if edge_data.get("relation") != "TRANSFERRED_TO":
            continue
        if source not in case_account_ids and target not in case_account_ids:
            continue
        rows.append(
            {
                "From": graph.nodes[source].get("label", source),
                "To": graph.nodes[target].get("label", target),
                "Amount": _format_amount(edge_data.get("amount")),
                "Currency": edge_data.get("currency", "—"),
                "Channel": edge_data.get("channel", "—"),
                "Suspicious": "Yes" if edge_data.get("suspicious_flag") else "No",
                "Typology": edge_data.get("typology") or "—",
                "Analyst Note": edge_data.get("analyst_note") or "",
            }
        )
    return rows


def _build_node_hover(graph: nx.MultiDiGraph, node_id: str, detail_graph: nx.MultiDiGraph | None = None) -> str:
    detail_graph = detail_graph or graph
    data = detail_graph.nodes[node_id] if node_id in detail_graph.nodes else graph.nodes[node_id]
    node_type = data.get("type", "Unknown")

    if node_type == "Account":
        suspicious_inbound = sum(
            1
            for _, _, edge_data in graph.in_edges(node_id, data=True)
            if edge_data.get("relation") == "TRANSFERRED_TO" and edge_data.get("suspicious_flag")
        )
        suspicious_outbound = sum(
            1
            for _, _, edge_data in graph.out_edges(node_id, data=True)
            if edge_data.get("relation") == "TRANSFERRED_TO" and edge_data.get("suspicious_flag")
        )
        typologies = sorted(
            {
                edge_data.get("typology")
                for _, _, edge_data in list(graph.in_edges(node_id, data=True)) + list(graph.out_edges(node_id, data=True))
                if edge_data.get("relation") == "TRANSFERRED_TO" and edge_data.get("typology")
            }
        )
        lines = [
            "<b>Account</b>",
            f"Account: {data.get('label', node_id)}",
            f"Node ID: {node_id}",
            f"Owner: {_derive_account_owner(detail_graph, node_id)}",
            f"Balance: {_format_amount(data.get('balance'))}",
            f"Currency: {data.get('currency', '—')}",
            f"Dormant: {'Yes' if data.get('dormant') else 'No'}",
            f"High Risk Flag: {'Yes' if data.get('high_risk_flag') else 'No'}",
            f"Suspicious Inbound: {suspicious_inbound}",
            f"Suspicious Outbound: {suspicious_outbound}",
            f"Typologies: {', '.join(typologies) if typologies else '—'}",
        ]
        if data.get("is_case"):
            lines.append("Source: Selected KYC case")
        return "<br>".join(lines)

    lines = [
        f"<b>{data.get('label', node_id)}</b>",
        f"Type: {node_type}",
    ]
    interesting_keys = [
        "country",
        "risk_score",
        "status",
        "outcome",
        "application_type",
        "branch_code",
        "documents",
    ]
    for key in interesting_keys:
        value = data.get(key)
        if value in (None, "", [], {}):
            continue
        lines.append(f"{key.replace('_', ' ').title()}: {value}")

    suspicious_count = sum(
        1 for _, _, edge_data in graph.in_edges(node_id, data=True) if edge_data.get("suspicious_flag")
    ) + sum(
        1 for _, _, edge_data in graph.out_edges(node_id, data=True) if edge_data.get("suspicious_flag")
    )
    if suspicious_count:
        lines.append(f"Suspicious Links: {suspicious_count}")

    if data.get("is_case"):
        lines.append("Source: Selected KYC case")

    return "<br>".join(lines)


def _build_graph_figure(graph: nx.MultiDiGraph, detail_graph: nx.MultiDiGraph | None = None) -> go.Figure:
    detail_graph = detail_graph or graph
    pos = nx.spring_layout(graph, seed=42, k=0.75 if graph.number_of_nodes() < 40 else 0.45)

    suspicious_edge_x: list[float | None] = []
    suspicious_edge_y: list[float | None] = []
    normal_edge_x: list[float | None] = []
    normal_edge_y: list[float | None] = []

    for source, target, edge_data in graph.edges(data=True):
        x0, y0 = pos.get(source, (0.0, 0.0))
        x1, y1 = pos.get(target, (0.0, 0.0))
        if edge_data.get("suspicious_flag"):
            suspicious_edge_x += [x0, x1, None]
            suspicious_edge_y += [y0, y1, None]
        else:
            normal_edge_x += [x0, x1, None]
            normal_edge_y += [y0, y1, None]

    edge_normal = go.Scatter(
        x=normal_edge_x,
        y=normal_edge_y,
        mode="lines",
        hoverinfo="none",
        line=dict(width=0.8, color="rgba(18, 103, 130, 0.28)"),
    )
    edge_suspicious = go.Scatter(
        x=suspicious_edge_x,
        y=suspicious_edge_y,
        mode="lines",
        hoverinfo="none",
        line=dict(width=1.2, color="rgba(197, 79, 51, 0.88)"),
    )

    color_map = {
        "Person": "#126782",
        "Company": "#d17b0f",
        "Account": "#2a9d8f",
        "Application": "#8f2f1d",
        "Decision": "#c54f33",
        "Branch": "#5b4b8a",
        "Review": "#a8476c",
        "Control": "#c89b2b",
        "Document": "#6f8d56",
    }

    node_x: list[float] = []
    node_y: list[float] = []
    node_text: list[str] = []
    node_hover: list[str] = []
    node_color: list[str] = []
    node_size: list[int] = []

    for node_id in graph.nodes():
        x, y = pos.get(node_id, (0.0, 0.0))
        node_x.append(x)
        node_y.append(y)
        data = detail_graph.nodes[node_id] if node_id in detail_graph.nodes else graph.nodes[node_id]
        node_text.append(data.get("label", node_id))
        node_hover.append(_build_node_hover(graph, node_id, detail_graph))
        node_color.append(color_map.get(data.get("type", "Account"), "#64748b"))
        node_size.append(16 if data.get("is_case") else 11)

    node_trace = go.Scatter(
        x=node_x,
        y=node_y,
        mode="markers+text",
        text=node_text,
        textposition="top center",
        hovertext=node_hover,
        hovertemplate="%{hovertext}<extra></extra>",
        marker=dict(
            size=node_size,
            color=node_color,
            line=dict(width=1, color="rgba(255,255,255,0.95)"),
        ),
    )

    return go.Figure(
        data=[edge_normal, edge_suspicious, node_trace],
        layout=go.Layout(
            showlegend=False,
            hovermode="closest",
            margin=dict(b=0, l=0, r=0, t=0),
            height=620,
            paper_bgcolor="rgba(255,255,255,0.0)",
            plot_bgcolor="rgba(255,255,255,0.0)",
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        ),
    )


def _generate_mixed_graph(case_bundle: dict[str, Any], seed: int, preset: str, persons: int, companies: int, accounts: int, transactions: int) -> dict[str, Any]:
    profile = PRESETS[preset]
    generator = SyntheticDataGenerator(seed=seed, profile=profile)
    generator.generate_persons(persons)
    generator.generate_companies(companies)
    generator.generate_accounts(accounts)
    generator.generate_transactions(transactions)
    generator.inject_all_typologies()

    builder = GraphBuilder()
    full_graph = builder.build(
        generator.persons,
        generator.companies,
        generator.accounts,
        generator.transactions,
    )
    overlay = attach_case_overlay(
        full_graph,
        case_bundle["application"],
        case_bundle["decision"],
        case_bundle["reviews"],
    )
    focus_graph = build_focus_subgraph(full_graph, overlay["focus_nodes"])

    exporter = DataExporter()
    export_paths = exporter.export_all(
        generator.persons,
        generator.companies,
        generator.accounts,
        generator.transactions,
        full_graph,
    )
    export_paths["case_snapshot"] = export_case_snapshot(
        case_bundle["application"],
        case_bundle["decision"],
        overlay,
    )

    transactions_df = _build_transactions_dataframe(generator.transactions)
    suspicious_df = transactions_df[transactions_df["suspicious_flag"] == True].copy()
    case_account_ids = {
        node_id
        for node_id in overlay["focus_nodes"] + overlay["linked_accounts"]
        if node_id in focus_graph.nodes and focus_graph.nodes[node_id].get("type") == "Account"
    }
    account_rows = _build_account_rows(focus_graph, case_account_ids, full_graph)
    case_bridge_rows = _build_case_bridge_rows(focus_graph, case_account_ids)

    return {
        "seed": seed,
        "profile": preset,
        "overlay": overlay,
        "stats": builder.get_stats(),
        "full_graph": full_graph,
        "focus_graph": focus_graph,
        "transactions_df": transactions_df,
        "suspicious_df": suspicious_df,
        "account_rows": account_rows,
        "case_bridge_rows": case_bridge_rows,
        "exports": export_paths,
    }


st.sidebar.title("graph-kyc-mix")
st.sidebar.caption("KYC workflow + AML graph analytics in one workspace")

if st.sidebar.button("Seed Demo Cases", use_container_width=True):
    seeded = run_async(_seed_demo_cases())
    if seeded:
        st.sidebar.success(f"Seeded {len(seeded)} cases.")
    else:
        st.sidebar.info("Demo cases already loaded.")
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.subheader("Graph Controls")
graph_seed = st.sidebar.number_input("Random Seed", min_value=0, max_value=99999, value=42)
graph_preset = st.sidebar.selectbox("Institution Profile", options=list(PRESETS.keys()), index=0)
graph_persons = st.sidebar.slider("Synthetic Persons", 20, 250, 90, 10)
graph_companies = st.sidebar.slider("Synthetic Companies", 10, 120, 25, 5)
graph_accounts = st.sidebar.slider("Synthetic Accounts", 30, 350, 140, 10)
graph_transactions = st.sidebar.slider("Synthetic Transactions", 80, 1200, 450, 20)

cases = run_async(_list_cases())
case_df = pd.DataFrame(cases)

approved_count = int((case_df.get("outcome", pd.Series(dtype=str)) == "APPROVE").sum()) if not case_df.empty else 0
review_count = int((case_df.get("outcome", pd.Series(dtype=str)) == "REVIEW").sum()) if not case_df.empty else 0
rejected_count = int((case_df.get("outcome", pd.Series(dtype=str)) == "REJECT").sum()) if not case_df.empty else 0
pending_count = int((case_df.get("status", pd.Series(dtype=str)) == "pending").sum()) if not case_df.empty else 0

case_options = {
    f"{case['reference']} • {case['applicant_name']} • {case['status']}": case["id"]
    for case in cases
}
selected_case_id = None
if case_options:
    st.sidebar.markdown("---")
    st.sidebar.subheader("Selected Case")
    preferred_case_id = st.session_state.pop("preferred_case_id", None)
    selected_case_label = st.session_state.get("selected_case_label")
    if preferred_case_id:
        for label, case_id in case_options.items():
            if case_id == preferred_case_id:
                selected_case_label = label
                break
    if selected_case_label not in case_options:
        selected_case_label = list(case_options.keys())[0]
    selected_case_label = st.sidebar.selectbox(
        "Open Case",
        options=list(case_options.keys()),
        index=list(case_options.keys()).index(selected_case_label),
    )
    st.session_state["selected_case_label"] = selected_case_label
    selected_case_id = case_options[selected_case_label]

case_bundle = run_async(_get_case_details(selected_case_id)) if selected_case_id else None
flash_message = st.session_state.pop("flash_message", None)
if flash_message:
    flash_level, flash_text = flash_message
    getattr(st, flash_level)(flash_text)

st.markdown(
    """
    <div class="mix-hero">
        <h1>graph-kyc-mix</h1>
        <p>
            A combined analyst workspace where onboarding decisions and transaction-graph monitoring live together.
            The prototype uses one UI now so the same operator can move from case intake to graph context without
            switching tools. If the flow proves valuable, the KYC runtime should be the first part moved into its own service.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

metric_cols = st.columns(5)
metric_payload = [
    ("Cases", len(cases)),
    ("Pending", pending_count),
    ("Approved", approved_count),
    ("In Review", review_count),
    ("Rejected", rejected_count),
]
for column, (label, value) in zip(metric_cols, metric_payload):
    column.markdown(
        f"""
        <div class="mix-card">
            <div class="mix-label">{label}</div>
            <div class="mix-value">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

tabs = st.tabs(["Overview", "Intake", "Case Workbench", "Mixed Graph"])

with tabs[0]:
    st.markdown(
        """
        <div class="mix-note">
            <strong>Prototype choice:</strong> one shared UI is the right first step because the KYC analyst,
            fraud analyst, and demo architect can all validate the end-to-end flow in one screen. For a harder
            production boundary, move the KYC workflow into its own container/service and keep the graph UI as the
            monitoring and orchestration front-end.
        </div>
        """,
        unsafe_allow_html=True,
    )

    rationale_cols = st.columns(3)
    rationale_cards = [
        (
            "Why mixed now",
            "Fastest way to test whether onboarding signals materially improve graph investigation context.",
        ),
        (
            "When to split later",
            "Split once you need isolated scaling, separate release cadence, or stricter audit/runtime boundaries.",
        ),
        (
            "Current operating model",
            "SQLite + offline demo defaults + synthetic graph generation keep the prototype runnable on one machine.",
        ),
    ]
    for column, (title, text) in zip(rationale_cols, rationale_cards):
        column.markdown(
            f"""
            <div class="mix-card">
                <div class="mix-label">{title}</div>
                <div>{text}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("### Current Case Inventory")
    if case_df.empty:
        st.info("No cases loaded yet. Seed the demo cases or create one in the Intake tab.")
    else:
        inventory = case_df[["reference", "applicant_name", "type", "status", "outcome", "risk_score", "created_at"]].copy()
        inventory.columns = ["Reference", "Applicant", "Type", "Status", "Outcome", "Risk Score", "Created"]
        st.dataframe(inventory, use_container_width=True, hide_index=True)

        outcome_chart = case_df.copy()
        outcome_chart["Outcome"] = outcome_chart["outcome"].replace({"—": "Pending"})
        outcome_chart = outcome_chart["Outcome"].value_counts().reset_index()
        outcome_chart.columns = ["Outcome", "Count"]
        fig = px.bar(
            outcome_chart,
            x="Outcome",
            y="Count",
            color="Outcome",
            color_discrete_sequence=["#126782", "#d17b0f", "#c54f33", "#5b4b8a"],
        )
        fig.update_layout(height=320, showlegend=False)
        st.plotly_chart(fig, use_container_width=True)

with tabs[1]:
    intake_left, intake_right = st.columns([1.1, 0.9])
    preview_payload: dict[str, Any] = {}

    with intake_left:
        st.header("Submit New Application")
        application_type = st.selectbox(
            "Application Type",
            [ApplicationType.RETAIL.value, ApplicationType.SME.value, ApplicationType.CORPORATE.value],
            key="intake_application_type",
        )

        with st.form("new_app_form", clear_on_submit=False):
            st.subheader("Applicant Details")

            if application_type == ApplicationType.RETAIL.value:
                col1, col2 = st.columns(2)
                first_name = col1.text_input("First Name")
                last_name = col2.text_input("Last Name")
                dob = st.text_input("Date of Birth (YYYY-MM-DD)")
                st.caption("Use ISO country codes, e.g. `DE`, `GB`, `US`.")

                col3, col4 = st.columns(2)
                nationalities_raw = col3.text_input(
                    "Current Nationalities (comma-separated ISO codes)",
                    placeholder="DE, GB",
                )
                former_nationalities_raw = col4.text_input(
                    "Former Nationalities (comma-separated ISO codes)",
                    placeholder="US",
                )

                col5, col6 = st.columns(2)
                tax_residencies_raw = col5.text_input(
                    "Tax Residencies (comma-separated ISO codes)",
                    placeholder="DE",
                )
                place_of_birth_country = col6.text_input(
                    "Country of Birth (ISO code)",
                    placeholder="DE",
                )

                address = st.text_input("Residential Address")
                postcode = st.text_input("Postcode")
                contact1, contact2 = st.columns(2)
                email_address = contact1.text_input("Email Address")
                phone_number = contact2.text_input("Phone Number")
                purpose_of_account = st.selectbox("Purpose of Account", ACCOUNT_PURPOSE_OPTIONS)
                onboarding_channel = st.selectbox("Onboarding Channel", ONBOARDING_CHANNEL_OPTIONS)
                purpose_of_account_other = (
                    st.text_input("Purpose Details") if purpose_of_account == "Other" else ""
                )

                st.markdown("**Identification**")
                col7, col8, col9 = st.columns(3)
                id_type = col7.selectbox("ID Type", ["passport", "national_id"])
                id_country = col8.text_input("ID Issuing Country (ISO code)", placeholder="DE")
                id_number = col9.text_input("ID Number")
                tax_identification_number = st.text_input("Tax Identification Number (optional)")

                st.markdown("**PEP Declaration**")
                pep_self_declared = st.checkbox(
                    "Applicant is a current or former PEP / holds a qualifying public function",
                    help=(
                        "You can also fill the fields below directly; if you provide a PEP role or country, "
                        "the declaration will be treated as active."
                    ),
                )
                col10, col11 = st.columns(2)
                pep_status = col10.selectbox("PEP Status", ["current", "former"])
                pep_country = col11.text_input("PEP Country (ISO code)", placeholder="DE")
                pep_roles = st.multiselect(
                    "PEP Function",
                    PEP_PUBLIC_FUNCTION_ROLES,
                    help=(
                        "Examples include heads of state/government, ministers, parliament members, "
                        "senior judges or senior state authorities, ambassadors, and state-owned enterprise executives."
                    ),
                )

                st.markdown("**Tax Reporting Self-Certification**")
                col12, col13 = st.columns(2)
                fatca_form_type = col12.selectbox("FATCA Form Provided", ["none", "W-8BEN", "W-9"])
                fatca_form_completed = col13.checkbox("FATCA form completed", value=False)
                crs_self_certification_completed = st.checkbox(
                    "CRS self-certification completed",
                    value=False,
                )

            else:
                company_name = st.text_input("Company Legal Name")
                reg_number = st.text_input("Registration Number")
                country_inc = st.text_input("Country of Incorporation (ISO code)")
                business_address = st.text_input("Business Address")
                business_postcode = st.text_input("Business Postcode")
                industry_type = st.text_input("Industry Type")
                st.caption(
                    "For business onboarding, use employee count and annual turnover / revenue "
                    "in EUR equivalent. This supports an SME size classification aligned to EU banking practice."
                )
                corp_col_1, corp_col_2 = st.columns(2)
                employee_count = corp_col_1.number_input(
                    "Number of Employees",
                    min_value=0,
                    step=1,
                    value=0,
                )
                annual_turnover_eur = corp_col_2.number_input(
                    "Annual Turnover / Revenue (EUR equivalent)",
                    min_value=0.0,
                    step=1000.0,
                    value=0.0,
                    format="%.2f",
                )
                with st.expander("Registry and Governance Details", expanded=True):
                    trade_registry_record = st.text_area(
                        "Trade Registry Record / Extract Details",
                        placeholder="Registry office, extract reference, registered seat, entry date...",
                    )
                    gov_col_1, gov_col_2 = st.columns(2)
                    responsible_manager_name = gov_col_1.text_input("Responsible Manager")
                    responsible_manager_title = gov_col_2.text_input("Responsible Manager Title")
                    st.caption(
                        "Shareholders: one entry per line in the format "
                        "`Name | Ownership % | Jurisdiction | Corporate Y/N`."
                    )
                    shareholders_raw = st.text_area(
                        "Shareholders",
                        placeholder="Ersa Holdings GmbH | 60 | DE | Y\nMert Yilmaz | 40 | TR | N",
                    )
                    st.caption(
                        "Authorized signatories: one entry per line in the format "
                        "`Name | Title | Signing Rule`."
                    )
                    authorized_signatories_raw = st.text_area(
                        "Authorized Signatories",
                        placeholder="Anna Becker | Managing Director | sole\nLukas Braun | CFO | joint",
                    )

            st.markdown("**Submission Details**")
            col_sub_1, col_sub_2 = st.columns(2)
            branch_code = col_sub_1.text_input("Bank Branch Code")
            teller_id = col_sub_2.text_input("Teller / Creator ID")

            if application_type == ApplicationType.RETAIL.value:
                nationalities = _parse_csv_list(nationalities_raw)
                former_nationalities = _parse_csv_list(former_nationalities_raw)
                tax_residencies = _parse_csv_list(tax_residencies_raw)
                account_purpose = (
                    purpose_of_account_other.strip()
                    if purpose_of_account == "Other"
                    else purpose_of_account
                )
                effective_pep_declared = pep_self_declared or bool(pep_roles) or bool(pep_country.strip())
                preview_payload = {
                    "first_name": first_name,
                    "last_name": last_name,
                    "full_name": f"{first_name} {last_name}".strip(),
                    "date_of_birth": dob,
                    "email_address": email_address.strip(),
                    "phone_number": phone_number.strip(),
                    "nationality": _first_or_empty(nationalities),
                    "nationalities": nationalities,
                    "former_nationalities": former_nationalities,
                    "tax_residency": _first_or_empty(tax_residencies),
                    "tax_residencies": tax_residencies,
                    "place_of_birth_country": place_of_birth_country.strip().upper(),
                    "residential_address": address,
                    "address": address,
                    "postcode": postcode,
                    "purpose_of_account": account_purpose,
                    "onboarding_channel": onboarding_channel,
                    "identification_type": id_type,
                    "identification_number": id_number,
                    "national_id_country": id_country.strip().upper(),
                    "tax_identification_number": tax_identification_number.strip(),
                    "pep_self_declared": effective_pep_declared,
                    "pep_status": pep_status,
                    "pep_country": pep_country.strip().upper(),
                    "pep_roles": pep_roles,
                    "fatca_form_type": fatca_form_type,
                    "fatca_form_completed": fatca_form_completed,
                    "crs_self_certification_completed": crs_self_certification_completed,
                    "branch_code": branch_code.strip().upper(),
                    "teller_id": teller_id.strip(),
                }
            else:
                size_profile = classify_enterprise_size(employee_count, annual_turnover_eur)
                shareholders = _parse_shareholder_lines(shareholders_raw)
                authorized_signatories = _parse_signatory_lines(authorized_signatories_raw)
                preview_payload = {
                    "company_legal_name": company_name,
                    "registration_number": reg_number,
                    "country_of_incorporation": country_inc.strip().upper(),
                    "business_address": business_address,
                    "business_postcode": business_postcode,
                    "industry_type": industry_type.strip(),
                    "employee_count": int(employee_count),
                    "annual_turnover_eur": float(annual_turnover_eur),
                    "enterprise_size_classification": size_profile["classification"],
                    "enterprise_size_standard": size_profile["standard"],
                    "enterprise_size_notes": size_profile["notes"],
                    "trade_registry_record": trade_registry_record.strip(),
                    "responsible_manager": {
                        "name": responsible_manager_name.strip(),
                        "title": responsible_manager_title.strip(),
                    },
                    "shareholders": shareholders,
                    "authorized_signatories": authorized_signatories,
                    "beneficial_owners": shareholders,
                    "branch_code": branch_code.strip().upper(),
                    "teller_id": teller_id.strip(),
                }

            submitted = st.form_submit_button("Submit Application")

        if submitted:
            if application_type == ApplicationType.RETAIL.value:
                if not first_name or not last_name:
                    st.error("First and last name are required.")
                elif not branch_code or not teller_id:
                    st.error("Branch code and teller ID are required.")
                else:
                    with st.spinner("Submitting..."):
                        app_id = run_async(_submit_application(ApplicationType.RETAIL.value, preview_payload, teller_id.strip()))
                    with st.spinner("Running KYC workflow..."):
                        try:
                            workflow_result = run_async(_run_workflow(app_id, teller_id.strip()))
                            st.session_state["preferred_case_id"] = app_id
                            st.session_state["flash_message"] = (
                                "success",
                                f"Application submitted and KYC completed: {workflow_result['outcome']}.",
                            )
                            st.rerun()
                        except Exception as error:
                            st.error(f"Workflow error: {error}")
            else:
                if not company_name:
                    st.error("Company name is required.")
                elif not branch_code or not teller_id:
                    st.error("Branch code and teller ID are required.")
                else:
                    with st.spinner("Submitting..."):
                        app_id = run_async(_submit_application(application_type, preview_payload, teller_id.strip()))
                    with st.spinner("Running KYC workflow..."):
                        try:
                            workflow_result = run_async(_run_workflow(app_id, teller_id.strip()))
                            st.session_state["preferred_case_id"] = app_id
                            st.session_state["flash_message"] = (
                                "success",
                                f"Application submitted and KYC completed: {workflow_result['outcome']}.",
                            )
                            st.rerun()
                        except Exception as error:
                            st.error(f"Workflow error: {error}")

    with intake_right:
        st.subheader("Demo Seed Notes")
        st.markdown(
            """
            Use **Seed Demo Cases** from the sidebar to load the same four KYC scenarios carried over from
            `kyc-autopilot`. This mixed app treats those cases as the onboarding side of the experiment and
            then projects them into the graph workspace after a decision is available.
            """
        )
        st.subheader("Submission Preview")
        st.caption("This mirrors the payload structure used by the original `kyc-autopilot` intake form.")
        st.json(preview_payload)

with tabs[2]:
    if not case_bundle:
        st.info("Create or seed a case to start the workbench.")
    else:
        application = case_bundle["application"]
        decision = case_bundle["decision"]
        reviews = case_bundle["reviews"]
        audit_logs = case_bundle["audit_logs"]

        action_col, summary_col = st.columns([0.36, 0.64])
        with action_col:
            st.subheader("Case Actions")
            if decision:
                st.success("KYC workflow already executed for this case.")
            elif st.button("Run KYC Workflow", use_container_width=True):
                with st.spinner("Running KYC workflow..."):
                    result = run_async(_run_workflow(application["id"], actor="graph-kyc-mix-ui"))
                st.session_state["latest_decision"] = result
                st.success(f"KYC completed: {result['outcome']}")
                st.rerun()

            st.markdown("### Case Snapshot")
            st.write(f"Reference: `{application['reference']}`")
            st.write(f"Type: `{application['type']}`")
            st.write(f"Status: `{application['status']}`")
            st.write(f"Submitted By: `{application['submitted_by']}`")
            st.write(f"Created: `{application['created_at']}`")

        with summary_col:
            st.subheader("Decision Summary")
            if not decision:
                st.info("No decision yet. Run the KYC workflow from the left panel.")
            else:
                summary_metrics = st.columns(4)
                summary_metrics[0].metric("Outcome", decision["outcome"])
                summary_metrics[1].metric("Risk Score", decision["risk_score"])
                summary_metrics[2].metric("Confidence %", decision["confidence_score"])
                summary_metrics[3].metric("Risk Band", decision["risk_band"])

                flag_cols = st.columns(3)
                flag_cols[0].metric("Sanctions", "Yes" if decision["sanctions_hit"] else "No")
                flag_cols[1].metric("PEP", "Yes" if decision["pep_hit"] else "No")
                flag_cols[2].metric("Adverse Media", "Yes" if decision["adverse_media_hit"] else "No")

                if decision["ai_summary"]:
                    st.markdown("#### Analyst Summary")
                    st.write(decision["ai_summary"])

                st.markdown("#### Reasons")
                st.write(decision["reasons"] or ["No explicit reasons captured"])

                st.markdown("#### Missing Documents")
                st.write(decision["missing_documents"] or ["None"])

        details_left, details_right = st.columns(2)
        with details_left:
            st.subheader("Applicant Payload")
            st.json(application["applicant_data"])
        with details_right:
            st.subheader("Audit Trail")
            if audit_logs:
                st.dataframe(pd.DataFrame(audit_logs), use_container_width=True, hide_index=True, height=360)
            else:
                st.info("Audit events will appear after the workflow runs.")

        st.subheader("Review Queue")
        if reviews:
            st.dataframe(pd.DataFrame(reviews), use_container_width=True, hide_index=True)
        else:
            st.caption("No review queue entries for this case.")

with tabs[3]:
    if not case_bundle:
        st.info("Select a case to generate the mixed graph.")
    else:
        required_payload_keys = {
            "overlay",
            "focus_graph",
            "full_graph",
            "suspicious_df",
            "transactions_df",
            "account_rows",
            "case_bridge_rows",
            "stats",
            "profile",
            "seed",
        }
        generate_clicked = st.button("Generate / Refresh Mixed Graph", use_container_width=True)
        payload = st.session_state.get("mixed_graph_payload")
        payload_needs_refresh = (
            not payload
            or st.session_state.get("mixed_graph_case_id") != case_bundle["application"]["id"]
            or not required_payload_keys.issubset(payload.keys())
        )

        if generate_clicked or payload_needs_refresh:
            with st.spinner("Generating synthetic graph and projecting the selected KYC case into it..."):
                st.session_state["mixed_graph_payload"] = _generate_mixed_graph(
                    case_bundle,
                    seed=int(graph_seed),
                    preset=graph_preset,
                    persons=int(graph_persons),
                    companies=int(graph_companies),
                    accounts=int(graph_accounts),
                    transactions=int(graph_transactions),
                )
                st.session_state["mixed_graph_case_id"] = case_bundle["application"]["id"]

        payload = st.session_state.get("mixed_graph_payload")
        if not payload:
            st.info("Generate the mixed graph to continue.")
        else:
            overlay = payload["overlay"]
            focus_graph = payload["focus_graph"]
            suspicious_df = payload["suspicious_df"]
            transactions_df = payload["transactions_df"]
            account_rows = payload["account_rows"]
            case_bridge_rows = payload["case_bridge_rows"]

            graph_metrics = st.columns(5)
            graph_metrics[0].metric("Focused Nodes", focus_graph.number_of_nodes())
            graph_metrics[1].metric("Focused Edges", focus_graph.number_of_edges())
            graph_metrics[2].metric("Suspicious Transactions", payload["stats"]["suspicious_edges"])
            graph_metrics[3].metric("Case Outcome", overlay["outcome"])
            graph_metrics[4].metric("Linked Accounts", len(overlay["linked_accounts"]))

            st.caption(
                f"Profile: {payload['profile']} | Seed: {payload['seed']} | "
                f"Case typology bridge: {overlay['typology']}"
            )

            figure = _build_graph_figure(focus_graph, payload["full_graph"])
            st.plotly_chart(figure, use_container_width=True)
            st.caption(
                "Hover any account node to inspect owner, balance, currency, risk flags, and suspicious activity. "
                "The tables below expose the same account details explicitly."
            )

            account_left, account_right = st.columns([0.62, 0.38])
            with account_left:
                st.subheader("Account Details In Current Graph")
                if account_rows:
                    st.dataframe(pd.DataFrame(account_rows), use_container_width=True, hide_index=True, height=320)
                else:
                    st.info("No account nodes are present in the current focus graph.")

            with account_right:
                st.subheader("Case Bridge Transactions")
                if case_bridge_rows:
                    st.dataframe(pd.DataFrame(case_bridge_rows), use_container_width=True, hide_index=True, height=320)
                else:
                    st.caption("No direct transaction bridge rows are attached to the selected case in this graph.")

            lower_left, lower_right = st.columns([0.58, 0.42])
            with lower_left:
                st.subheader("Suspicious Typology Mix")
                if suspicious_df.empty:
                    st.info("No suspicious transactions were generated for this seed.")
                else:
                    counts = suspicious_df["typology"].value_counts().reset_index()
                    counts.columns = ["typology", "count"]
                    fig = px.bar(
                        counts,
                        x="typology",
                        y="count",
                        color="typology",
                        color_discrete_sequence=px.colors.qualitative.Bold,
                    )
                    fig.update_layout(height=320, showlegend=False)
                    st.plotly_chart(fig, use_container_width=True)

                    preview_cols = ["id", "from_account", "to_account", "amount", "typology", "channel", "analyst_note"]
                    st.dataframe(suspicious_df[preview_cols].head(20), use_container_width=True, hide_index=True)

            with lower_right:
                st.subheader("Export Artifacts")
                exports_df = pd.DataFrame(
                    [{"artifact": key, "path": value} for key, value in payload["exports"].items()]
                )
                st.dataframe(exports_df, use_container_width=True, hide_index=True)

                graph_json_path = Path(payload["exports"]["graph_json"])
                if graph_json_path.exists():
                    st.download_button(
                        "Download graph.json",
                        data=graph_json_path.read_text(encoding="utf-8"),
                        file_name="graph.json",
                        mime="application/json",
                        use_container_width=True,
                    )

                case_snapshot_path = Path(payload["exports"]["case_snapshot"])
                if case_snapshot_path.exists():
                    st.download_button(
                        "Download case snapshot",
                        data=case_snapshot_path.read_text(encoding="utf-8"),
                        file_name="selected_case_snapshot.json",
                        mime="application/json",
                        use_container_width=True,
                    )

                st.subheader("Case Overlay Summary")
                st.json(overlay)

            st.subheader("Baseline Transaction Distribution")
            if not transactions_df.empty:
                histogram = px.histogram(
                    transactions_df,
                    x="amount",
                    color="suspicious_flag",
                    nbins=50,
                    color_discrete_map={True: "#c54f33", False: "#126782"},
                )
                histogram.update_layout(height=320)
                st.plotly_chart(histogram, use_container_width=True)
