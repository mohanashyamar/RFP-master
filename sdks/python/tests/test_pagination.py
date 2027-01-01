from __future__ import annotations

from nexus_rag.pagination import collect_items, page_by_limit


def test_collect_items():
    assert collect_items({"files": [{"name": "a.md"}]}, "files") == [{"name": "a.md"}]


def test_page_by_limit_grows_until_short_page():
    calls: list[int] = []

    def fetch(limit: int) -> list[int]:
        calls.append(limit)
        return list(range(min(limit, 150)))

    items = page_by_limit(fetch, page_size=100, max_limit=1000)
    assert items == list(range(150))
    assert calls == [100, 200]
