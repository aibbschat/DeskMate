"""workspace 记忆端口：inject_bible 不再硬绑 coworker.memory。"""

from __future__ import annotations


class _Item:
    def __init__(self, item_id, key):
        self.id = item_id
        self.key = key


class _FakeStore:
    def __init__(self):
        self.items: list[_Item] = []
        self.updated: list[tuple] = []
        self.added: list[tuple] = []
        self.closed = False
        self._next = 0

    def list_items(self, workspace):
        return list(self.items)

    def add(self, content, *, key, workspace):
        self._next += 1
        self.items.append(_Item(self._next, key))
        self.added.append((key, content, workspace))

    def update(self, item_id, content):
        self.updated.append((item_id, content))

    def close(self):
        self.closed = True


def test_inject_bible_uses_injected_store(tmp_path):
    from deskmate.novel_memory.core import bible_file_paths, configure_memory_store, inject_bible

    store = _FakeStore()
    seen = {}

    def factory(db):
        seen["db"] = db
        return store

    configure_memory_store(factory)
    try:
        n = inject_bible(str(tmp_path), {"CHARACTERS": "张三与李四敌对", "OUTLINE": "主线"})
    finally:
        configure_memory_store(None)

    assert n == 2
    assert store.closed is True
    assert len(store.added) == 2
    assert {key.split(":")[1] for key, _, _ in store.added} == {"CHARACTERS", "OUTLINE"}
    assert all(ws == str(tmp_path.resolve()) for _, _, ws in store.added)
    assert all(
        p.is_file() for p in bible_file_paths(str(tmp_path)) if p.name in {"CHARACTERS.md", "OUTLINE.md"}
    )

    # 第二轮同 key：应走 update 而不是重复 add
    store2 = _FakeStore()
    store2.items = list(store.items)
    configure_memory_store(lambda db: store2)
    try:
        inject_bible(str(tmp_path), {"CHARACTERS": "改过的圣经"})
    finally:
        configure_memory_store(None)
    assert store2.added == []
    assert len(store2.updated) == 1


def test_db_path_follows_state_dir(tmp_path, monkeypatch):
    from deskmate.novel_memory.core import _db_path

    monkeypatch.delenv("COWORKER_DB", raising=False)
    monkeypatch.setenv("COWORKER_STATE_DIR", str(tmp_path))
    assert _db_path() == tmp_path / "coworker.db"

    monkeypatch.setenv("COWORKER_DB", str(tmp_path / "explicit.db"))
    assert _db_path() == tmp_path / "explicit.db"
