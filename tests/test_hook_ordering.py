"""Lifecycle hooks fire in registration order."""

from __future__ import annotations

from local_rag.core.app import RAGApp


def test_hook_registration_order() -> None:
    app = RAGApp()
    order: list[int] = []

    @app.on("before_search")
    def first() -> None:
        order.append(1)

    @app.on("before_search")
    def second() -> None:
        order.append(2)

    app._fire("before_search")
    assert order == [1, 2]
