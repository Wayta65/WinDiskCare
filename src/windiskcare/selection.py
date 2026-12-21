from __future__ import annotations


class SelectionModel:
    """Explicit, UI-independent selection state for result rows."""

    def __init__(self):
        self._selected: set[str] = set()

    def add(self, item: str) -> None:
        self._selected.add(item)

    def discard(self, item: str) -> None:
        self._selected.discard(item)

    def contains(self, item: str) -> bool:
        return item in self._selected

    def toggle(self, item: str) -> bool:
        if item in self._selected:
            self._selected.remove(item)
            return False
        self._selected.add(item)
        return True

    def select_all(self, items) -> None:
        self._selected.update(items)

    def clear(self) -> None:
        self._selected.clear()

    def selected(self, items) -> list[str]:
        return [item for item in items if item in self._selected]

    def __len__(self) -> int:
        return len(self._selected)
