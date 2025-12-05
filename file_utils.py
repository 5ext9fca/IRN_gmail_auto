"""文件实用工具与共享 helpers（Google 风格 docstring）。

提供用于路径解析与 header 值规范化的轻量函数。文档风格采用 Google docstring 格式。
"""

from pathlib import Path
from typing import Optional, Any, Dict


def resolve_target_path(target: Path, if_exists: str = "skip") -> Optional[Path]:
    """根据存在策略解析最终可写的目标 Path。

    Args:
        target: 期望写入的 Path。
        if_exists: 可选值 'skip'、'overwrite' 或 'add-suffix'。
            - 'skip': 如果目标存在则返回 None 表示跳过。
            - 'overwrite': 删除已有目标并返回该 Path 供调用者写入。
            - 'add-suffix': 在文件名后添加 -N 直到获得可用名称并返回之。

    Returns:
        Path | None: 可写的目标 Path；在策略为 'skip' 且目标存在时返回 None。
    """
    # If target doesn't exist, just return it
    if not target.exists():
        return target

    # target exists
    if if_exists == "overwrite":
        try:
            target.unlink()
        except Exception:
            # if deletion failed, still return the original target to allow overwrite
            return target
        return target

    if if_exists == "add-suffix":
        stem = target.stem
        suffix = target.suffix
        parent = target.parent
        i = 1
        candidate = parent / f"{stem}-{i}{suffix}"
        while candidate.exists():
            i += 1
            candidate = parent / f"{stem}-{i}{suffix}"
        return candidate

    # default: skip
    return None


# --- Small typing/runtime helpers used by multiple modules ---

def first_str(value: Any) -> str:
    """将 header-like 的值规范化为简单字符串。

    Behavior:
        - 如果 value 是非空列表，返回其第一个元素的字符串化结果。
        - 如果是 bytes/bytearray，按 UTF-8 解码（忽略解码错误）。
        - 如果 value 为 None 或空值，返回空字符串。

    Args:
        value: 输入值，可能是 list/tuple/bytes/None/str/其它对象。

    Returns:
        str: 规范化后的字符串。
    """
    if not value:
        return ''
    if isinstance(value, (list, tuple)) and value:
        return first_str(value[0])
    if isinstance(value, (bytes, bytearray)):
        try:
            return value.decode('utf-8', errors='ignore')
        except UnicodeDecodeError:
            return str(value)
    return str(value)


def as_mapping(obj: Any) -> Optional[Dict[str, Any]]:
    """当 obj 是映射类型（dict）时返回 obj，否则返回 None。

    Args:
        obj: 任意 object。

    Returns:
        Optional[Dict[str, Any]]: 如果 obj 是 dict，则返回 obj；否则返回 None。
    """
    return obj if isinstance(obj, dict) else None
