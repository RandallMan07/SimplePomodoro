"""Run in a graphical session with temporary XDG directories (see README)."""
from datetime import datetime
from functools import partial
import tempfile
from pathlib import Path
import os
import json
import threading
import time
from unittest.mock import Mock, patch
from simplepomodoro import layer_support  # Layer shell must load before GTK.
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk
from simplepomodoro.app import Application, Window
from simplepomodoro.core import Config, propose_until
from simplepomodoro.gallery import GallerySound
from simplepomodoro.quotes import CompletionQuotes, OFFLINE_QUOTES, Quote
from simplepomodoro.widget import LayerShell, SUMMARY_GAP_PX, widget_available


def verify_completion_quotes(app, window):
    with (
        patch.object(app, "send_notification") as send,
        patch.object(Gio.Notification, "new") as new,
        patch.object(CompletionQuotes, "prefetch") as prefetch,
        patch.object(window.completion_quotes, "take", return_value=Quote("Think it through.", "Example Author")) as take,
    ):
        window.work.set_value(1)
        window.rest.set_value(1)
        window.repetitions.set_value(1)
        window.timer.clock = lambda: 0
        window.toggle_timer()
        prefetch.assert_called_once()
        window.timer.clock = lambda: 60
        window.tick()
        new.assert_called_once_with("Time for a break")
        new.return_value.set_body.assert_called_once_with("Round 1 of 1")
        take.assert_not_called()
        new.return_value.add_button.assert_not_called()
        send.assert_called_once_with("phase-change", new.return_value)

        new.reset_mock()
        send.reset_mock()
        window.timer.clock = lambda: 120
        window.tick()
        window.tick()
        new.assert_called_once_with("Session complete")
        new.return_value.set_body.assert_called_once_with(
            "“Think it through.”\n— Example Author · ZenQuotes\nNicely done."
        )
        new.return_value.add_button.assert_called_once_with("ZenQuotes", "app.open-quote-source")
        send.assert_called_once_with("phase-change", new.return_value)
        take.assert_called_once()

        # Closing and reopening a running session still prepares the next quote.
        new.reset_mock()
        send.reset_mock()
        window.reset_timer()
        window.toggle_timer()
        window.close()
        prefetch.reset_mock()
        resumed = Window(app)
        assert resumed.timer.running
        prefetch.assert_called_once()
        final_deadline = resumed.timer.deadline + 60
        resumed.timer.clock = lambda: final_deadline
        resumed.tick()
        new.assert_called_once_with("Session complete")
        body = new.return_value.set_body.call_args.args[0]
        assert any(line in body for line in OFFLINE_QUOTES)
        new.return_value.add_button.assert_not_called()
        send.assert_called_once_with("phase-change", new.return_value)

        resumed.reset_timer()
        resumed.toggle_timer()
        resumed.close()
        state_path = resumed.session_store.path
        state = json.loads(state_path.read_text())
        state["saved_at_seconds"] -= 120
        state_path.write_text(json.dumps(state))
        prefetch.reset_mock()
        send.reset_mock()
        historical = Window(app)
        assert historical.timer.finished
        historical.tick()
        send.assert_not_called()
        prefetch.assert_not_called()
        historical.close()

    with patch.object(Gio.AppInfo, "launch_default_for_uri_async") as launch:
        quote_app = Application()
        quote_app.lookup_action("open-quote-source").activate(None)
        launch.assert_called_once_with("https://zenquotes.io/")


