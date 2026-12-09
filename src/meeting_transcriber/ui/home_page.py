from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from meeting_transcriber.ui.widgets import make_label as _label


class FeatureCard(QFrame):
    def __init__(self, title: str, description: str, accent: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("featureCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(8)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        accent_label = _label(accent, "eyebrow")
        title_label = _label(title, "sectionTitle")
        self.description_label = _label(description, "muted", wrap=True)
        self.description_label.setMinimumHeight(self.description_label.heightForWidth(160))
        layout.addWidget(accent_label)
        layout.addWidget(title_label)
        layout.addWidget(self.description_label)


class HomePage(QWidget):
    draft_requested = Signal()
    import_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(38, 32, 38, 32)
        root.setSpacing(20)

        status_row = QHBoxLayout()
        status_row.addWidget(_label("LOCAL-FIRST DESKTOP APP", "eyebrow"))
        status_row.addStretch()
        status = _label("Foundation ready", "statusPill")
        status.setFixedHeight(30)
        status_row.addWidget(status)
        root.addLayout(status_row)

        hero = QFrame()
        hero.setObjectName("hero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(30, 28, 30, 30)
        hero_layout.setSpacing(13)

        hero_layout.addWidget(
            _label("Turn conversations into clear meeting notes", "pageTitle", wrap=True)
        )
        hero_layout.addWidget(
            _label(
                "Record microphone and meeting audio, process it locally, review speakers, "
                "and export a durable plain-text record.",
                "muted",
                wrap=True,
            )
        )

        action_row = QHBoxLayout()
        action_row.setSpacing(12)
        self.start_button = QPushButton("Create a meeting draft")
        self.start_button.setObjectName("primaryButton")
        self.start_button.setAccessibleName("Create a meeting draft")
        self.start_button.clicked.connect(self.draft_requested.emit)
        action_row.addWidget(self.start_button)
        self.import_button = QPushButton("Import audio or video")
        self.import_button.setAccessibleName("Import audio or video for transcription")
        self.import_button.clicked.connect(self.import_requested.emit)
        action_row.addWidget(self.import_button)
        action_row.addStretch()
        hero_layout.addSpacing(6)
        hero_layout.addLayout(action_row)
        root.addWidget(hero)

        root.addWidget(_label("Designed around trustworthy local processing", "sectionTitle"))

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.feature_cards = (
            FeatureCard(
                "Two-source capture",
                "Microphone and meeting/system audio remain separate and recoverable.",
                "RECORD",
            ),
            FeatureCard(
                "Offline transcript",
                "Speech processing is designed to work without uploading the meeting.",
                "TRANSCRIBE",
            ),
            FeatureCard(
                "Readable export",
                "Review speaker labels, then produce portable TXT and JSON files.",
                "REVIEW",
            ),
        )
        for card in self.feature_cards:
            cards.addWidget(card)
        root.addLayout(cards)
        root.addStretch()
