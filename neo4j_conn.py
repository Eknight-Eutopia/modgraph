from neo4j import GraphDatabase

from utils.logger import get_logger


class Neo4jConnection:
    def __init__(self, uri, auth):
        self._driver = GraphDatabase.driver(uri, auth=auth)
        self.logger = get_logger(__name__)

    def close(self):
        self._driver.close()

    def verify_connectivity(self):
        try:
            with self._driver.session() as session:
                session.run("RETURN 1")
            self.logger.info("Successfully connected to Neo4j database.")
        except Exception as e:
            self.logger.error(f"Failed to connect to Neo4j database: {e}")
            raise

    def initialize_database(self):
        constraints = [
            "CREATE CONSTRAINT module_name_unique IF NOT EXISTS FOR (m:Module) REQUIRE m.name IS UNIQUE",
            "CREATE CONSTRAINT symbol_name_unique IF NOT EXISTS FOR (s:Symbol) REQUIRE s.name IS UNIQUE",
        ]

        with self._driver.session() as session:
            for query in constraints:
                session.run(query)
            self.logger.info("Database initialized with necessary constraints.")

    def save_graph(self, graph_payload):
        with self._driver.session() as session:
            session.execute_write(self._merge_modules, graph_payload["modules"])
            session.execute_write(self._merge_symbols, graph_payload["symbols"])
            session.execute_write(self._clear_module_relationships, graph_payload["modules"])
            session.execute_write(self._merge_depends_on, graph_payload["depends_on"])
            session.execute_write(self._merge_exports, graph_payload["exports"])
            session.execute_write(self._merge_uses, graph_payload["uses"])
            session.execute_write(self._merge_resolves_to, graph_payload["resolves_to"])

        self.logger.info(
            "Graph persisted to Neo4j: %s modules, %s symbols, %s module dependencies, %s exports, %s symbol uses, %s resolved uses",
            len(graph_payload["modules"]),
            len(graph_payload["symbols"]),
            len(graph_payload["depends_on"]),
            len(graph_payload["exports"]),
            len(graph_payload["uses"]),
            len(graph_payload["resolves_to"]),
        )

    @staticmethod
    def _merge_modules(tx, modules):
        if not modules:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MERGE (m:Module {name: row.name})
            SET m.path = row.path,
                m.is_root = row.is_root,
                m.resolved = row.resolved
            """,
            rows=modules,
        )

    @staticmethod
    def _merge_symbols(tx, symbols):
        if not symbols:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MERGE (s:Symbol {name: row.name})
            """,
            rows=symbols,
        )

    @staticmethod
    def _clear_module_relationships(tx, modules):
        if not modules:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MATCH (m:Module {name: row.name})-[rel:DEPENDS_ON|EXPORTS|USES_SYMBOL|RESOLVES_TO]->()
            DELETE rel
            """,
            rows=modules,
        )

    @staticmethod
    def _merge_depends_on(tx, dependencies):
        if not dependencies:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MERGE (src:Module {name: row.from})
            MERGE (dst:Module {name: row.to})
            MERGE (src)-[:DEPENDS_ON]->(dst)
            """,
            rows=dependencies,
        )

    @staticmethod
    def _merge_exports(tx, exports):
        if not exports:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MATCH (m:Module {name: row.module})
            MATCH (s:Symbol {name: row.symbol})
            MERGE (m)-[:EXPORTS]->(s)
            """,
            rows=exports,
        )

    @staticmethod
    def _merge_uses(tx, uses):
        if not uses:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MATCH (m:Module {name: row.module})
            MATCH (s:Symbol {name: row.symbol})
            MERGE (m)-[:USES_SYMBOL]->(s)
            """,
            rows=uses,
        )

    @staticmethod
    def _merge_resolves_to(tx, resolved_uses):
        if not resolved_uses:
            return

        tx.run(
            """
            UNWIND $rows AS row
            MATCH (m:Module {name: row.module})
            MATCH (s:Symbol {name: row.symbol})
            MATCH (provider:Module {name: row.provider})
            MERGE (m)-[:USES_SYMBOL]->(s)
            MERGE (provider)-[:EXPORTS]->(s)
            MERGE (m)-[:RESOLVES_TO {symbol: row.symbol}]->(provider)
            """,
            rows=resolved_uses,
        )
