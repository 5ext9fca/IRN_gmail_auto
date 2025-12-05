"""从本地保存的 .eml 文件中提取附件的工具（Google 风格 docstring）。

该模块使用 `EmailStorage` 定位满足条件的本地邮件，然后提取附件并将其保存到输出目录。
"""
from __future__ import annotations

from loguru import logger
import sys
import re
from email_parser import ATT_PARSER, decode_field
from pathlib import Path
from typing import Optional
from file_utils import resolve_target_path, first_str, as_mapping

import click

from storage import EmailStorage


def _decode_filename(raw_name: Optional[str]) -> Optional[str]:
    """将可能为 RFC2047 编码的文件名解码为 Unicode 字符串。

    Args:
        raw_name: 原始头部字段值（可能被编码或为 None）。

    Returns:
        解码后的文件名字符串；输入为空时返回 None。
    """
    if not raw_name:
        return None
    return decode_field(str(raw_name))


def _sanitize_filename(name: str, max_len: int = 200) -> str:
    """清理字符串以作为安全的文件名使用。

    移除路径分隔符与控制字符，合并空白并裁剪长度。
    """
    name = re.sub(r'[\\/\0]', '_', name)
    name = re.sub(r'[\x00-\x1f\x7f]', '', name)
    name = re.sub(r'\s+', ' ', name).strip()
    if len(name) > max_len:
        name = name[:max_len]
    return name or 'attachment'


class AttachmentExtractor:
    """从本地保存的 .eml 文件中提取并保存附件的工具类。

    Args:
        storage_dir: 存放 .eml 文件的目录路径。
        output_dir: 附件输出根目录；按扩展名创建子目录。
        verbose: 是否启用 DEBUG 日志级别。
        if_exists: 目标已存在时的策略（'skip'|'overwrite'|'add-suffix'）。
    """

    def __init__(self, storage_dir: Path | str = 'gmails', output_dir: Path | str = './attachments', verbose: bool = False, if_exists: str = 'skip') -> None:
        self.storage = EmailStorage(storage_dir)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.if_exists = if_exists
        logger.remove()
        logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format="{level}: {message}")

    def _save_bytes(self, data: bytes, path: Path, if_exists: Optional[str] = None) -> Optional[Path]:
        """将原始字节写入按扩展名分组的子目录。

        Args:
            data: 要写入的文件字节。
            path: 希望写入的 Path（取其文件名部分用于子目录）。
            if_exists: 可选的本次调用覆盖策略。

        Returns:
            成功写入时返回写入的 Path；当策略为 'skip' 且目标存在时返回 None。
        """
        ext = path.suffix.lower().lstrip('.')
        folder_name = ext if ext else 'no_ext'
        target_dir = Path(self.output_dir) / folder_name
        target_dir.mkdir(parents=True, exist_ok=True)

        out_path = target_dir / path.name
        strategy = if_exists if if_exists is not None else getattr(self, 'if_exists', 'skip')
        out_path = resolve_target_path(out_path, if_exists=strategy)
        if out_path is None:
            logger.info("目标文件已存在且策略为 skip，跳过保存: %s", target_dir / path.name)
            return None
        with out_path.open('wb') as f:
            f.write(data)
        logger.info("已保存附件: %s", out_path)
        return out_path

    def extract_for_subject(self,
                            subject_keyword: str,
                            email_id: Optional[str] = None,
                            case_sensitive: bool = False,
                            max_results: Optional[int] = None,
                            overwrite: bool = False) -> int:
        """找到 Subject 包含关键字的邮件并提取其附件。

        Args:
            subject_keyword: 在 Subject 中搜索的子串。
            email_id: 可选的文件名前缀以进一步限制搜索范围。
            case_sensitive: 是否区分大小写匹配主题。
            max_results: 最多处理的消息数（可选）。
            overwrite: 已弃用的逐次覆盖标志；请使用实例级的 `if_exists`。

        Returns:
            int: 成功保存的附件数量。
        """
        saved_count = 0
        entries = self.storage.list_messages(subject_keyword=subject_keyword,
                                             email_id=email_id,
                                             case_sensitive=case_sensitive,
                                             max_results=max_results)
        logger.info("找到匹配的邮件数量: {}", "unknown - streaming")

        for local_email in entries:
            try:
                parsed = local_email.read_message()
            except Exception:
                logger.exception("解析邮件失败，跳过: {}", local_email.path)
                continue
            logger.debug("处理邮件: {}", local_email.path)
            header = as_mapping(parsed).get('header', {}) if as_mapping(parsed) is not None else {}
            subject = header.get('subject') or ''
            if isinstance(subject, list) and subject:
                subject = subject[0]
            subject = first_str(subject)
            msg_id = header.get('message-id') or local_email.stem

            try:
                raw = local_email.read_raw()
                parsed_with_raw = ATT_PARSER.decode_email_bytes(raw)
            except Exception:
                logger.exception("无法解析附件数据: {}", local_email.path)
                continue

            attachments = parsed_with_raw.get('attachment') or []
            for attach in attachments:
                try:
                    for fid, meta in attach.items():
                        filename = meta.get('filename')
                        if filename:
                            filename = _decode_filename(filename)
                        else:
                            ctype = meta.get('mime_type_short') or ''
                            ext = f".{ctype.split('/')[-1]}" if ctype else ''
                            filename = f"{subject or msg_id}-{fid}{ext}"

                        filename = _sanitize_filename(filename)
                        out_path = Path(self.output_dir) / filename

                        raw_b64 = meta.get('raw')
                        if raw_b64 is None:
                            logger.warning("没有原始附件数据（需要 include_attachment_data=True）: {}", local_email.path)
                            continue

                        import base64

                        try:
                            payload = base64.b64decode(raw_b64)
                        except Exception:
                            logger.exception("解码附件数据失败: {}", local_email.path)
                            continue

                        saved = self._save_bytes(payload, out_path, if_exists=('overwrite' if overwrite else None))
                        if saved is not None:
                            saved_count += 1
                except Exception as exc:
                    logger.exception("从 {} 提取附件失败: {}", local_email.path, exc)
                    continue

        logger.info("提取完成 — 已保存附件数量: {}", saved_count)
        return saved_count


