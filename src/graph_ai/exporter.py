"""
exporter.py - Exports graph data to JSON, CSV, and nodes.json formats.
Output is compatible with Sentinel, Splunk, Elastic, Neo4j, Cosmos DB, ML models.
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

import networkx as nx
import pandas as pd

from src.graph_ai import config
from src.graph_ai.models import Account, Company, Person, Transaction

logger = logging.getLogger(__name__)


def _ensure_output_dir(path: str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


class DataExporter:
    """Exports synthetic AML data to multiple formats."""

    def __init__(self, output_dir: str = config.OUTPUT_DIR):
        self.output_dir = _ensure_output_dir(output_dir)

    def export_transactions_csv(self, transactions: list[Transaction]) -> str:
        """Export transactions to CSV - compatible with Sentinel / Splunk ingestion."""
        rows = [
            {
                "id": t.id,
                "from_account": t.from_account,
                "to_account": t.to_account,
                "amount": t.amount,
                "timestamp": t.timestamp.isoformat(),
                "currency": t.currency,
                "channel": t.channel,
                "suspicious_flag": t.suspicious_flag,
                "typology": t.typology or "",
                "analyst_note": t.analyst_note or "",
            }
            for t in transactions
        ]
        df = pd.DataFrame(rows)
        path = self.output_dir / "transactions.csv"
        df.to_csv(path, index=False)
        logger.info(f"Exported {len(rows)} transactions -> {path}")
        return str(path)

    def export_nodes_json(
        self,
        persons: list[Person],
        companies: list[Company],
        accounts: list[Account],
    ) -> str:
        """Export all nodes to nodes.json - compatible with Neo4j / Cosmos DB import."""
        nodes = []
        for p in persons:
            nodes.append({"node_type": "Person", **p.model_dump()})
        for c in companies:
            nodes.append({"node_type": "Company", **c.model_dump()})
        for a in accounts:
            nodes.append({"node_type": "Account", **a.model_dump()})

        path = self.output_dir / "nodes.json"
        with open(path, "w") as f:
            json.dump(nodes, f, indent=2, default=str)
        logger.info(f"Exported {len(nodes)} nodes -> {path}")
        return str(path)

    def export_graph_json(self, G: nx.MultiDiGraph) -> str:
        """Export full graph to graph.json using node-link format."""
        data = nx.node_link_data(G)
        path = self.output_dir / "graph.json"
        with open(path, "w") as f:
            json.dump(data, f, indent=2, default=str)
        logger.info(f"Exported graph ({G.number_of_nodes()} nodes, {G.number_of_edges()} edges) -> {path}")
        return str(path)

    def export_all(
        self,
        persons: list[Person],
        companies: list[Company],
        accounts: list[Account],
        transactions: list[Transaction],
        G: nx.MultiDiGraph,
    ) -> dict[str, str]:
        """Run all exports and return paths."""
        return {
            "transactions_csv": self.export_transactions_csv(transactions),
            "nodes_json": self.export_nodes_json(persons, companies, accounts),
            "graph_json": self.export_graph_json(G),
        }
