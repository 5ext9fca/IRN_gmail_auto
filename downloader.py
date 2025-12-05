import imaplib
import itertools
import sys
from email_parser import decode_field, decode_email_bytes

import click
from tqdm import tqdm
from loguru import logger

from config import Config
from storage import EmailStorage
from typing import List, Optional, Tuple
from file_utils import first_str, as_mapping


class GmailIMAPClient:
    """一个轻量的上下文管理器包装，基于 imaplib.IMAP4_SSL。

    提供connect, select, search and fetch 等 helper method，供 `GmailDownloader` 使用。
    """
    def __init__(self, config: Config) -> None:
        self.config = config
        self.mail = None

    def __enter__(self) -> "GmailIMAPClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def connect(self) -> None:
        """建立 IMAP SSL 连接并使用 Config 登录。"""
        self.mail = imaplib.IMAP4_SSL(self.config.server, self.config.port)
        self.mail.login(self.config.email_address, self.config.auth_code)

    def select(self, mailbox: str = 'INBOX') -> None:
        """选择要操作的邮箱文件夹（例如 INBOX）。"""
        assert self.mail is not None, "IMAP 连接未初始化"
        self.mail.select(mailbox)

    def search(self, criteria: str = 'ALL') -> List[bytes]:
        """按照 IMAP 条件搜索当前已选的文件夹并返回 message id 列表（bytes）。"""
        assert self.mail is not None, "IMAP 连接未初始化"
        status, data = self.mail.search(None, criteria)
        if status != 'OK':
            return []
        return data[0].split()

    def fetch_raw(self, email_id: bytes) -> Optional[bytes]:
        """获取指定邮件 id 的完整原始字节；失败时返回 None。"""
        assert self.mail is not None, "IMAP 连接未初始化"
        status, msg_data = self.mail.fetch(email_id, '(BODY.PEEK[])')
        if status != 'OK':
            return None
        return msg_data[0][1]  # type: ignore

    def fetch_headers(self, email_id: bytes, fields: Tuple[str, ...] = ("SUBJECT", "FROM")) -> Optional[bytes]:
        """仅抓取指定的头字段（原始字节），用于轻量过滤。"""
        assert self.mail is not None, "IMAP 连接未初始化"
        field_str = ' '.join(fields)
        status, msg_data = self.mail.fetch(email_id, f'(BODY.PEEK[HEADER.FIELDS ({field_str})])')
        if status != 'OK':
            return None
        return msg_data[0][1]  # type: ignore

    def mark_seen(self, email_id_str: str) -> None:
        """在服务器上将指定消息标记为已读。"""
        assert self.mail is not None, "IMAP 连接未初始化"
        self.mail.store(email_id_str, '+FLAGS', '\\Seen')

    def close(self) -> None:
        """关闭并注销 IMAP 连接（若已打开）。"""
        if self.mail:
            try:
                if self.mail.state == 'SELECTED':
                    self.mail.close()
            finally:
                self.mail.logout()


def decode_mail_header(header_bytes_or_str: Optional[object]) -> str:
    """将 header-like 值解码为 Unicode 字符串（用于日志/展示）。

    接受 bytes/str/None 并返回安全的字符串。
    """
    # 使用共享的 decode_field helper 解码 RFC2047 编码
    if not header_bytes_or_str:
        return ''
    if isinstance(header_bytes_or_str, (bytes, bytearray)):
        try:
            header_text = header_bytes_or_str.decode('utf-8', errors='ignore')
        except Exception:
            header_text = str(header_bytes_or_str)
    else:
        header_text = str(header_bytes_or_str)
    return decode_field(header_text)


