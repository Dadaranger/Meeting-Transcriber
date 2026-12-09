from __future__ import annotations

from PySide6.QtWidgets import QLabel, QSizePolicy


def make_label(text: str, object_name: str | None = None, *, wrap: bool = False) -> QLabel:
    """Create a styled label; wrapped labels may shrink to the available width."""

    label = QLabel(text)
    if object_name is not None:
        label.setObjectName(object_name)
    label.setWordWrap(wrap)
    if wrap:
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        label.setMinimumWidth(0)
    return label
