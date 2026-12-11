"""Exercise the desktop query without model weights or a collection manifest."""

from __future__ import annotations

import pytest
from app.core.config import load_config


def test_bundled_query_ranks_candidates_without_model(tmp_path, config_file, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from app.ui import pyside_app, validation_matching
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    config = load_config(
        config_file,
        env={
            "CAMPUS_LOST_FOUND_DATA_DIR": str(tmp_path),
            "CAMPUS_LOST_FOUND_MODEL_DIR": str(tmp_path / "weights"),
        },
    )
    monkeypatch.setattr(validation_matching, "DEFAULT_LOCAL_WEIGHTS", tmp_path / "missing.pt")
    app = widgets.QApplication.instance() or widgets.QApplication([])
    theme = pyside_app.PaperTheme(app)
    theme.apply()
    runtime = validation_matching.ValidationMatchingRuntime(
        config=config, bundled_samples=True, fusion_model_path=tmp_path / "missing.json"
    )
    window = pyside_app.MatchingWindow(runtime, theme)
    window.show()
    try:
        window.resize(780, 590)
        app.processEvents()
        assert window.query_form.isVisible() and window.results.isVisible()
        assert window.width() == 780
        assert window.split.width() == window.centralWidget().width()
        assert window.split.geometry().bottom() == window.centralWidget().rect().bottom()
        assert window.split.handleWidth() == 1
        assert window.split.widget(0).geometry().right() < window.split.widget(1).geometry().left()
        query_scroll = window.split.widget(0).findChild(widgets.QScrollArea)
        assert not query_scroll.horizontalScrollBar().isVisible()
        assert not window.archive_dock.isVisible()
        window.archive_action.trigger()
        assert window.archive_dock.isVisible()
        window.archive_action.trigger()
        window.resize(780, 590)

        sample_button = next(
            button for button in window.findChildren(widgets.QPushButton)
            if button.text() == "填入示例"
        )
        QTest.mouseClick(sample_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(window.match_button, Qt.MouseButton.LeftButton)
        for _ in range(250):
            if window.worker is None:
                break
            QTest.qWait(20)
        assert window.worker is None
        assert window.results.rowCount() == len(runtime.found_items)
        assert "银色保温瓶" in window.results.item(0, 1).text()
        assert window.results.item(0, 3).text() == "—"
        assert window.results.item(0, 2).font().families()[0] == theme.display_family
        assert window.date.font().families()[0] == theme.display_family
        assert "排序分" in window.explanation.toPlainText()
        assert window.match_button.isEnabled()
        assert window.query_form.isVisible() and window.results.isVisible()
        assert window.results.viewport().height() >= window.results.rowHeight(0)
        assert window.results.horizontalScrollBar().isVisible()
        compact_record_width = window.results.columnWidth(1)
        assert "银色保温壶" in window.description.toPlainText()
        window.resize(1240, 780)
        app.processEvents()
        assert window.results.width() == window.split.widget(1).width()
        assert window.results.horizontalHeader().length() == window.results.viewport().width()
        assert window.results.columnWidth(1) > compact_record_width
        window.dark_mode_action.trigger()
        assert window.dark_mode_action.isChecked()
        assert window.results.rowCount() == len(runtime.found_items)
    finally:
        if window.worker is not None:
            window.worker.wait()
            app.processEvents()
        window.close()
