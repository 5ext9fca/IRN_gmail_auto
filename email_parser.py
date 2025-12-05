"""共享的 EML 解析器封装（Google 风格 docstring）。

提供模块级单例解析器与便捷解码函数。
"""
from eml_parser import EmlParser
from eml_parser import decode as eml_decode
from typing import Any, Dict, Optional, Union

# 共享的解析器实例
EML_PARSER: EmlParser = EmlParser()
ATT_PARSER: EmlParser = EmlParser(include_attachment_data=True)


def decode_field(value: Optional[Union[bytes, str, object]]) -> str:
    """Decode an RFC2047 header-like field into a unicode string.

    Args:
        value: bytes/str/None/other. Falsy values return ''.

    Returns:
        str: Decoded header string.
    """
    if not value:
        return ''
    if isinstance(value, (bytes, bytearray)):
        try:
            text = value.decode('utf-8', errors='ignore')
        except UnicodeDecodeError:
            text = str(value)
    else:
        text = str(value)

    return eml_decode.decode_field(text)


def decode_email_bytes(raw: bytes, include_attachment_data: bool = False) -> Dict[str, Any]:
    """Parse raw eml bytes and return eml_parser output dict.

    Args:
        raw: Raw .eml bytes.
        include_attachment_data: When True, use ATT_PARSER which includes base64-encoded attachment data.

    Returns:
        Dict[str, Any]: eml_parser 返回的解析结果。
    """
    parser = ATT_PARSER if include_attachment_data else EML_PARSER
    return parser.decode_email_bytes(raw)
