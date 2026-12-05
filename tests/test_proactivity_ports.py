"""P1 端口：proactivity 的宿主能力可注入，不再硬绑 coworker。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gather_memory_uses_injected_search(tmp_path):
    from deskmate.proactivity import understanding as U

    hist = tmp_path / "history"
    hist.mkdir()
    (hist / "a.db").write_bytes(b"")  # 只要求文件存在；搜索是注入的
    calls = {}

    def fake(db_paths, query, limit):
        calls["args"] = (list(db_paths), query, limit)
        return [{"snippet": "记得的第一件事"}, {"snippet": "记得的第二件事"}]

    U.configure_history_search(fake)
    try:
        out = U._gather_memory(tmp_path, {"content": "碧蹄馆", "evidence": "风雪"})
    finally:
        U.configure_history_search(None)

    assert out == "- 记得的第一件事\n- 记得的第二件事"
    db_paths, query, limit = calls["args"]
    assert db_paths == [str(hist / "a.db")]
    assert query == "碧蹄馆 风雪"
    assert limit == U._MEMORY_TOP_N


def test_gather_memory_no_history_dir_is_empty(tmp_path):
    from deskmate.proactivity import understanding as U

    assert U._gather_memory(tmp_path, {"content": "x"}) == ""


def test_proactivity_modules_import_without_coworker():
    code = (
        "import sys\n"
        "import deskmate.proactivity.understanding, deskmate.proactivity.health_producers\n"
        "bad = sorted({m.split('.')[0] for m in sys.modules} & {'coworker', 'fastapi', 'uvicorn', 'starlette', 'mcp'})\n"
        "print(','.join(bad))\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == ""
