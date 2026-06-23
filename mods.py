import os
from collections import deque
from dataclasses import dataclass

from utils.logger import get_logger
from utils.module import (
    build_module_index,
    get_module_dependencies,
    get_module_name,
    get_module_symbols,
    normalize_module_name,
)

logger = get_logger(__name__)


@dataclass
class ModuleRecord:
    name: str
    path: str
    resolved: bool
    dependencies: list[str]
    missing_dependencies: list[str]
    exported_symbols: list[str]
    undefined_symbols: list[str]


class ModGraph:
    def __init__(self, filename, dep_dir):
        self.mod_path = os.path.abspath(filename)
        self.dep_dir = os.path.abspath(dep_dir)
        self.module_index = build_module_index(self.dep_dir)
        self.module_index.setdefault(normalize_module_name(self.mod_path), self.mod_path)
        self.module_index.setdefault(get_module_name(self.mod_path), self.mod_path)
        self.root_module_name = get_module_name(self.mod_path)

        self.modules = {}
        self.symbol_providers = {}

    def _collect_module_record(self, mod_path):
        mod_path = os.path.abspath(mod_path)
        module_name = get_module_name(mod_path)
        dependencies = get_module_dependencies(
            mod_path,
            self.dep_dir,
            module_index=self.module_index,
        )

        if dependencies is None:
            logger.warning(f"模块 {module_name} 的依赖信息获取失败，按无依赖处理")
            dependencies = []
        else:
            logger.info(f"模块 {module_name} 的依赖模块: {dependencies}")

        exported_symbols, undefined_symbols = get_module_symbols(mod_path)
        if exported_symbols is None or undefined_symbols is None:
            logger.warning(f"模块 {module_name} 的符号信息获取失败，按空集合处理")
            exported_symbols = []
            undefined_symbols = []
        else:
            logger.debug(f"模块 {module_name} 的导出符号: {exported_symbols}")
            logger.debug(f"模块 {module_name} 的未定义符号: {undefined_symbols}")
            logger.info(f"模块 {module_name} 的导出符号数量: {len(exported_symbols)}")
            logger.info(f"模块 {module_name} 的外部符号数量: {len(undefined_symbols)}")

        resolved_dependencies = []
        missing_dependencies = []

        for dep_item in dependencies:
            for dep_name, dep_path in dep_item.items():
                normalized_name = normalize_module_name(dep_name)
                if dep_path:
                    resolved_path = os.path.abspath(dep_path)
                    self.module_index[normalized_name] = resolved_path
                    resolved_name = get_module_name(resolved_path)
                    self.module_index[resolved_name] = resolved_path
                    resolved_dependencies.append(resolved_name)
                else:
                    missing_dependencies.append(normalized_name)
                    logger.warning(f"未找到模块 {module_name} 的依赖 {normalized_name} 的路径，跳过该依赖")

        record = ModuleRecord(
            name=module_name,
            path=mod_path,
            resolved=True,
            dependencies=sorted(set(resolved_dependencies)),
            missing_dependencies=sorted(set(missing_dependencies)),
            exported_symbols=sorted(set(exported_symbols)),
            undefined_symbols=sorted(set(undefined_symbols)),
        )
        self.modules[module_name] = record

        for symbol_name in record.exported_symbols:
            providers = self.symbol_providers.get(symbol_name, [])
            if providers and module_name not in providers:
                logger.warning(
                    f"符号 {symbol_name} 同时由模块 {providers} 和 {module_name} 导出，"
                    f"后续关系将保留多个导出者"
                )
            self.symbol_providers.setdefault(symbol_name, [])
            if module_name not in self.symbol_providers[symbol_name]:
                self.symbol_providers[symbol_name].append(module_name)

        return record

    def retrieve_module_info(self):
        queue = deque([self.mod_path])
        visited_paths = set()

        while queue:
            current_path = os.path.abspath(queue.popleft())
            if current_path in visited_paths:
                continue

            visited_paths.add(current_path)
            record = self._collect_module_record(current_path)

            for dep_name in record.dependencies:
                dep_path = self.module_index.get(dep_name)
                if dep_path and os.path.abspath(dep_path) not in visited_paths:
                    queue.append(dep_path)

        logger.info(f"递归完成，共收集模块 {len(self.modules)} 个")
        return self.modules

    def build_graph_payload(self):
        if not self.modules:
            self.retrieve_module_info()

        modules_payload = {}
        symbols_payload = {}
        depends_on = set()
        exports = set()
        uses = set()
        resolves_to = set()
        ignored_undefined_symbols = set()

        for module_name, record in self.modules.items():
            modules_payload[module_name] = {
                "name": module_name,
                "path": record.path,
                "is_root": module_name == self.root_module_name,
                "resolved": record.resolved,
            }

            for dep_name in record.dependencies:
                depends_on.add((module_name, dep_name))

            for missing_dep in record.missing_dependencies:
                depends_on.add((module_name, missing_dep))
                modules_payload.setdefault(
                    missing_dep,
                    {
                        "name": missing_dep,
                        "path": None,
                        "is_root": False,
                        "resolved": False,
                    },
                )

            for symbol_name in record.exported_symbols:
                symbols_payload[symbol_name] = {"name": symbol_name}
                exports.add((module_name, symbol_name))

            for symbol_name in record.undefined_symbols:
                provider_names = self.symbol_providers.get(symbol_name, [])
                if not provider_names:
                    ignored_undefined_symbols.add((module_name, symbol_name))
                    continue

                symbols_payload[symbol_name] = {"name": symbol_name}
                uses.add((module_name, symbol_name))
                for provider_name in provider_names:
                    resolves_to.add((module_name, symbol_name, provider_name))

        if ignored_undefined_symbols:
            logger.info(
                "忽略 %d 个无法由模块提供的未定义符号，默认视为内核导出或当前模块图外部符号",
                len(ignored_undefined_symbols),
            )

        return {
            "modules": sorted(modules_payload.values(), key=lambda item: item["name"]),
            "symbols": sorted(symbols_payload.values(), key=lambda item: item["name"]),
            "depends_on": sorted(
                [{"from": src, "to": dst} for src, dst in depends_on],
                key=lambda item: (item["from"], item["to"]),
            ),
            "exports": sorted(
                [{"module": module_name, "symbol": symbol_name} for module_name, symbol_name in exports],
                key=lambda item: (item["module"], item["symbol"]),
            ),
            "uses": sorted(
                [{"module": module_name, "symbol": symbol_name} for module_name, symbol_name in uses],
                key=lambda item: (item["module"], item["symbol"]),
            ),
            "resolves_to": sorted(
                [
                    {"module": module_name, "symbol": symbol_name, "provider": provider_name}
                    for module_name, symbol_name, provider_name in resolves_to
                ],
                key=lambda item: (item["module"], item["symbol"], item["provider"]),
            ),
        }