def main():
    Gtk.init_check()
    if Gdk.Display.get_default() is None:
        print("SKIP: no accessible graphical display")
        return 77
    with (tempfile.TemporaryDirectory(prefix="simplepomodoro-smoke-") as directory,
          patch("simplepomodoro.app.open_floating"),
          patch("simplepomodoro.app.capture_for_widget", lambda callback: callback(None)),
          patch("simplepomodoro.app.restore_after_widget"),
          patch.object(CompletionQuotes, "prefetch")):
        def pump():
            context = GLib.MainContext.default()
            for _ in range(30):
                if context.pending():
                    context.iteration(False)
        def wait_until(predicate):
            loop = GLib.MainLoop()
            deadline_us = GLib.get_monotonic_time() + 1000000
            def check():
                if predicate() or GLib.get_monotonic_time() >= deadline_us:
                    loop.quit()
                    return GLib.SOURCE_REMOVE
                return GLib.SOURCE_CONTINUE
            GLib.timeout_add(10, check)
            loop.run()
            assert predicate()
        os.environ["XDG_CONFIG_HOME"] = directory
        os.environ["XDG_CACHE_HOME"] = directory
        os.environ["XDG_DATA_HOME"] = directory
        os.environ["XDG_STATE_HOME"] = directory
        app = Adw.Application(application_id="io.github.simplepomodoro.Smoke", flags=Gio.ApplicationFlags.NON_UNIQUE)
        app.register(None)
        theme_file = Path(directory, "omarchy/current/theme/colors.toml")
        theme_file.parent.mkdir(parents=True)
        theme_file.write_text('accent = "#123456"\nbackground = "#ffffff"\nmode = "light"\n')
        settings_file = Path(directory, "simplepomodoro/settings.json")
        settings_file.parent.mkdir()
        settings_file.write_text(json.dumps({"normalize_widget_snap": "off"}))
        window = Window(app)
        window.present()
        window.audio.play_choice = Mock()
        assert window.palette.focus == "#123456"
        assert Adw.StyleManager.get_default().get_color_scheme() == Adw.ColorScheme.FORCE_LIGHT
        errors = []
        window.theme_provider.connect("parsing-error", lambda _provider, _section, error: errors.append(str(error)))
        theme_file.write_text('accent = "#abcdef"\nmode = "dark"\n')
        window.reload_theme()
        assert window.palette.focus == "#abcdef"
        assert Adw.StyleManager.get_default().get_color_scheme() == Adw.ColorScheme.FORCE_DARK
        assert window.timer.config == Config()
        assert not hasattr(window, "minimize_button")
        assert window.normalize_widget_snap
        assert Gtk.IconTheme.get_for_display(window.get_display()).has_icon(window.settings_button.get_icon_name())
        window.timer.clock = lambda: 0
        window.toggle_timer()
        assert window.timer.running
        window.settings_button.emit("clicked")
        settings = window.settings_dialog
        wait_until(settings.get_mapped)
        settings.preview.set_area_size((1920, 1080))
        assert settings.normalize_row.get_active()
        assert settings.preview.result.get_label() == "Snaps to the left edge"
        timer = window.timer
        settings.normalize_row.set_active(False)
        assert settings.preview.result.get_label() == "Snaps to the top edge"
        assert json.loads(settings_file.read_text())["normalize_widget_snap"] is False
        assert window.timer is timer and timer.config == Config() and timer.running
        initial_point = settings.preview.point
        assert settings.preview.move_key(None, Gdk.KEY_Right, 0, 0)
        assert settings.preview.point[0] > initial_point[0]
        settings.close()
        wait_until(lambda: not settings.get_mapped())
        window.settings_button.emit("clicked")
        wait_until(settings.get_mapped)
        assert not settings.normalize_row.get_active()
        settings.close()
        wait_until(lambda: not settings.get_mapped())
        window.reset_timer()
        window.budget.set_value(60)
        window.plan()
        assert window.timer.config == Config(50, 10, 1)
        assert "0 min spare" in window.plan_result.get_text()
        window.plan_mode.set_selected(1)
        assert window.plan_input.get_visible_child() == window.finish_time
        assert window.finish_help.get_visible()
        assert not window.plan_result.get_visible()
        window.finish_time.set_text("24:00")
        window.finish_time.emit("activate")
        assert window.timer.config == Config(50, 10, 1)
        assert window.plan_result.has_css_class("error")
        window.finish_time.set_text("00:00")
        now_seconds = datetime(2026, 12, 7, 22, 0).timestamp()
        with patch("simplepomodoro.app.propose_until", partial(propose_until, now_seconds=now_seconds)):
            window.finish_time.emit("activate")
        assert window.timer.config == Config(50, 10, 2)
        assert not window.plan_result.has_css_class("error")
        assert "00:00 tomorrow" in window.plan_result.get_text()
        assert "0 min spare" in window.plan_result.get_text()
        window.plan_mode.set_selected(0)
        assert window.plan_input.get_visible_child() == window.budget
        assert not window.finish_help.get_visible()
        assert not window.plan_result.get_visible()
        assert window.budget.get_value_as_int() == 60
        window.plan()
        assert window.timer.config == Config(50, 10, 1)
        window.sound.set_active(False)
        window.timer.clock = lambda: 0
        window.toggle_timer()
        assert window.timer.running
        assert not window.session_card.get_sensitive()
        window.timer.clock = lambda: 2993
        window.tick()
        assert "7 seconds" in window.status.get_text()
        window.toggle_timer()
        assert not window.timer.running
        window.reset_timer()
        assert window.session_card.get_sensitive()
        window.present()
        with patch("simplepomodoro.widget.LayerShell", None):
            assert not widget_available()
            assert not window.show_widget()
            assert window.get_visible()
        if widget_available():
            window.present()
            assert window.show_widget()
            pump()
            widget = window.summary_widget
            wait_until(lambda: widget.bar_window.get_mapped() and all(widget.arrow_size))
            assert LayerShell.is_layer_window(widget)
            assert LayerShell.get_layer(widget) == LayerShell.Layer.OVERLAY
            assert LayerShell.get_anchor(widget, LayerShell.Edge.TOP)
            assert LayerShell.get_exclusive_zone(widget) == 0
            assert not window.get_visible()
            assert not widget.expanded
            widget.pointer_enter()
            assert widget.expanded
            widget.key_pressed(None, Gdk.KEY_Return, 0, 0, "arrow")
            assert widget.persistent_reminder
            wait_until(lambda: not widget.transitioning and widget.bar.get_opacity() > 0.99)
            assert not widget.get_visible()
            assert not widget.get_mapped()
            assert widget.bar_window.get_focus() == widget.pause_button
            assert widget.bar_window.get_focus_visible()
            assert widget.minimize_button.get_visible()
            assert LayerShell.get_margin(widget.bar_window, LayerShell.Edge.TOP) == SUMMARY_GAP_PX
            assert LayerShell.get_keyboard_mode(widget) == LayerShell.KeyboardMode.NONE
            widget.pointer_leave()
            widget.focus_windows.clear()
            widget.collapse()
            assert widget.expanded  # The reminder survives leaving the cursor.
            widget.minimize_button.emit("clicked")
            wait_until(lambda: not widget.transitioning)
            assert not widget.persistent_reminder
            assert not widget.expanded
            assert not widget.minimize_button.get_visible()
            assert widget.get_visible()
            assert widget.get_mapped()
            assert LayerShell.get_margin(widget.bar_window, LayerShell.Edge.TOP) == widget.arrow_size[1] + SUMMARY_GAP_PX
            assert LayerShell.get_keyboard_mode(widget.bar_window) == LayerShell.KeyboardMode.NONE
            widget.pointer_leave()
            widget.pointer_enter()
            assert widget.expanded
            widget.pause_button.emit("clicked")
            assert window.timer.running
            assert "Focus" in widget.state_label.get_text()
            widget.pause_button.emit("clicked")
            assert not window.timer.running
            widget.pointer_leave()
            widget.focus_windows.clear()
            widget.cancel_collapse()
            widget.collapse()
            assert not widget.expanded
            widget.pointer_enter()
            wait_until(lambda: widget.bar.get_opacity() > 0.99)
            start_x, start_y = widget.arrow_origin
            horizontal_size = widget.arrow_size
            summary_size = widget.summary_size
            drag = Mock()
            widget.begin_drag(drag, start_x, start_y)
            assert not widget.expanded and widget.bar.get_opacity() == 0
            assert widget.bar_window.get_mapped() and widget.summary_size == summary_size
            drag_y = widget.area_size[1] // 2
            widget.update_drag(drag, 60 - start_x, drag_y)
            assert widget.dragging and widget.arrow_origin == (60, drag_y)
            assert widget.bar.get_opacity() == 0
            widget.end_drag(drag, 60 - start_x, drag_y)
            assert not widget.dragging and not widget.persistent_reminder
            assert widget.arrow.get_icon_name() == "pan-end-symbolic"
            assert Gtk.IconTheme.get_for_display(widget.get_display()).has_icon(widget.arrow.get_icon_name())
            assert widget.arrow_size == horizontal_size[::-1]
            assert widget.arrow_origin == (0, drag_y + (horizontal_size[1] - widget.arrow_size[1]) // 2)
            assert LayerShell.get_anchor(widget.bar_window, LayerShell.Edge.LEFT)
            assert LayerShell.get_margin(widget.bar_window, LayerShell.Edge.LEFT) == widget.arrow_size[0] + SUMMARY_GAP_PX
            widget.open_button.emit("clicked")
            assert window.summary_widget is None
            assert window.get_visible()
            assert window.show_widget()
            pump()
            assert window.summary_widget is not widget
            wait_until(lambda: window.summary_widget.bar_window.get_mapped())
            assert window.summary_widget.dock_position == widget.dock_position
            Application.do_activate(app)
            assert window.summary_widget is None
            assert window.get_visible()
            assert len([item for item in app.get_windows() if isinstance(item, Window)]) == 1
            window.reset_timer()
            # New activation invalidates an in-flight capture, preventing a late hide.
            callbacks = []
            with patch("simplepomodoro.app.capture_for_widget", callbacks.append):
                window.show_widget()
                Application.do_activate(app)
                callbacks[0](None)
                pump()
                assert window.summary_widget is None
                assert window.get_visible()
        else:
            assert not window.compact_button.get_sensitive()
        window.warning.set_value(12)
        window.show_sound_settings()
        dialog = window.sound_dialog
        assert len(dialog.choices) == 6
        dialog.dropdowns["phase"].set_selected(3)
        assert window.sound_selections["phase"] == "builtin:bell"
        dialog.countdown.set_active(True)
        dialog.start_test()
        assert dialog.test_source
        window.sound.set_active(True)
        window.sound.set_active(False)
        assert not dialog.test_source
        dialog.preview(None, "phase")
        assert window.audio.play_choice.call_args.args[0].id == "builtin:bell"
        key_state = {"value": "none"}
        def save_fake_key(_value, _cancel):
            key_state["value"] = "keyring"
        def clear_fake_key(_cancel):
            key_state["value"] = "none"
        # Never use the user's real Secret Service in a smoke test.
        with patch("simplepomodoro.gallery_dialog.credential_state", side_effect=lambda *_: key_state["value"]), \
             patch("simplepomodoro.gallery_dialog.save_api_key", side_effect=save_fake_key), \
             patch("simplepomodoro.gallery_dialog.clear_api_key", side_effect=clear_fake_key):
            dialog.show_gallery()
            gallery = dialog.gallery_dialog
            context = GLib.MainContext.default()
            def wait_until(condition):
                deadline = time.monotonic() + 2
                while not condition() and time.monotonic() < deadline:
                    while context.pending():
                        context.iteration(False)
                    time.sleep(0.01)
                assert condition()
            wait_until(lambda: gallery.key_state == "none")
            assert gallery.purpose() == "reminder"
            gallery.query.set_text("bell & pip")
            assert "q=bell+%26+pip" in gallery.browser_button.get_uri()
            gallery.api_key_entry.set_text("testcredential123456")
            gallery.save_key()
            wait_until(lambda: gallery.key_state == "keyring")
            assert gallery.api_key_entry.get_text() == "testcredential123456"
            assert "Saved in desktop keyring" in gallery.credential_status.get_text()
            gallery.clear_key()
            wait_until(lambda: gallery.key_state == "none")
            result = GallerySound("Test bell", "Example", "https://freesound.org/people/Example/sounds/123/",
                                  "CC0", "https://creativecommons.org/publicdomain/zero/1.0/",
                                  "https://cdn.freesound.org/previews/1/123_456-hq.ogg", None, 0.2, "audio/ogg", 123, 0.01)
            gallery.gallery.search = Mock(return_value=[result])
            gallery.query.set_text("bell")
            gallery.search()
            wait_until(lambda: gallery.selected() == result)
            assert "Example" in gallery.details.get_text()
            def fake_download(_result, folder, cancel):
                path = folder / "test-download.ogg"
                path.write_bytes(b"OggS")
                path.with_name(path.name + ".json").write_text(json.dumps({"author": "Example"}))
                return path
            gallery.gallery.download = Mock(side_effect=fake_download)
            gallery.preview()
            wait_until(lambda: gallery.preview_path is not None)
            preview_path = gallery.preview_path
            preview_folder = preview_path.parent
            assert preview_folder.parent == Path("/tmp")
            assert preview_folder.stat().st_mode & 0o777 == 0o700
            assert not list(window.sound_library.directory.iterdir())
            assert window.audio.play_choice.call_args.args[0].path == preview_path
            gallery.cancel()
            assert not preview_folder.exists()
            gallery.download()
            wait_until(lambda: gallery.downloaded is not None)
            downloaded = gallery.downloaded
            assert downloaded.parent == window.sound_library.directory
            assert any(choice.id == "file:test-download.ogg" for choice in dialog.choices)
            # Close during an active preview writer: cleanup waits for that writer.
            started = threading.Event()
            released = threading.Event()
            def blocked_download(_result, folder, cancel):
                path = folder / "partial.ogg"
                path.write_bytes(b"partial")
                started.set()
                cancel.wait(2)
                released.set()
                return path
            gallery.gallery.download = Mock(side_effect=blocked_download)
            gallery.preview()
            assert started.wait(1)
            pending_folder = gallery.preview_cache.directory
            gallery.force_close()
            wait_until(lambda: released.is_set() and not pending_folder.exists())
            assert gallery.closed
            assert gallery.cancel_event.is_set()
            assert dialog.gallery_dialog is None
            assert downloaded.exists()  # Only explicit Save sound persists.
        dialog.start_test()
        dialog.force_close()
        context = GLib.MainContext.default()
        while context.pending():
            context.iteration(False)
        assert not dialog.test_source
        assert window.sound_dialog is None
        window.save_settings()
        assert Path(directory, "simplepomodoro/settings.json").exists()
        window.close()
        assert window not in app.get_windows()
        assert not window.audio.stop_source
        restored = Window(app)
        restored.present()
        assert not restored.normalize_widget_snap
        assert restored.warning.get_value_as_int() == 12
        assert restored.sound_selections["phase"] == "builtin:bell"
        assert restored.countdown_enabled
        if widget_available():
            restored.present()
            restored.show_widget()
            pump()
            widget = restored.summary_widget
            wait_until(lambda: widget.bar_window.get_mapped() and all(widget.arrow_size))
            assert LayerShell.is_layer_window(widget)
            assert LayerShell.get_layer(widget) == LayerShell.Layer.OVERLAY
            assert LayerShell.get_anchor(widget, LayerShell.Edge.TOP)
            assert LayerShell.get_exclusive_zone(widget) == 0
            assert not restored.get_visible()
            assert not widget.expanded
            widget.pointer_enter()
            assert widget.expanded
            widget.key_pressed(None, Gdk.KEY_Return, 0, 0, "arrow")
            assert widget.persistent_reminder
            wait_until(lambda: not widget.transitioning and widget.bar.get_opacity() > 0.99)
            assert not widget.get_visible()
            assert not widget.get_mapped()
            assert widget.bar_window.get_focus() == widget.pause_button
            assert widget.bar_window.get_focus_visible()
            assert widget.minimize_button.get_visible()
            assert LayerShell.get_margin(widget.bar_window, LayerShell.Edge.TOP) == SUMMARY_GAP_PX
            assert LayerShell.get_keyboard_mode(widget) == LayerShell.KeyboardMode.NONE
            widget.pointer_leave()
            widget.focus_windows.clear()
            widget.collapse()
            assert widget.expanded
            widget.minimize_button.emit("clicked")
            wait_until(lambda: not widget.transitioning)
            assert not widget.persistent_reminder
            assert not widget.expanded
            assert not widget.minimize_button.get_visible()
            assert widget.get_visible() and widget.get_mapped()
            assert LayerShell.get_margin(widget.bar_window, LayerShell.Edge.TOP) == widget.arrow_size[1] + SUMMARY_GAP_PX
            assert LayerShell.get_keyboard_mode(widget.bar_window) == LayerShell.KeyboardMode.NONE
            widget.pointer_leave()
            widget.pointer_enter()
            assert widget.expanded
            widget.pause_button.emit("clicked")
            assert restored.timer.running
            assert "Focus" in widget.state_label.get_text()
            widget.pause_button.emit("clicked")
            assert not restored.timer.running
            widget.pointer_leave()
            widget.focus_windows.clear()
            widget.cancel_collapse()
            widget.collapse()
            assert not widget.expanded
            widget.open_button.emit("clicked")
            assert restored.summary_widget is None
            assert restored.get_visible()
            assert restored.show_widget()
            pump()
            assert restored.summary_widget is not widget
            Application.do_activate(app)
            assert restored.summary_widget is None
            assert restored.get_visible()
            assert len([item for item in app.get_windows() if isinstance(item, Window)]) == 1
            # Invalidate an in-flight capture so it cannot hide on late completion.
            callbacks = []
            with patch("simplepomodoro.app.capture_for_widget", callbacks.append):
                restored.show_widget()
                Application.do_activate(app)
                callbacks[0](None)
                pump()
                assert restored.summary_widget is None
                assert restored.get_visible()
        restored.work.set_value(2)
        restored.rest.set_value(1)
        restored.repetitions.set_value(3)
        restored.timer.clock = lambda: 0
        restored.toggle_timer()
        restored.timer.clock = lambda: 20
        restored.tick()
        # Closing directly saves a running timer without a confirmation dialog.
        restored.close()
        assert restored not in app.get_windows()
        assert not restored.get_visible()
        with patch("simplepomodoro.app.Chimes.play") as play:
            running = Window(app)
            running.present()
            assert running.timer.running
            assert running.timer.config == Config(2, 1, 3)
            assert running.work.get_value_as_int() == 2
            assert running.repetitions.get_value_as_int() == 3
            assert 99 <= running.timer.remaining <= 100
            assert not running.session_card.get_sensitive()
            play.assert_not_called()
        with patch.object(running.session_store, "save", return_value=False):
            running.session_store.error = "Session could not be saved: test failure"
            running.close()
            assert running.get_visible()
            assert running in app.get_windows()
            assert running.timer.running
            assert "could not be saved" in running.persistence_status.get_text()
        with patch.object(running.session_store, "save", wraps=running.session_store.save) as save:
            checkpoint_seconds = running.last_checkpoint_seconds
            with patch("simplepomodoro.app.time.monotonic", return_value=checkpoint_seconds + 1):
                running.tick()
                save.assert_not_called()
            with patch("simplepomodoro.app.time.monotonic", return_value=checkpoint_seconds + 6):
                running.tick()
                save.assert_called_once()
        running.toggle_timer()
        paused_seconds = running.timer.remaining
        with patch.object(running.session_store, "save", return_value=False):
            running.session_store.error = "Session could not be saved: paused test failure"
            running.close()
            assert running.get_visible()
            assert running in app.get_windows()
            assert not running.timer.running
            assert running.timer.remaining == paused_seconds
            assert "paused test failure" in running.persistence_status.get_text()
        # Retrying the close must save the paused state before any teardown.
        running.close()
        paused = Window(app)
        paused.present()
        assert not paused.timer.running
        assert paused.timer.remaining == paused_seconds
        assert paused.start_button.get_label() == "Resume"
        paused.toggle_timer()
        paused.reset_timer()
        paused.close()
        assert paused not in app.get_windows()
        ended = Window(app)
        ended.present()
        assert not ended.timer.running
        assert ended.timer.index == 0
        assert ended.timer.remaining == 120
        assert ended.session_card.get_sensitive()
        with patch.object(ended.session_store, "save", return_value=False):
            ended.session_store.error = "Session could not be saved: idle test failure"
            ended.close()
            assert ended.get_visible()
            assert ended in app.get_windows()
            assert "idle test failure" in ended.persistence_status.get_text()
        verify_completion_quotes(app, ended)
        print("PASS: GTK construction, planner, settings, sounds, gallery, theme reload, "
              "session restoration, summary widget and completion quotes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
