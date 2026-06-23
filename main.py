import os
import argparse

from neo4j_conn import Neo4jConnection
from mods import ModGraph
from config.config import config
from utils.logger import get_logger

logger = get_logger(__name__)

URI = config["neo4j"]["url"]
USERNAME = config["neo4j"]["username"]
PASSWORD = config["neo4j"]["password"]
AUTH = (USERNAME, PASSWORD)

def main():
    parser = argparse.ArgumentParser(
        prog="ModGraph",
        description="A tool to visualize and analyze module dependencies in a project."
    )

    parser.add_argument('filename')
    parser.add_argument('-d', '--dep_dir', required=True)

    args = parser.parse_args()

    # connect to Neo4j database
    neo4j_conn = Neo4jConnection(URI, AUTH)
    try:
        neo4j_conn.verify_connectivity()
        neo4j_conn.initialize_database()

        # collect graph data and persist it
        modgraph = ModGraph(args.filename, args.dep_dir)
        modgraph.retrieve_module_info()
        graph_payload = modgraph.build_graph_payload()
        neo4j_conn.save_graph(graph_payload)

        logger.info(
            "模块图写入完成: root=%s, modules=%d, symbols=%d",
            os.path.basename(args.filename),
            len(graph_payload["modules"]),
            len(graph_payload["symbols"]),
        )
    finally:
        neo4j_conn.close()


if __name__ == "__main__":
    main()
