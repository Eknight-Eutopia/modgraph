# modgraph

A simple tool to view kernel modules dependency graph

## Install

python virtual environment
```shell
uv sync
```

neo4j docker:
```shell
docker pull neo4j:2026.03.1
```

## Usage

```shell
python main.py /path/to/target.ko -d /path/to/modules
```

The script will recursively parse:

- target module and all reachable dependency modules
- exported symbols from every parsed module
- undefined symbols required by every parsed module

Then it writes the graph to Neo4j with:

- `(:Module {name, path, is_root, resolved})`
- `(:Symbol {name})`
- `(:Module)-[:DEPENDS_ON]->(:Module)`
- `(:Module)-[:EXPORTS]->(:Symbol)`
- `(:Module)-[:USES_SYMBOL]->(:Symbol)`
- `(:Module)-[:RESOLVES_TO {symbol}]->(:Module)`


## Example
![](./assets/visualisation.png)