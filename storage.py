"""本地存储后端，用于保存原始 .eml 文件（Google 风格 docstring）。

该模块实现了 LocalEmail 和 EmailStorage，用于将原始邮件字节保存到本地目录，
并提供读取与列举功能。
"""
from datetime import datetime
from typing import Any, Dict, Iterable, Iterator, List, Optional, overload
from pathlib import Path
from loguru import logger
from email_parser import decode_email_bytes
from file_utils import as_mapping


class LocalEmail:
    """表示已保存的本地 .eml 文件，提供读取与解析的便捷方法。

    Attributes:
        path (Path): 保存的文件路径。

    Methods:
        create(save_dir, raw_email_bytes, email_id): 将字节写入磁盘并返回 LocalEmail 实例。
        read_raw(): 返回文件原始字节。
        read_message(): 使用 eml_parser 解析并返回字典结构。
    """
    path: Path

    def __init__(self, path: Path):
        self.path = Path(path)

    @classmethod
    def create(cls, save_dir: Path, raw_email_bytes: bytes, email_id: str) -> "LocalEmail":
        """创建并保存新的 .eml 文件，并返回 LocalEmail 实例。

        Args:
            save_dir: 目标保存目录。
            raw_email_bytes: 邮件原始字节。
            email_id: 用于构造文件名前缀的 email id。

        Returns:
            LocalEmail: 指向新保存文件的实例。
        """
        save_dir = Path(save_dir)
        save_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'{email_id}_{timestamp}.eml'
        save_path = save_dir / filename
        with save_path.open('wb') as f:
            f.write(raw_email_bytes)
        return cls(save_path)

    def read_raw(self) -> bytes:
        """返回已保存 .eml 文件的原始字节。"""
        with self.path.open('rb') as f:
            return f.read()

    def read_message(self) -> Dict[str, Any]:
        """解析已保存的 .eml 字节并返回 eml_parser 的解析字典。

        Returns:
            dict: eml_parser 返回的解析字典（包含 'header','body','attachment' 等）。
        """
        return decode_email_bytes(self.read_raw())

    @property
    def stem(self) -> str:
        return self.path.stem

    def __repr__(self) -> str:  # pragma: no cover - convenience
        return f"LocalEmail({self.path!s})"


