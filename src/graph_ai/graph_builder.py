"""
graph_builder.py - Builds a NetworkX graph from synthetic AML entities.
Nodes: Person, Company, Account
Edges: OWNS, TRANSFERRED_TO, WORKS_FOR, CONTROLS
"""

import logging
import networkx as nx

from src.graph_ai.models import Account, Company, Person, Transaction

logger = logging.getLogger(__name__)


class GraphBuilder:
    """Constructs a directed multigraph from synthetic AML data."""

    def __init__(self):
        self.G: nx.MultiDiGraph = nx.MultiDiGraph()

    def build(
        self,
        persons: list[Person],
        companies: list[Company],
        accounts: list[Account],
        transactions: list[Transaction],
    ) -> nx.MultiDiGraph:
        """Build the full graph from all entity lists."""
        self._add_person_nodes(persons)
        self._add_company_nodes(companies)
        self._add_account_nodes(accounts)
        self._add_ownership_edges(persons, companies, accounts)
        self._add_transaction_edges(transactions)
        logger.info(
            f"Graph built: {self.G.number_of_nodes()} nodes, "
            f"{self.G.number_of_edges()} edges"
        )
        return self.G

    def _add_person_nodes(self, persons: list[Person]) -> None:
        for p in persons:
            self.G.add_node(
                p.id,
                type="Person",
                label=p.full_name,
                country=p.country,
                risk_score=p.risk_score,
                employment=p.employment,
                is_pep=p.is_pep,
                age=p.age,
            )

    def _add_company_nodes(self, companies: list[Company]) -> None:
        for c in companies:
            self.G.add_node(
                c.id,
                type="Company",
                label=c.name,
                country=c.country,
                offshore_flag=c.offshore_flag,
                shell_flag=c.shell_flag,
                risk_score=c.risk_score,
            )

    def _add_account_nodes(self, accounts: list[Account]) -> None:
        for a in accounts:
            self.G.add_node(
                a.id,
                type="Account",
                label=a.iban,
                balance=a.balance,
                currency=a.currency,
                dormant=a.dormant,
                high_risk_flag=a.high_risk_flag,
            )

    def _add_ownership_edges(
        self,
        persons: list[Person],
        companies: list[Company],
        accounts: list[Account],
    ) -> None:
        account_map = {a.id: a for a in accounts}
        for p in persons:
            for acc_id in p.account_ids:
                if acc_id in account_map:
                    self.G.add_edge(p.id, acc_id, relation="OWNS")

        for c in companies:
            for acc_id in c.account_ids:
                if acc_id in account_map:
                    self.G.add_edge(c.id, acc_id, relation="OWNS")

    def _add_transaction_edges(self, transactions: list[Transaction]) -> None:
        for t in transactions:
            self.G.add_edge(
                t.from_account,
                t.to_account,
                relation="TRANSFERRED_TO",
                txn_id=t.id,
                amount=t.amount,
                timestamp=t.timestamp.isoformat(),
                currency=t.currency,
                channel=t.channel,
                suspicious_flag=t.suspicious_flag,
                typology=t.typology or "",
                analyst_note=t.analyst_note or "",
            )

    def get_suspicious_subgraph(self) -> nx.MultiDiGraph:
        """Return subgraph containing only suspicious transaction edges."""
        suspicious_edges = [
            (u, v, k)
            for u, v, k, d in self.G.edges(data=True, keys=True)
            if d.get("suspicious_flag") is True
        ]
        return self.G.edge_subgraph(suspicious_edges).copy()

    def get_stats(self) -> dict:
        """Return basic graph statistics."""
        return {
            "total_nodes": self.G.number_of_nodes(),
            "total_edges": self.G.number_of_edges(),
            "person_nodes": sum(1 for _, d in self.G.nodes(data=True) if d.get("type") == "Person"),
            "company_nodes": sum(1 for _, d in self.G.nodes(data=True) if d.get("type") == "Company"),
            "account_nodes": sum(1 for _, d in self.G.nodes(data=True) if d.get("type") == "Account"),
            "suspicious_edges": sum(
                1 for _, _, d in self.G.edges(data=True) if d.get("suspicious_flag") is True
            ),
        }
