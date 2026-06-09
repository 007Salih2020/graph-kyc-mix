"""
KYC Autopilot CLI — demo-friendly command-line interface.
Usage: python -m src.cli.app <command>
"""
import asyncio
import json
from pathlib import Path
from typing import Optional
from uuid import UUID

import httpx
import typer
from rich.console import Console
from rich.table import Table
from rich import print as rprint

app = typer.Typer(name="kyc", help="KYC Autopilot CLI")
console = Console()

API_BASE = "http://localhost:8000"


def _api(method: str, path: str, **kwargs) -> dict:
    with httpx.Client(base_url=API_BASE, timeout=30) as client:
        resp = getattr(client, method)(path, **kwargs)
        resp.raise_for_status()
        return resp.json()


@app.command()
def submit(file: Path = typer.Option(..., "--file", "-f", help="Path to applicant JSON file")):
    """Submit a new KYC application from a JSON file."""
    with open(file) as f:
        data = json.load(f)

    result = _api("post", "/applications", json=data)
    rprint(f"[green]✓ Application submitted[/green]")
    rprint(f"  Reference: [bold]{result['reference']}[/bold]")
    rprint(f"  ID: {result['id']}")
    rprint(f"  Status: {result['status']}")


@app.command("attach-doc")
def attach_doc(
    id: str = typer.Option(..., "--id", help="Application ID"),
    file: Path = typer.Option(..., "--file", "-f", help="Document file path"),
    doc_type: str = typer.Option(..., "--type", "-t", help="Document type (passport, utility_bill, etc.)"),
):
    """Attach a document to an application."""
    with open(file, "rb") as f:
        files = {"file": (file.name, f, "application/octet-stream")}
        data = {"document_type": doc_type}
        with httpx.Client(base_url=API_BASE, timeout=30) as client:
            resp = client.post(f"/applications/{id}/documents", files=files, data=data)
            resp.raise_for_status()
            result = resp.json()

    rprint(f"[green]✓ Document attached[/green]")
    rprint(f"  Document ID: {result['document_id']}")
    rprint(f"  Extraction confidence: {result['extraction_confidence']:.2f}")


@app.command("run")
def run_workflow(id: str = typer.Option(..., "--id", help="Application ID")):
    """Run the KYC workflow for an application."""
    rprint(f"[yellow]Running KYC workflow for {id}...[/yellow]")
    result = _api("post", f"/applications/{id}/run")

    outcome = result["outcome"]
    colour = {"APPROVE": "green", "REVIEW": "yellow", "REJECT": "red"}.get(outcome, "white")
    rprint(f"\n[{colour}]Outcome: {outcome}[/{colour}]")
    rprint(f"  Risk score: {result['risk_score']}/100")
    rprint(f"  Confidence: {result['confidence_score']:.2f}")
    rprint(f"  Human review required: {result['human_review_required']}")


@app.command("review-queue")
def review_queue():
    """Show all pending review cases."""
    cases = _api("get", "/review-queue")
    if not cases:
        rprint("[green]No pending review cases.[/green]")
        return

    table = Table(title="Pending Review Queue")
    table.add_column("Reference", style="cyan")
    table.add_column("Application ID")
    table.add_column("Routing Reason")
    table.add_column("Created At")

    for case in cases:
        table.add_row(
            case.get("reference", "—"),
            case["application_id"][:8] + "...",
            (case.get("routing_reason") or "")[:60],
            case["created_at"][:19],
        )
    console.print(table)


@app.command()
def approve(
    id: str = typer.Option(..., "--id", help="Application ID"),
    note: str = typer.Option(..., "--note", help="Reviewer note"),
    reviewer: str = typer.Option("analyst@bank.com", "--reviewer", help="Reviewer identity"),
):
    """Approve an application after human review."""
    result = _api("post", f"/applications/{id}/review", json={
        "outcome": "approved",
        "reviewer_actor": reviewer,
        "reviewer_note": note,
    })
    rprint(f"[green]✓ Application approved by {reviewer}[/green]")


@app.command()
def reject(
    id: str = typer.Option(..., "--id", help="Application ID"),
    note: str = typer.Option(..., "--note", help="Reviewer note"),
    reviewer: str = typer.Option("analyst@bank.com", "--reviewer", help="Reviewer identity"),
):
    """Reject an application after human review."""
    result = _api("post", f"/applications/{id}/review", json={
        "outcome": "rejected",
        "reviewer_actor": reviewer,
        "reviewer_note": note,
    })
    rprint(f"[red]✗ Application rejected by {reviewer}[/red]")


@app.command("export-audit")
def export_audit(
    id: str = typer.Option(..., "--id", help="Application ID"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output file path"),
):
    """Export the full audit trail for an application."""
    result = _api("get", f"/audit/{id}")

    if output:
        with open(output, "w") as f:
            json.dump(result, f, indent=2)
        rprint(f"[green]✓ Audit trail exported to {output}[/green]")
    else:
        rprint(json.dumps(result, indent=2))


if __name__ == "__main__":
    app()
