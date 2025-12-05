#!/usr/bin/env python3
"""qq_upload.py

将本地文件发送到 QQ 群（通过 OneBot / go-cqhttp HTTP API）。

此模块在内部使用 `requests` 并提供 CLI (Click) 接口。
"""

from __future__ import annotations

import mimetypes
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, TypedDict, cast

import requests
import click
from loguru import logger
from file_utils import as_mapping


# ---------------- HTTP helpers (requests-only) ----------------

def _build_headers(token: Optional[str]) -> Dict[str, str]:
    """构造 OneBot 请求的 HTTP 头。

    Args:
        token: 可选的 access token；提供时会添加 Authorization 头。

    Returns:
        Dict[str, str]: HTTP 头字典。
    """
    hdr: Dict[str, str] = {"Accept": "application/json"}
    if token:
        hdr["Authorization"] = f"Bearer {token}"
    return hdr


def http_get(api_url: str, path: str, token: Optional[str], timeout: float) -> Tuple[int, Any]:
    """发送 GET 请求并返回 (status_code, 解析后的响应或原始文本)。

    Args:
        api_url: OneBot 基础 URL。
        path: 接口路径（会拼接到 api_url）。
        token: 可选 access token。
        timeout: 超时秒数。

    Returns:
        Tuple[int, Any]: (status_code, body)，body 为解析的 JSON 或原始文本。
    """
    url = api_url.rstrip("/") + path
    logger.debug("HTTP GET %s", url)
    params = {"access_token": token} if token else None
    r = requests.get(url, params=params, headers=_build_headers(token), timeout=timeout)
    return r.status_code, _safe_json(r)


def http_post_json(api_url: str, path: str, payload: Any, token: Optional[str], timeout: float) -> Tuple[int, Any]:
    """发送 JSON POST 并返回 (status_code, 解析后的响应或原始文本)。

    Args:
        api_url: OneBot 基础 URL。
        path: 接口路径。
        payload: 可 JSON 序列化的负载。
        token: 可选 access token。
        timeout: 超时秒数。

    Returns:
        Tuple[int, Any]: (status_code, 解析后的 JSON 或文本)。
    """
    url = api_url.rstrip("/") + path
    logger.debug("HTTP POST JSON %s -> %s", url, payload)
    headers = _build_headers(token)
    r = requests.post(url, params={"access_token": token} if token else None, headers={**headers, "Content-Type": "application/json"}, json=payload, timeout=timeout)
    return r.status_code, _safe_json(r)


def http_post_multipart(api_url: str, path: str, fields: Dict[str, str], file_field: str, file_path: Path, token: Optional[str], timeout: float) -> Tuple[int, Any]:
    """发送 multipart/form-data（包含单文件）并返回 (status_code, 解析后的响应或原始文本)。

    Args:
        api_url: OneBot 基础 URL。
        path: 接口路径。
        fields: 额外表单字段映射。
        file_field: 文件表单字段名。
        file_path: 要上传的本地文件路径。
        token: 可选 access token。
        timeout: 超时秒数。

    Returns:
        Tuple[int, Any]: (status_code, 解析后的响应或文本)。
    """
    url = api_url.rstrip("/") + path
    logger.debug("HTTP POST multipart %s (file=%s)", url, file_path)
    headers = _build_headers(token)
    data = fields
    ctype = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    with open(file_path, "rb") as fh:
        files = {file_field: (file_path.name, fh, ctype)}
        r = requests.post(url, params={"access_token": token} if token else None, headers=headers, data=data, files=files, timeout=timeout)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text


def _safe_json(resp: "requests.Response") -> Any:
    """尝试解析 Response 为 JSON，失败时返回原始文本。

    Args:
        resp: requests.Response 实例。

    Returns:
        Any: 成功时返回解析的 JSON，失败时返回文本。
    """
    try:
        return resp.json()
    except Exception:
        return resp.text


# ---------------- OneBot 交互 ----------------

class OneBotEnvelope(TypedDict, total=False):
    retcode: int
    data: Any


def get_group_list(api_url: str, token: Optional[str], timeout: float) -> List[Dict[str, Any]]:
    """从 OneBot API 获取群组列表。

    Args:
        api_url: OneBot 基础 URL。
        token: 可选 access token。
        timeout: 超时秒数。

    Returns:
        List[Dict[str, Any]]: 群组信息列表。

    Raises:
        RuntimeError: 当返回码非 200 或响应格式意外时。
    """
    status, data = http_get(api_url, "/get_group_list", token, timeout)
    if status != 200:
        raise RuntimeError(f"GET /get_group_list returned status {status}: {data}")
    m = as_mapping(data)
    if m and m.get("retcode") == 0 and isinstance(m.get("data"), list):
        return cast(List[Dict[str, Any]], m["data"])
    if isinstance(data, list):
        return cast(List[Dict[str, Any]], data)
    raise RuntimeError(f"Unexpected response from /get_group_list: {data}")


def resolve_group(api_url: str, token: Optional[str], timeout: float, group_name: Optional[str], group_id: Optional[int]) -> int:
    """解析 group name 或 group id 为数值型 group id。

    Args:
        api_url: OneBot 基础 URL。
        token: 可选 access token。
        timeout: 超时秒数。
        group_name: 可选的群名，用于解析。
        group_id: 可选的显式群 id，若提供直接返回。

    Returns:
        int: 解析得到的数值群 id。

    Raises:
        RuntimeError: 无法解析或解析结果歧义时抛出。
    """
    if group_id is not None:
        return group_id
    if not group_name:
        groups = get_group_list(api_url, token, timeout)
        raise RuntimeError("No --group or --group-id provided. Available groups: " + ", ".join(g.get("group_name", str(g.get("group_id"))) for g in groups[:50]))
    groups = get_group_list(api_url, token, timeout)
    matches = [g for g in groups if (g.get("group_name") or "").lower() == group_name.lower()]
    if not matches:
        matches = [g for g in groups if group_name.lower() in (g.get("group_name") or "").lower()]
    if not matches:
        raise RuntimeError(f"Couldn't find group matching '{group_name}'. Total groups: {len(groups)}")
    if len(matches) > 1:
        names = ", ".join(f"{g.get('group_name')}({g.get('group_id')})" for g in matches)
        raise RuntimeError(f"Ambiguous group name '{group_name}', matches: {names}; please use --group-id")
    return int(matches[0]["group_id"])