@click.command()
@click.option('--storage-dir', default='gmails', show_default=True, help='存放 .eml 文件的目录（默认: gmails）')
@click.option('--output-dir', default='./attachments', show_default=True, help='保存提取附件的目录（默认: ./attachments）')
@click.option('--subject', required=True, help='在 Subject 头中搜索的关键字')
@click.option('--email-id', default=None, help='可选的 email_id 文件名前缀以限定文件')
@click.option('--case-sensitive', is_flag=True, default=False, help='对 Subject 匹配区分大小写')
@click.option('--max-results', type=int, default=None, help='处理的最大消息数')
@click.option('--if-exists', 'if_exists', type=click.Choice(['skip', 'overwrite', 'add-suffix']), default='skip', show_default=True, help='当目标文件已存在时的策略：skip（跳过）、overwrite（覆盖）、add-suffix（创建 name-N.ext）')
@click.option('--verbose', is_flag=True, default=False, help='启用详细日志')
def cli(storage_dir: str, output_dir: str, subject: str, email_id: Optional[str], case_sensitive: bool,
        max_results: Optional[int], if_exists: str, verbose: bool) -> None:
    """Click 命令行入口：从存储中提取附件。"""
    extractor = AttachmentExtractor(storage_dir=storage_dir, output_dir=output_dir, verbose=verbose, if_exists=if_exists)
    try:
        count = extractor.extract_for_subject(subject_keyword=subject,
                                              email_id=email_id,
                                              case_sensitive=case_sensitive,
                                              max_results=max_results,
                                              overwrite=False)
        print(f"已保存 {count} 个附件 到 {Path(output_dir).resolve()}")
        raise SystemExit(0)
    except Exception as e:
        logger.exception("提取过程中发生致命错误: {}", e)
        raise SystemExit(2)


if __name__ == '__main__':
    cli()