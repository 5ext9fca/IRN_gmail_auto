import sys
from pathlib import Path

# 将项目根目录加入 sys.path，确保测试能导入应用模块
project_root = Path(__file__).resolve().parents[1]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from email_parser import decode_email_bytes, decode_field


def test_decode_email_and_field():
    gmails = Path('gmails')
    files = sorted(gmails.glob('*.eml'))
    assert files, "测试时在 gmails/ 中未找到任何 .eml 文件"
    raw = files[0].read_bytes()
    parsed = decode_email_bytes(raw)
    assert isinstance(parsed, dict)
    header = parsed.get('header', {})
    assert isinstance(header, dict)
    subject = header.get('subject') or header.get('Subject') or ''
    s = decode_field(subject)
    assert isinstance(s, str)