class GmailDownloader:
    """高层下载器，使用 GmailIMAPClient 与 EmailStorage 下载邮件。

    Typical usage:
        cfg = Config.from_env()
        with GmailIMAPClient(cfg) as client:
            downloader = GmailDownloader(client, storage)
            downloader.run(...)
    """
    def __init__(self, client: GmailIMAPClient, storage: EmailStorage) -> None:
        self.client = client
        self.storage = storage

    def run(self, criteria: str = 'ALL', newest_first: bool = True, unread_only: bool = False, mark_read: bool = False, keywords: Optional[List[str]] = None, limit_n: Optional[int] = None) -> None:
        """下载匹配条件的邮件并保存到本地存储。

        参数与 CLI 标志一致。该方法会通过 tqdm 在控制台打印进度并记录统计日志。
        """
        logger.info('🚀 正在连接到 Gmail IMAP 服务器...')
        with self.client as c:
            logger.info('✅ 登录成功。')
            c.select('INBOX')
            logger.info('✅ 已选择 INBOX 文件夹。')
            email_ids = c.search('UNSEEN' if unread_only else criteria)
            total_emails = len(email_ids)
            if total_emails == 0:
                logger.info('🔍 找到 0 封邮件。')
                return
            logger.info(f'🔍 找到 {total_emails} 封邮件。开始下载...')
            iterable = reversed(email_ids) if newest_first else email_ids
            saved = 0
            skipped = 0
            filtered = 0
            effective_total = total_emails
            if limit_n is not None and limit_n > 0:
                effective_total = min(total_emails, limit_n)
            pbar = tqdm(total=effective_total, ncols=80)
            if limit_n is not None and limit_n > 0:
                iterable = itertools.islice(iterable, effective_total)
            try:
                for i, email_id in enumerate(iterable):
                    eid = email_id.decode()

                    # 按关键字过滤：抓取最小头并进行纯文本搜索
                    if keywords:
                        hdr = c.fetch_headers(email_id)
                        if hdr is None:
                            tqdm.write(f"❌ 无法获取头部 {eid}。")
                            pbar.update(1)
                            continue
                        header_text = hdr.decode('utf-8', errors='ignore')
                        if not any(k.lower() in header_text.lower() for k in keywords):
                            filtered += 1
                            tqdm.write(f"[{i + 1}/{total_emails}] 过滤未匹配: {eid}")
                            pbar.update(1)
                            continue

                    if self.storage.exists(eid):
                        skipped += 1
                        tqdm.write(f"[{i + 1}/{total_emails}] 跳过已存在: {eid}")
                        pbar.update(1)
                        continue

                    raw_email = c.fetch_raw(email_id)
                    if raw_email is None:
                        tqdm.write(f"❌ 无法获取邮件 {eid} 的数据。")
                        pbar.update(1)
                        continue

                    # 使用共享 helper 解析以稳健地提取 Subject
                    try:
                        parsed = decode_email_bytes(raw_email)
                        header = as_mapping(parsed).get('header', {}) if as_mapping(parsed) is not None else {}
                        # eml_parser stores decoded 'subject' under header (lowercase)
                        subject = header.get('subject') or ''
                        if isinstance(subject, list) and subject:
                            subject = subject[0]
                        subject = first_str(subject)
                    except Exception:
                        subject = ''

                    tqdm.write(f"[{i + 1}/{total_emails}] 正在处理 ID: {eid}, 主题: {subject[:50]}...")
                    self.storage.save(raw_email, eid)
                    if mark_read:
                        c.mark_seen(eid)
                    saved += 1
                    pbar.update(1)
            except KeyboardInterrupt:
                print('\n⏹️ 已中断，已下载的邮件下次将自动跳过。')
            finally:
                pbar.close()
                logger.info("")
                logger.info(f"📊 完成统计: 新下载 {saved}，跳过 {skipped}，过滤 {filtered}。")
        print('\n🎉 所有邮件处理完毕。')


@click.command()
@click.option('--criteria', default='ALL')
@click.option('--newest-first/--oldest-first', default=True)
@click.option('--unread-only/--all-mail', default=False)
@click.option('--mark-read', is_flag=True, default=False)
@click.option('--keyword', 'keywords', multiple=True)
@click.option('--limit', 'limit_n', type=int, default=None)
@click.option('--verbose', is_flag=True, default=False, help='Enable verbose log output')
def cli(criteria, newest_first, unread_only, mark_read, keywords, limit_n, verbose):
    """命令行入口（已从 main.py 移动）— 构造 Config/EmailStorage 并运行下载器."""
    if unread_only and not mark_read:
        mark_read = True
    # 根据 verbose 配置 loguru
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format="{level}: {message}")

    config = Config.from_env()
    storage = EmailStorage(config.save_dir)
    client = GmailIMAPClient(config)
    downloader = GmailDownloader(client, storage)
    try:
        downloader.run(criteria=criteria, newest_first=newest_first, unread_only=unread_only, mark_read=mark_read,
                       keywords=list(keywords), limit_n=limit_n)
    except imaplib.IMAP4.error as e:
        logger.error(f"❌ IMAP 错误: {e}")
        logger.error("请检查 邮箱地址 和 16位应用专用密码 是否正确，以及是否开启了两步验证和应用专用密码。")
    except Exception as e:
        logger.exception(f"❌ 发生未知错误: {e}")


if __name__ == '__main__':
    cli()
