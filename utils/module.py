import glob
import os
import re
import subprocess

from utils.logger import get_logger

logger = get_logger(__name__)


def normalize_module_name(name):
    """将模块名或模块路径归一化为不带 .ko 后缀的模块名。"""
    base_name = os.path.basename(name)
    return os.path.splitext(base_name)[0]


def _get_modinfo_field(mod_path, field):
    try:
        return subprocess.check_output(
            ['modinfo', '-F', field, mod_path],
            text=True
        ).strip()
    except FileNotFoundError:
        logger.error("错误: modinfo 命令未找到，请安装 kmod")
    except subprocess.CalledProcessError as e:
        logger.error(f"模块 {os.path.basename(mod_path)} 的 {field} 信息获取失败: {e}")
    return None


def get_module_name(mod_path):
    """优先读取模块内部名称，失败时回退为文件名。"""
    internal_name = _get_modinfo_field(mod_path, 'name')
    if internal_name:
        return internal_name
    return normalize_module_name(mod_path)


def build_module_index(dep_dir):
    """
    递归扫描依赖目录中的模块文件，建立模块名到路径的索引。

    同时索引文件名和内部模块名，解决依赖名与文件名不一致的问题。
    """
    if not os.path.isdir(dep_dir):
        logger.error(f"依赖目录 {dep_dir} 不存在或不是目录")
        return {}

    ko_files = glob.glob(os.path.join(dep_dir, '**', '*.ko'), recursive=True)
    if not ko_files:
        logger.warning(f"在 {dep_dir} 中未找到任何 .ko 文件")

    name_to_path = {}
    for ko_path in ko_files:
        abs_path = os.path.abspath(ko_path)
        base_name = normalize_module_name(abs_path)
        name_to_path[base_name] = abs_path

        internal_name = _get_modinfo_field(abs_path, 'name')
        if internal_name:
            name_to_path[internal_name] = abs_path

    return name_to_path


def get_module_dependencies(mod_path, dep_dir, module_index=None):
    """
    获取指定模块的所有依赖模块，并尝试在 dep_dir 中定位每个依赖模块的文件路径。

    改进：同时以文件名和内部模块名建立映射，解决依赖名与文件名不一致的问题。

    Args:
        mod_path (str): 目标模块的 .ko 文件路径。
        dep_dir (str): 存放依赖模块的根目录（递归搜索所有子目录）。

    Returns:
        list: 每个元素为 {依赖模块名: 路径} 的字典，若未找到路径则值为 None。
              若 modinfo 执行失败则返回 None。
    """
    mod_name = os.path.basename(mod_path)

    # 1. 获取依赖名列表
    output = _get_modinfo_field(mod_path, 'depends')
    if output is None:
        return None
    depends = [normalize_module_name(dep) for dep in output.split(',') if dep.strip()]

    if not depends:
        return []

    # 2. 检查依赖目录是否存在
    if not os.path.isdir(dep_dir):
        logger.error(f"依赖目录 {dep_dir} 不存在或不是目录")
        return None

    # 3. 复用已构建的索引，避免递归遍历时重复扫描整个依赖目录
    if module_index is None:
        module_index = build_module_index(dep_dir)

    # 4. 生成结果列表
    result_list = [{dep: module_index.get(dep)} for dep in depends]
    return result_list


def get_module_symbols(ko_path):
    """获取内核模块的导出符号和未定义符号"""
    try:
        output = subprocess.check_output(['readelf', '-sW', ko_path], text=True)
    except FileNotFoundError:
        logger.error("错误: readelf 命令未找到，请安装 binutils")
        return None, None
    except subprocess.CalledProcessError as e:
        logger.error(f"执行 readelf 失败: {e}")
        return None, None

    exported = set()
    undefined = set()

    for line in output.splitlines():
        match = re.match(r'\s+\d+:\s+([0-9a-f]+)\s+\d+\s+(\w+)\s+(\w+)\s+(\w+)\s+(\S+)\s+(\S+)', line)
        if not match:
            continue

        value, typ, bind, vis, ndx, name = match.groups()

        if (
            name.startswith('__ksymtab_')
            and not name.startswith('__ksymtab_strings')
            and name not in {'__ksymtab_gpl', '__ksymtab_unused', '__ksymtab_unused_gpl'}
        ):
            exported_name = name.removeprefix('__ksymtab_')
            if exported_name:
                exported.add(exported_name)

        if ndx == 'UND' and name:
            undefined.add(name)

    return sorted(exported), sorted(undefined)
