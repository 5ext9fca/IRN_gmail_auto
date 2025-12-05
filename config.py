"""Gmail 下载器的配置与环境变量辅助（Google 风格 docstring）。

包含默认值和从环境变量构造 Config 的逻辑。
"""
import os
from dataclasses import dataclass
from pathlib import Path

# 非敏感默认值
DEFAULT_IMAP_SERVER = 'imap.gmail.com'
DEFAULT_IMAP_PORT = 993
DEFAULT_SAVE_DIR = 'gmails'


@dataclass
class Config:
    email_address: str
    auth_code: str
    save_dir: Path = Path(DEFAULT_SAVE_DIR)
    server: str = DEFAULT_IMAP_SERVER
    port: int = DEFAULT_IMAP_PORT

    @classmethod
    def from_env(cls):
        """Construct a Config from environment variables.

        Required environment variables:
            - GMAIL_EMAIL
            - GMAIL_APP_PASSWORD

        Optional environment variables:
            - GMAIL_SAVE_DIR
            - GMAIL_IMAP_SERVER
            - GMAIL_IMAP_PORT

        Returns:
            Config: constructed configuration object.

        Raises:
            RuntimeError: if required variables are missing.
        """
        email_address = os.getenv('GMAIL_EMAIL')
        auth_code = os.getenv('GMAIL_APP_PASSWORD')
        if not email_address or not auth_code:
            raise RuntimeError(
                "缺少必需的环境变量：请设置 GMAIL_EMAIL 和 GMAIL_APP_PASSWORD。\n"
                "示例（PowerShell）：$env:GMAIL_EMAIL='you@example.com'; $env:GMAIL_APP_PASSWORD='your-app-password'"
            )
        save_dir = os.getenv('GMAIL_SAVE_DIR', DEFAULT_SAVE_DIR)
        server = os.getenv('GMAIL_IMAP_SERVER', DEFAULT_IMAP_SERVER)
        port = int(os.getenv('GMAIL_IMAP_PORT', str(DEFAULT_IMAP_PORT)))
        return cls(email_address=email_address, auth_code=auth_code, save_dir=Path(save_dir), server=server, port=port)
