"""Exercise the desktop query without model weights or a collection manifest."""

from __future__ import annotations

from pathlib import Path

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
        assert window.empty_state.isVisible()
        assert not window.mica_active  # No Windows compositor on the offscreen backend.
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
        assert window.results.count() == len(runtime.found_items)
        assert not window.empty_state.isVisible()
        assert "银色保温瓶" in window.results.item(0).text()
        first_card = window.results.itemWidget(window.results.item(0))
        title_label = first_card.findChild(widgets.QLabel, "candidateTitle")
        assert title_label is not None
        assert title_label.font().families()[0] == theme.display_family
        assert window.date.font().families()[0] == theme.display_family
        assert not window.details_panel.isVisible()
        window.results.setCurrentRow(0)
        app.processEvents()
        assert window.details_panel.isVisible()
        assert window.results.geometry().bottom() < window.details_panel.geometry().top()
        assert "排序分" in window.explanation.toPlainText()
        assert "没有模型相似度分" in window.explanation.toPlainText()
        assert "最终排序分" in window.explanation.toPlainText()
        assert window.match_button.isEnabled()
        assert window.query_form.isVisible() and window.results.isVisible()
        assert window.results.viewport().height() >= window.results.item(0).sizeHint().height()
        assert not window.results.horizontalScrollBar().isVisible()
        compact_card_width = first_card.width()
        assert "银色保温壶" in window.description.toPlainText()
        window.resize(1240, 780)
        app.processEvents()
        assert window.results.viewport().width() > compact_card_width
        assert window.results.itemWidget(window.results.item(0)).width() > compact_card_width
        window.archive_action.trigger()
        window.found_list.setFocus()
        app.processEvents()
        assert window.found_list.viewport().geometry().top() > 0
        assert window.found_list.bar.isVisible()
        assert 240 <= window.archive_dock.width() <= 280
        assert 360 <= window.query_page.width() <= 440
        first = window.results.item(0)
        assert first_card.width() == window.results.visualItemRect(first).width()
        assert first_card.geometry().right() < window.results.viewport().width()
        window.dark_mode_action.trigger()
        assert window.dark_mode_action.isChecked()
        assert window.appearance.accessibleName() == "切换到浅色主题"
        assert app.palette().accent().color().name() == "#91d8ba"
        assert app.palette().window().color().name() == "#202020"
        window.appearance.click()
        assert not theme.dark
        assert app.palette().accent().color().name() == "#146652"
        assert window.date.font().families()[0] == theme.display_family
        assert window.results.count() == len(runtime.found_items)
    finally:
        if window.worker is not None:
            window.worker.wait()
            app.processEvents()
        window.close()


def test_publish_dialog_saves_and_adds_searchable_found_record(
    tmp_path, project_root, config_file, monkeypatch
):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from app.ui import pyside_app, validation_matching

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
        dialog = pyside_app.FoundRecordPublishDialog(
            runtime, window._images, theme, window
        )
        dialog.title_input.setText("紫色数据线")
        dialog.description_input.setPlainText("紫色编织 USB-C 充电线，带白色理线带")
        image_path = project_root / "tests" / "fixtures" / "matching" / "thermos.jpg"
        monkeypatch.setattr(
            widgets.QFileDialog, "getOpenFileName", lambda *_: (str(image_path), "")
        )
        dialog.photo_tile.click()
        assert dialog.selected_image_path == image_path
        assert dialog.image_path_input.text() == image_path.name
        assert not dialog.photo_tile.icon().isNull()
        assert dialog.photo_tile.toolTip() == "点击更换照片"
        dialog.buttons.button(
            widgets.QDialogButtonBox.StandardButton.Save
        ).click()
        assert dialog.result() == pyside_app.QDialog.DialogCode.Accepted
        assert dialog.created_item is not None
        window._append_published_item(dialog.created_item)

        assert len(runtime.found_items) == 4
        published = runtime.found_items[-1]
        assert published.title == "紫色数据线"
        assert Path(published.image_paths[0]).is_file()
        assert window.found_list.count() == 4
        assert "4 条拾得记录" in window.archive_count.text()

        restarted = validation_matching.ValidationMatchingRuntime(
            config=config, bundled_samples=True, fusion_model_path=tmp_path / "missing.json"
        )
        assert len(restarted.found_items) == 4
        assert restarted.found_items[-1].title == "紫色数据线"
        result = runtime.run(
            raw_text=published.raw_description,
            image_path=None,
            lost_at=published.found_at,
            location=published.location or "",
        )
        assert result.candidates[0].found_item_id == published.id
    finally:
        window.close()