def send_group_msg(api_url: str, token: Optional[str], timeout: float, group_id: int, message: str) -> Any:
    """通过 OneBot 的 send_group_msg 接口发送文本消息到群组。

    Args:
        api_url: OneBot 基础 URL。
        token: 可选 access token。
        timeout: 超时秒数。
        group_id: 数值群 id。
        message: 要发送的消息内容（可包含 CQ 码）。

    Returns:
        Any: 解析后的响应体。

    Raises:
        RuntimeError: 当返回码非 200 或 API 返回错误时抛出。
    """
    payload = {"group_id": group_id, "message": message}
    status, data = http_post_json(api_url, "/send_group_msg", payload, token, timeout)
    if status != 200:
        m = as_mapping(data)
        if not (m and m.get("retcode") == 0):
            raise RuntimeError(f"send_group_msg failed: status={status} data={data}")
    return data


def try_upload_group_file(api_url: str, token: Optional[str], timeout: float, group_id: int, file_path: Path) -> Tuple[bool, Any]:
    """尝试通过 upload_group_file 接口上传文件到群组。

    Args:
        api_url: OneBot 基础 URL。
        token: 可选 access token。
        timeout: 超时秒数。
        group_id: 数值群 id。
        file_path: 本地待上传文件路径。

    Returns:
        Tuple[bool, Any]: (ok, response)。当上传成功且 API retcode==0 时 ok 为 True。
    """
    try:
        status, data = http_post_multipart(api_url, "/upload_group_file", {"group_id": str(group_id)}, "file", file_path, token, timeout)
        m = as_mapping(data)
        if status == 200 and m and m.get("retcode") == 0:
            return True, data
        return False, {"status": status, "data": data}
    except Exception as e:
        logger.debug("upload_group_file exception: %s", e)
        return False, {"error": str(e)}


# ---------------- CLI (click) ----------------

@click.command()
@click.option("--api-url", required=True, help="Base OneBot HTTP URL, e.g. http://127.0.0.1:5700")
@click.option("--group", help="Group name to resolve (case-insensitive)")
@click.option("--group-id", type=int, help="Numeric group id (skip discovery)")
@click.option("--file", "files", type=click.Path(exists=True, dir_okay=False, readable=True), multiple=True, required=True, help="Path to file to send (can be provided multiple times)")
@click.option("--timeout", type=float, default=10.0, show_default=True, help="HTTP timeout seconds (default: 10)")
@click.option("--dry-run", is_flag=True, help="Show actions but don't call API")
@click.option("--verbose", is_flag=True, help="Verbose logging")
@click.option("--token", help="Access token (if your OneBot instance requires it). Sent as Authorization header and access_token param")
@click.option("--use-upload", is_flag=True, help="Prefer upload endpoint (/upload_group_file) if available")
def cli(api_url: str, group: Optional[str], group_id: Optional[int], files: Tuple[str, ...], timeout: float, dry_run: bool, verbose: bool, token: Optional[str], use_upload: bool) -> None:
    """Upload local files to a QQ group via OneBot/go-cqhttp HTTP API."""
    # 配置 loguru
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format="{level}: {message}")

    # 确保参数互斥
    if group and group_id:
        raise click.UsageError("请提供 --group 或 --group-id 中的一个，不要同时提供")

    # 解析群 id
    try:
        gid = resolve_group(api_url, token, timeout, group, group_id)
    except Exception as e:
        raise click.ClickException(f"群组解析失败: {e}")

    logger.info("已解析群组 id: %s", gid)

    for f in files:
        p = Path(f)
        file_uri = p.resolve().as_uri()
        if dry_run:
            click.echo(f"模拟运行 -> 将发送到群 {gid}: {p} ，URI: {file_uri}")
            continue

        sent = False
        if use_upload:
            ok, resp = try_upload_group_file(api_url, token, timeout, gid, p)
            if ok:
                data = resp.get("data", {}) if isinstance(resp, dict) else {}
                uploaded_identifier = data.get("file") or data.get("file_id") or data.get("name") or data.get("url")
                if uploaded_identifier:
                    try:
                        msg = f"[CQ:file,file={uploaded_identifier}]"
                        send_group_msg(api_url, token, timeout, gid, msg)
                        logger.info("已发送已上传文件 %s 到群 %s", p, gid)
                        sent = True
                    except Exception as e:
                        logger.warning("发送已上传文件引用失败: %s", e)
                else:
                    logger.debug("上传成功但未返回可用标识符: %s", resp)
            else:
                logger.info("upload_group_file 不可用或失败 (%s)；将尝试以本地文件引用发送，详情=%s", p, resp)

        if not sent:
            msg = f"[CQ:file,file={file_uri}]"
            try:
                send_group_msg(api_url, token, timeout, gid, msg)
                logger.info("已发送文件引用 %s 到群 %s", p, gid)
                sent = True
            except Exception as e:
                raise click.ClickException(f"发送文件 {p} 到群 {gid} 失败: {e}")

        time.sleep(0.3)

    logger.info("全部完成")


if __name__ == "__main__":
    cli()