class EmailStorage:
    """Local email storage helper for saving and enumerating .eml files.

    Attributes:
        save_dir (Path): 存储目录。

    Methods:
        save(raw_email_bytes, email_id) -> LocalEmail
        exists(email_id) -> bool
        read_raw(path) -> bytes
        read_message(path) -> dict
        list_messages(...) -> Iterator[LocalEmail]
    """

    def __init__(self, save_dir: Path | str) -> None:
        self.save_dir = Path(save_dir)

    # 集合样式接口 -------------------------------------------------
    def __iter__(self) -> Iterator[LocalEmail]:
        """迭代 storage 中的 LocalEmail，按最新优先。"""
        for path in self._iter_eml_paths():
            yield LocalEmail(path)

    def __len__(self) -> int:
        """返回存储中 .eml 文件数量。"""
        return sum(1 for _ in self._iter_eml_paths())

    @overload
    def __contains__(self, email_id: str) -> bool: ...

    @overload
    def __contains__(self, email_id: object) -> bool: ...

    def __contains__(self, email_id: object) -> bool:
        """支持 "email_id in storage" 用法。

        如果传入的是 str，则判断是否存在以该前缀保存的文件；否则返回 False。
        """
        if isinstance(email_id, str):
            return self.exists(email_id)
        return False

    # 便捷访问器 ----------------------------------------------------
    def get_all(self) -> List[LocalEmail]:
        """返回所有已保存的 LocalEmail 实例（最新优先）。"""
        return [LocalEmail(p) for p in self._iter_eml_paths()]

    def find_by_id(self, email_id: str) -> List[LocalEmail]:
        """按文件名前缀查找并返回匹配的 LocalEmail 列表（最新优先）。"""
        matches: List[LocalEmail] = []
        for p in self._iter_eml_paths():
            if p.name.startswith(f"{email_id}_"):
                matches.append(LocalEmail(p))
        return matches

    def save(self, raw_email_bytes: bytes, email_id: str) -> LocalEmail:
        """保存原始邮件字节并返回对应的 LocalEmail 实例。

        Args:
            raw_email_bytes: 邮件原始 bytes。
            email_id: 用于文件名前缀的 id。

        Returns:
            LocalEmail: 新保存文件对应的实例。
        """
        local = LocalEmail.create(self.save_dir, raw_email_bytes, email_id)
        logger.info("✅ 邮件 {} 已保存到 {}", email_id, local.path)
        return local

    def exists(self, email_id: str) -> bool:
        """判断是否存在以 email_id_ 为前缀的保存文件。"""
        pattern = f'{email_id}_*.eml'
        return any(self.save_dir.glob(pattern))

    # ---------------------- 读取/解析 辅助 ----------------------
    def _iter_eml_paths(self) -> Iterable[Path]:
        """按最新优先顺序生成保存目录下的 .eml 文件路径。"""
        if not self.save_dir.exists():
            return iter(())
        paths = sorted(self.save_dir.glob('*.eml'), reverse=True)
        return iter(paths)

    @overload
    def read_raw(self, path: LocalEmail) -> bytes: ...

    @overload
    def read_raw(self, path: Path) -> bytes: ...

    def read_raw(self, path: LocalEmail | Path) -> bytes:
        """返回给定 .eml 路径的原始字节。支持 Path 或 LocalEmail。

        Returns:
            bytes: 文件原始字节。
        """
        if isinstance(path, LocalEmail):
            return path.read_raw()
        path = Path(path)
        with path.open('rb') as f:
            return f.read()

    @overload
    def read_message(self, path: LocalEmail) -> Dict[str, Any]: ...

    @overload
    def read_message(self, path: Path) -> Dict[str, Any]: ...

    def read_message(self, path: LocalEmail | Path) -> Dict[str, Any]:
        """解析并返回给定 .eml 的 eml_parser 输出字典。

        Returns:
            Dict[str, Any]: eml_parser 返回的解析结构。
        """
        if isinstance(path, LocalEmail):
            return path.read_message()
        raw = self.read_raw(path)
        return decode_email_bytes(raw)

    def _subject_matches(self, subject: Optional[str], keyword: str, case_sensitive: bool) -> bool:
        if subject is None:
            return False
        if not case_sensitive:
            subject = subject.lower()
            keyword = keyword.lower()
        return keyword in subject

    def list_messages(self,
                      subject_keyword: Optional[str] = None,
                      email_id: Optional[str] = None,
                      case_sensitive: bool = False,
                      max_results: Optional[int] = None) -> Iterator[LocalEmail]:
        """逐项生成符合过滤条件的 `LocalEmail` 实例（最新优先）。

        Args:
            subject_keyword: 若提供，则仅返回 Subject 包含该子串的邮件（内部会解析消息用于过滤）。
            email_id: 若提供，则仅考虑文件名以 "{email_id}_" 开头的文件。
            case_sensitive: 是否对主题匹配区分大小写。
            max_results: 可选的结果上限。

        Yields:
            LocalEmail: 匹配的本地邮件实例（按最新优先）。
        """
        count = 0
        for path in self._iter_eml_paths():
            if email_id is not None and not path.name.startswith(f'{email_id}_'):
                continue

            try:
                local = LocalEmail(path)
                msg = local.read_message()
            except Exception:
                continue

            msg_map = as_mapping(msg) or {}

            if subject_keyword:
                header = msg_map.get('header', {})
                subject = header.get('subject') or header.get('Subject')
                if isinstance(subject, list) and subject:
                    subject = subject[0]
                if not self._subject_matches(subject, subject_keyword, case_sensitive):
                    continue

            yield local
            count += 1
            if max_results is not None and count >= max_results:
                break
