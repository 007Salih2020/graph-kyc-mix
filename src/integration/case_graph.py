"""
Helpers for projecting KYC cases into a graph analytics context.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import networkx as nx


def _to_risk_ratio(risk_score: int | float | None) -> float:
    if risk_score is None:
        return 0.25
    return max(0.0, min(float(risk_score) / 100.0, 1.0))


def _first(values: Any) -> str:
    if isinstance(values, list) and values:
        return str(values[0])
    if values is None:
        return ""
    return str(values)


def _pick_connection_accounts(graph: nx.MultiDiGraph) -> list[str]:
    candidates: list[tuple[int, int, str]] = []
    for node_id, node_data in graph.nodes(data=True):
        if node_data.get("type") != "Account" or node_data.get("is_case"):
            continue
        suspicious_degree = 0
        for _, _, edge_data in graph.in_edges(node_id, data=True):
            suspicious_degree += int(bool(edge_data.get("suspicious_flag")))
        for _, _, edge_data in graph.out_edges(node_id, data=True):
            suspicious_degree += int(bool(edge_data.get("suspicious_flag")))
        high_risk = int(bool(node_data.get("high_risk_flag")))
        candidates.append((suspicious_degree, high_risk, node_id))

    candidates.sort(reverse=True)
    return [node_id for _, _, node_id in candidates[:2]]


def _typology_from_decision(decision: dict | None) -> str:
    if not decision:
        return "pending_kyc"
    if decision.get("sanctions_hit"):
        return "sanctions_watchlist"
    if decision.get("pep_hit"):
        return "pep_linked"
    if decision.get("adverse_media_hit"):
        return "layering"
    if decision.get("outcome") == "REJECT":
        return "high_risk_country"
    if decision.get("outcome") == "REVIEW":
        return "rapid_in_out"
    return "normal"


def attach_case_overlay(
    graph: nx.MultiDiGraph,
    application: dict,
    decision: dict | None = None,
    reviews: list[dict] | None = None,
) -> dict[str, Any]:
    """
    Add the selected KYC case to an existing transaction graph.
    """
    applicant = application.get("applicant_data", {})
    short_id = str(application.get("id", application.get("reference", "case")))[:8]
    case_reference = application.get("reference", "case")
    application_type = application.get("type", "retail")
    risk_ratio = _to_risk_ratio((decision or {}).get("risk_score"))

    owner_id = f"CASE-OWNER-{short_id}"
    account_id = f"CASE-ACC-{short_id}"
    application_id = f"CASE-APP-{short_id}"
    decision_id = f"CASE-DEC-{short_id}"
    focus_nodes = [owner_id, account_id, application_id]

    if application_type in {"corporate", "sme"}:
        owner_type = "Company"
        owner_label = applicant.get("company_legal_name") or applicant.get("registration_number") or case_reference
        owner_country = applicant.get("country_of_incorporation", "")
        owner_attrs = {
            "offshore_flag": owner_country in {"IR", "KP", "SY", "CU"},
            "shell_flag": bool(applicant.get("ownership_complexity_indicator")),
        }
    else:
        owner_type = "Person"
        owner_label = applicant.get("full_name") or case_reference
        owner_country = _first(applicant.get("current_nationalities")) or applicant.get("nationality", "")
        owner_attrs = {
            "employment": applicant.get("employment_status", "Unknown"),
            "is_pep": bool((decision or {}).get("pep_hit") or applicant.get("pep_declared")),
        }

    graph.add_node(
        owner_id,
        type=owner_type,
        label=owner_label,
        country=owner_country,
        risk_score=risk_ratio,
        is_case=True,
        **owner_attrs,
    )
    graph.add_node(
        account_id,
        type="Account",
        label=f"Case Account {case_reference}",
        balance=float(applicant.get("declared_balance", 0.0) or 0.0),
        currency=applicant.get("account_currency", "EUR"),
        dormant=False,
        high_risk_flag=bool(decision and decision.get("risk_score", 0) >= 50),
        is_case=True,
    )
    graph.add_node(
        application_id,
        type="Application",
        label=case_reference,
        status=application.get("status", "pending"),
        application_type=application_type,
        submitted_by=application.get("submitted_by", "ui-user"),
        created_at=application.get("created_at", ""),
        is_case=True,
    )

    graph.add_edge(owner_id, account_id, relation="OWNS", source="kyc_case")
    graph.add_edge(owner_id, application_id, relation="SUBMITTED", source="kyc_case")

    if applicant.get("branch_code"):
        branch_id = f"BRANCH-{applicant['branch_code']}"
        graph.add_node(
            branch_id,
            type="Branch",
            label=f"Branch {applicant['branch_code']}",
            branch_code=applicant["branch_code"],
            is_case=True,
        )
        graph.add_edge(application_id, branch_id, relation="ORIGINATED_AT", source="kyc_case")
        focus_nodes.append(branch_id)

    if decision:
        graph.add_node(
            decision_id,
            type="Decision",
            label=decision.get("outcome", "PENDING"),
            outcome=decision.get("outcome", "PENDING"),
            risk_score=decision.get("risk_score", 0),
            confidence_score=decision.get("confidence_score", 0.0),
            human_review_required=decision.get("human_review_required", False),
            is_case=True,
        )
        graph.add_edge(application_id, decision_id, relation="DECIDED_AS", source="kyc_case")
        focus_nodes.append(decision_id)

        if decision.get("human_review_required"):
            review_node = f"CASE-REVIEW-{short_id}"
            graph.add_node(
                review_node,
                type="Review",
                label="Human Review Queue",
                status="pending",
                is_case=True,
            )
            graph.add_edge(decision_id, review_node, relation="ESCALATED_TO", source="kyc_case")
            focus_nodes.append(review_node)

        control_flags = [
            ("sanctions_hit", "Sanctions Signal"),
            ("pep_hit", "PEP Signal"),
            ("adverse_media_hit", "Adverse Media Signal"),
        ]
        for key, label in control_flags:
            if decision.get(key):
                control_node = f"CASE-{key.upper()}-{short_id}"
                graph.add_node(control_node, type="Control", label=label, is_case=True)
                graph.add_edge(decision_id, control_node, relation="FLAGGED_BY", source="kyc_case")
                focus_nodes.append(control_node)

        missing_documents = decision.get("missing_documents") or []
        if missing_documents:
            docs_node = f"CASE-DOCS-{short_id}"
            graph.add_node(
                docs_node,
                type="Control",
                label=f"Missing Docs ({len(missing_documents)})",
                documents=", ".join(missing_documents),
                is_case=True,
            )
            graph.add_edge(application_id, docs_node, relation="REQUIRES", source="kyc_case")
            focus_nodes.append(docs_node)

    for document in application.get("documents", []):
        document_id = f"DOC-{short_id}-{document.get('id', document.get('filename', 'doc'))[:6]}"
        graph.add_node(
            document_id,
            type="Document",
            label=document.get("filename", "document"),
            document_type=document.get("document_type", "other"),
            is_case=True,
        )
        graph.add_edge(application_id, document_id, relation="SUPPORTED_BY", source="kyc_case")
        focus_nodes.append(document_id)

    linked_accounts = _pick_connection_accounts(graph)
    typology = _typology_from_decision(decision)
    suspicious_link = bool(decision and decision.get("outcome") in {"REVIEW", "REJECT"})
    amount = round(5_000 + ((decision or {}).get("risk_score", 20) * 325), 2)
    note = (
        f"KYC case {case_reference} projected into the monitoring graph. "
        "This bridge shows how onboarding risk can be correlated with downstream network activity."
    )

    if linked_accounts:
        timestamp = datetime.now(timezone.utc).isoformat()
        source_account = linked_accounts[0]
        graph.add_edge(
            source_account,
            account_id,
            relation="TRANSFERRED_TO",
            amount=amount,
            timestamp=timestamp,
            currency=applicant.get("account_currency", "EUR"),
            channel="KYC_CASE_LINK",
            suspicious_flag=suspicious_link,
            typology=typology,
            analyst_note=note,
            source="kyc_case",
        )
        if len(linked_accounts) > 1:
            target_account = linked_accounts[1]
            graph.add_edge(
                account_id,
                target_account,
                relation="TRANSFERRED_TO",
                amount=round(amount * 0.82, 2),
                timestamp=timestamp,
                currency=applicant.get("account_currency", "EUR"),
                channel="KYC_CASE_LINK",
                suspicious_flag=suspicious_link,
                typology=typology,
                analyst_note=note,
                source="kyc_case",
            )
        focus_nodes.extend(linked_accounts)

    review_count = len(reviews or [])
    return {
        "focus_nodes": focus_nodes,
        "linked_accounts": linked_accounts,
        "typology": typology,
        "review_count": review_count,
        "risk_score": (decision or {}).get("risk_score"),
        "outcome": (decision or {}).get("outcome", "PENDING"),
    }


def build_focus_subgraph(graph: nx.MultiDiGraph, focus_nodes: list[str]) -> nx.MultiDiGraph:
    """
    Return the suspicious graph plus the selected case neighborhood.
    """
    focus_set = {node for node in focus_nodes if node in graph}
    for node in list(focus_set):
        focus_set.update(graph.predecessors(node))
        focus_set.update(graph.successors(node))

    neighborhood = graph.subgraph(focus_set).copy() if focus_set else nx.MultiDiGraph()
    suspicious_edges = [
        (u, v, k)
        for u, v, k, edge_data in graph.edges(keys=True, data=True)
        if edge_data.get("suspicious_flag") is True
    ]
    suspicious = graph.edge_subgraph(suspicious_edges).copy() if suspicious_edges else nx.MultiDiGraph()

    if suspicious.number_of_nodes() == 0:
        return neighborhood
    if neighborhood.number_of_nodes() == 0:
        return suspicious
    return nx.compose(suspicious, neighborhood)


def export_case_snapshot(
    application: dict,
    decision: dict | None,
    overlay: dict[str, Any],
    output_dir: str = "data/output",
) -> str:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    case_path = output_path / "selected_case_snapshot.json"
    payload = {
        "application": application,
        "decision": decision,
        "overlay": overlay,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    case_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return str(case_path)
