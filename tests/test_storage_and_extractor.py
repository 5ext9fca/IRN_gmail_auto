import sys
from pathlib import Path

# 将项目根目录加入 sys.path，确保测试能导入应用模块
project_root = Path(__file__).resolve().parents[1]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from storage import EmailStorage, LocalEmail
from extractor import AttachmentExtractor


def test_storage_read_message():
    store = EmailStorage('gmails')
    all_msgs = list(store.get_all())
    assert all_msgs, "gmails/ 中未发现已保存的邮件"
    local = all_msgs[0]
    parsed = local.read_message()
    assert isinstance(parsed, dict)
    header = parsed.get('header', {})
    assert isinstance(header, dict)


def test_extractor_runs(tmp_path):
    # 对最多 1 封邮件运行 extractor，并将输出写入临时目录
    extractor = AttachmentExtractor(storage_dir='gmails', output_dir=tmp_path, verbose=False, if_exists='skip')
    count = extractor.extract_for_subject(subject_keyword='')
    assert isinstance(count, int)
