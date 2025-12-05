"""Compress attachments directory files into per-file archives using 7-zip。

This module exposes a Click `cli` entrypoint that compresses each file under an
attachments root into a corresponding archive under a compressed root.
"""

import subprocess
from pathlib import Path
import shutil
from typing import List, Tuple
import click
import sys
from loguru import logger
from file_utils import resolve_target_path

# keep existing module-level logger usage via loguru

def _find_7z(override: str | None) -> str:
    """Find a 7z executable on the system or return the provided override。

    Args:
        override: Optional path or name of 7z executable.

    Returns:
        str: Path to the 7z executable.

    Raises:
        RuntimeError: If no 7z executable can be found.
    """
    if override:
        if Path(override).exists():
            return override
        # 尝试在 PATH 中查找指定名称
        found = shutil.which(override)
        if found:
            return found
        raise RuntimeError(f"未能找到指定的 7z 可执行文件: {override}")
    # 默认查找常见可执行名
    for name in ("7z", "7z.exe", "7za", "7zr"):
        path = shutil.which(name)
        if path:
            return path
    raise RuntimeError("未在系统 PATH 中找到 7-zip 可执行文件，请通过 --7z-path 指定其路径（例如 C:\\Program Files\\7-Zip\\7z.exe）")

def _build_7z_command(seven_zip: str, archive_path: Path, src_file: Path, fmt: str, password: str | None, extra_params: List[str]) -> List[str]:
    """构造 7z 命令列表。"""
    cmd = [seven_zip, "a", f"-t{fmt}", str(archive_path), str(src_file)]
    # 添加额外参数（例如 -mx=9）
    for p in extra_params:
        if p:
            cmd.append(p)
    if password:
        # -p<pass>，并加上 -mhe=on 加密文件名头（用户期望密码功能）
        cmd.append(f"-p{password}")
        # 如果用户没有指定 -mhe 就自动添加以保护文件名
        if not any(p.lower().startswith("-mhe") for p in extra_params):
            cmd.append("-mhe=on")
    return cmd

def _compress_one(seven_zip: str, src_file: Path, archive_path: Path, fmt: str, password: str | None, extra_params: List[str], timeout: int = 300) -> Tuple[bool, str]:
    """对单个文件执行压缩，返回 (成功, 错误信息或空字符串)。"""
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = _build_7z_command(seven_zip, archive_path, src_file, fmt, password, extra_params)
    try:
        completed = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
        if completed.returncode == 0:
            logger.debug("压缩成功: %s -> %s", src_file, archive_path)
            return True, ""
        else:
            stderr = completed.stderr.decode(errors="ignore") or completed.stdout.decode(errors="ignore")
            logger.warning("压缩失败（返回码 %s）: %s -> %s；输出：%s", completed.returncode, src_file, archive_path, stderr)
            return False, stderr
    except Exception as e:
        logger.exception("执行 7z 过程中发生异常")
        return False, str(e)

