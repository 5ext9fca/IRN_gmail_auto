"""IRN gmail auto — 集中式 CLI（Google 风格 docstring）。

提供子命令：download, extract, compress, qq-upload。
"""
from __future__ import annotations

import click
from typing import cast

# Import subcommand factories/cli functions
from downloader import cli as download_cli
from extractor import cli as extract_cli
from compressor import cli as compress_cli
from qq_upload import cli as qq_cli


@click.group()
def main() -> None:
    """Top-level CLI group.

    Subcommands:
        download: 从 Gmail 下载 .eml 到本地存储
        extract: 从本地 .eml 中提取附件
        compress: 压缩附件
        qq-upload: 通过 OneBot 将文件发送到 QQ 群
    """
    pass

# register subcommands with nicer names
main.add_command(cast(click.Command, download_cli), name="download")
main.add_command(cast(click.Command, extract_cli), name="extract")
main.add_command(cast(click.Command, compress_cli), name="compress")
main.add_command(cast(click.Command, qq_cli), name="qq-upload")

if __name__ == "__main__":
    main()