@click.command()
@click.option("--attachments-dir", "-a", default="attachments", show_default=True, help="待压缩的附件根目录（递归）")
@click.option("--compressed-dir", "-c", default="compressed", show_default=True, help="输出压缩文件的根目录（将与 attachments 保持相对目录结构）")
@click.option("--format", "-t", "fmt", default="7z", show_default=True, help="压缩格式（传给 7z 的 -t 参数，默认 7z）")
@click.option("--password", "-p", default=None, help="压缩密码（可选），提供后会对文件名进行加密（添加 -mhe=on）")
@click.option("--param", "params", multiple=True, help="传递给 7z 的额外参数，可多次指定，例如 --param -mx=9")
@click.option("--7z-path", "seven_path", default=None, help="7z 可执行文件路径或名称（可选，默认从 PATH 查找）")
@click.option("--dry-run", is_flag=True, default=False, help="仅打印将要执行的操作，不实际调用 7z")
@click.option("--if-exists", "if_exists", type=click.Choice(["skip", "overwrite", "add-suffix"]), default="skip", show_default=True, help="目标文件已存在时的策略：skip（跳过）、overwrite（覆盖）或 add-suffix（创建 name-N.ext）")
@click.option("--verbose", is_flag=True, default=False, help="启用详细日志输出")
def cli(attachments_dir: str, compressed_dir: str, fmt: str, password: str | None, params: Tuple[str, ...], seven_path: str | None, dry_run: bool, if_exists: str, verbose: bool) -> None:
    """将 attachments 目录下的每个文件分别压缩到 compressed 目录的对应位置（默认 .7z），支持密码与自定义 7z 参数。

    if_exists 选项控制当目标归档已存在时的行为：
      - skip：跳过该文件（默认）
      - overwrite：删除已有归档并创建新归档
      - add-suffix：在文件名后添加 -N 直到得到唯一名称
    优先级：此单一选项决定存在时行为（无其他并列优先级）。
    """
    # configure loguru logger according to verbose flag
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format="{level}: {message}")
    try:
        seven_zip = _find_7z(seven_path)
    except RuntimeError as e:
        click.echo(f"错误：{e}")
        raise SystemExit(2)

    att_root = Path(attachments_dir)
    if not att_root.exists() or not att_root.is_dir():
        click.echo(f"错误：attachments 目录不存在或不是目录：{att_root}")
        raise SystemExit(2)
    comp_root = Path(compressed_dir)
    total = 0
    success = 0
    failures: List[Tuple[Path, str]] = []
    skipped = 0

    extra_params: List[str] = list(params)

    # 遍历所有文件（跳过目录）
    for file_path in sorted(att_root.rglob("*")):
        if not file_path.is_file():
            continue
        total += 1
        rel = file_path.relative_to(att_root)
        # 构造目标归档路径：compressed/<rel.parent>/<源文件名去掉原扩展名>.<fmt>
        # 只去掉最后一个扩展名段（例如 "a.b.txt" -> "a.b"；没有扩展名则保持原名)
        base_name = rel.name.rsplit('.', 1)[0] if '.' in rel.name else rel.name
        archive_name = f"{base_name}.{fmt.lstrip('.')}"
        target_archive = comp_root / rel.parent / archive_name

        # 每个文件开始处理时记录日志
        logger.info("开始处理文件: %s -> %s", file_path, target_archive)

        # 使用共享 helper 解析最终目标路径（根据 if_exists 策略）
        resolved = resolve_target_path(target_archive, if_exists=if_exists, overwrite=False)
        if resolved is None:
            logger.info("目标压缩文件已存在且策略为 skip，跳过压缩: {}", target_archive)
            skipped += 1
            continue
        target_archive = resolved

        if dry_run:
            click.echo(f"DRY RUN: {file_path} -> {target_archive}  参数: {extra_params} 密码: {'<已提供>' if password else '<无>'}")
            logger.info("DRY RUN（仅打印，不执行）: {}", file_path)
            continue

        ok, err = _compress_one(seven_zip, file_path, target_archive, fmt.lstrip('.'), password, extra_params)
        if ok:
            success += 1
            logger.info("压缩成功: {}", target_archive)
        else:
            failures.append((file_path, err))
            snippet = (err or "").strip().splitlines()[0] if err else "无详细信息"
            logger.error("压缩失败: {}；原因: {}", file_path, snippet)

    click.echo(f"已处理文件总数: {total}，成功: {success}，跳过: {skipped}，失败: {len(failures)}")
    if failures:
        click.echo("失败清单（路径 -> 错误摘要）:")
        for p, e in failures:
            snippet = (e or "").strip().splitlines()[0] if e else "无详细信息"
            click.echo(f" - {p} -> {snippet}")
    # 退出码：0 成功，否则 1
    raise SystemExit(0 if len(failures) == 0 else 1)

if __name__ == "__main__":
    cli()
