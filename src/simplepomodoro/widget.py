"""Dockable arrow and fading summary layer surfaces sharing the main timer."""
from .layer_support import LAYER_LIBRARY
import gi
import cairo

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk
from .summary import timer_summary
from .widget_position import keep_inside

LayerShell = None
if LAYER_LIBRARY is not None:
    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
    except (ImportError, ValueError):
        pass

FADE_DURATION_SECONDS = 0.16
LEAVE_GRACE_MS = 180
SUMMARY_GAP_PX = 6
LAYOUT_SETTLE_SECONDS = 0.10
INWARD_DIRECTION = {"top": "down", "right": "left", "bottom": "up", "left": "right"}
OUTWARD_DIRECTION = {edge: INWARD_DIRECTION[opposite] for edge, opposite in (
    ("top", "bottom"), ("right", "left"), ("bottom", "top"), ("left", "right"),
)}


def widget_available():
    return LayerShell is not None and LayerShell.is_supported()


def prepare_layer(window, owner, namespace):
    window.set_decorated(False)
    window.set_resizable(False)
    window.set_default_size(1, 1)
    window.add_css_class("pomodoro-widget")
    LayerShell.init_for_window(window)
    LayerShell.set_namespace(window, namespace)
    LayerShell.set_layer(window, LayerShell.Layer.OVERLAY)
    LayerShell.set_exclusive_zone(window, 0)
    LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.ON_DEMAND)
    if hasattr(LayerShell, "set_respect_close"):
        LayerShell.set_respect_close(window, True)
    surface = owner.get_surface()
    if surface is not None:
        LayerShell.set_monitor(window, owner.get_display().get_monitor_at_surface(surface))


class SummaryWidget(Gtk.Window):
    def __init__(self, owner):
        super().__init__(application=owner.get_application(), title="SimplePomodoro arrow")
        self.owner = owner
        self.pointer_windows = set()
        self.focus_windows = set()
        self.collapse_id = 0
        self.fade_id = 0
        self.settle_id = 0
        self.persistent_reminder = False
        self.focus_reminder_controls = False
        self.transitioning = False
        self.transition_generation = 0
        self.require_fresh_hover = False
        self.dock_position = owner.widget_position
        self.area_size = (0, 0)
        self.arrow_size = (0, 0)
        self.arrow_origin = None
        self.summary_size = (0, 0)
        self.drag_origin = None
        self.drag_pointer = None
        self.dragging = False
        self.expanded = False
        self.disposed = False
        prepare_layer(self, owner, "simplepomodoro-arrow")
        # A stable surface spanning the usable area provides local pointer
        # coordinates even while the button moves. Idle input is limited to the button.
        self.set_resizable(True)
        for edge in INWARD_DIRECTION:
            LayerShell.set_anchor(self, getattr(LayerShell.Edge, edge.upper()), True)
        self.connect("close-request", self.on_close)
        self.arrow = Gtk.Button()
        self.arrow.set_direction(Gtk.TextDirection.LTR)
        self.arrow.add_css_class("summary-arrow")
        self.arrow.add_css_class(self.dock_position.edge)
        self.arrow.set_cursor_from_name("grab")
        self.arrow.connect("clicked", self.enter_persistent)
        self.arrow_area = Gtk.Fixed()
        self.arrow_area.put(self.arrow, 0, 0)
        overlay = Gtk.Overlay()
        overlay.add_overlay(self.arrow_area)
        self.set_child(overlay)
        self.update_arrow_icon()
        drag = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self.begin_drag)
        drag.connect("drag-update", self.update_drag)
        drag.connect("drag-end", self.end_drag)
        drag.connect("cancel", self.cancel_drag)
        self.arrow_area.add_controller(drag)
        self.bar_window = Gtk.Window(application=owner.get_application(), title="SimplePomodoro summary")
        prepare_layer(self.bar_window, owner, "simplepomodoro-summary")
        LayerShell.set_keyboard_mode(self.bar_window, LayerShell.KeyboardMode.NONE)
        self.bar_window.connect("realize", self.on_summary_realize)
        self.bar_window.connect("close-request", self.on_close)
        self.bar = Gtk.Box(spacing=12)
        self.bar.add_css_class("summary-bar")
        self.bar.set_opacity(0)
        backing = Gtk.DrawingArea(can_target=False)
        backing.set_draw_func(self.clear_summary_background)
        summary = Gtk.Overlay(child=backing)
        summary.add_overlay(self.bar)
        summary.set_measure_overlay(self.bar, True)
        self.bar_window.set_child(summary)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.state_label = Gtk.Label(xalign=0)
        self.state_label.add_css_class("summary-state")
        self.detail_label = Gtk.Label(xalign=0)
        self.detail_label.add_css_class("hint")
        text.append(self.state_label)
        text.append(self.detail_label)
        self.bar.append(text)
        self.pause_button = Gtk.Button()
        self.pause_button.connect("clicked", owner.toggle_timer)
        self.bar.append(self.pause_button)
        self.open_button = Gtk.Button(icon_name="window-new-symbolic")
        self.open_button.set_tooltip_text("Open full timer")
        self.open_button.connect("clicked", lambda *_: owner.restore_main())
        self.bar.append(self.open_button)
        self.minimize_button = Gtk.Button(icon_name="window-minimize-symbolic")
        self.minimize_button.set_tooltip_text("Return to the timer arrow")
        self.minimize_button.set_visible(False)
        self.minimize_button.connect("clicked", self.return_to_hover)
        self.bar.append(self.minimize_button)
        self.add_controllers(self, self.arrow, "arrow")
        self.add_controllers(self.bar_window, self.bar, "bar")
        self.connect("realize", self.on_arrow_realize)
        self.update()

    @staticmethod
    def clear_summary_background(_area, cr, _width, _height):
        # Submit a cleared buffer even when there is no visible summary content.
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()

    def on_arrow_realize(self, *_):
        surface = self.get_surface()
        surface.set_input_region(cairo.Region())
        surface.connect("layout", self.on_arrow_layout)

    def on_arrow_layout(self, surface, width, height):
        if self.disposed or min(width, height) <= 1:
            return
        monitor = self.get_display().get_monitor_at_surface(surface)
        if monitor is not None and LayerShell.get_monitor(self.bar_window) != monitor:
            LayerShell.set_monitor(self.bar_window, monitor)
        self.area_size = (width, height)
        arrow_width = self.arrow.measure(Gtk.Orientation.HORIZONTAL, -1).natural
        arrow_height = self.arrow.measure(Gtk.Orientation.VERTICAL, arrow_width).natural
        self.arrow_size = (arrow_width, arrow_height)
        if not self.dragging and not self.persistent_reminder:
            self.move_arrow(self.dock_position.origin(self.area_size, self.arrow_size))
            self.set_arrow_input(True)
        if not self.transitioning or self.bar.get_opacity() == 0:
            self.position_summary()
        if not self.bar_window.get_visible():
            self.bar_window.set_visible(True)

    def on_summary_realize(self, *_):
        self.bar_window.get_surface().connect("layout", self.on_summary_layout)
        self.set_bar_input(self.expanded)

    def on_summary_layout(self, _surface, width, height):
        self.summary_size = (width, height)
        if not self.transitioning or self.bar.get_opacity() == 0:
            self.position_summary()

    def position_summary(self):
        edge = self.dock_position.edge
        inset = SUMMARY_GAP_PX
        if not self.persistent_reminder:
            inset += self.arrow_size[1] if edge in ("top", "bottom") else self.arrow_size[0]
        x, y = self.dock_position.origin(self.area_size, self.summary_size, inset)
        width, height = self.summary_size
        area_width, area_height = self.area_size
        margins = {
            "top": {"top": y, "left": x},
            "bottom": {"bottom": max(0, area_height - height - y), "left": x},
            "left": {"left": x, "top": y},
            "right": {"right": max(0, area_width - width - x), "top": y},
        }[edge]
        for name in INWARD_DIRECTION:
            anchor = getattr(LayerShell.Edge, name.upper())
            anchored = name in margins
            margin = margins.get(name, 0)
            if LayerShell.get_anchor(self.bar_window, anchor) != anchored:
                LayerShell.set_anchor(self.bar_window, anchor, anchored)
            if LayerShell.get_margin(self.bar_window, anchor) != margin:
                LayerShell.set_margin(self.bar_window, anchor, margin)

    def move_arrow(self, origin):
        if origin != self.arrow_origin:
            self.arrow_origin = origin
            self.arrow_area.move(self.arrow, *origin)

    def begin_drag(self, _gesture, x, y):
        if self.disposed or self.transitioning or self.persistent_reminder or self.arrow_origin is None:
            return
        self.drag_pointer = (x, y)
        self.drag_origin = self.arrow_origin
        self.cancel_collapse()
        # Keep pointer focus within the work area while the button is down.
        # Some compositors otherwise break the gesture when the cursor moves
        # outside the previous input region before the next layout.
        self.set_arrow_input(True)
        # Changing a layer's keyboard mode can interrupt an active pointer
        # gesture on Hyprland. Restore that mode once the gesture finishes.
        self.set_bar_input(False, update_keyboard=False)
        self.expanded = False
        self.update_arrow_icon()
        self.stop_fade()
        # Hide the content without resizing or unmapping its layer.
        self.bar.set_opacity(0)

    def update_drag(self, gesture, dx, dy):
        if self.disposed or self.drag_origin is None:
            return
        if not self.dragging:
            x, y = self.drag_pointer
            if not self.drag_check_threshold(round(x), round(y), round(x + dx), round(y + dy)):
                return
            if not gesture.set_state(Gtk.EventSequenceState.CLAIMED):
                return
            self.dragging = True
            self.arrow.set_cursor_from_name("grabbing")
        x, y = self.drag_origin
        self.move_arrow(keep_inside((x + dx, y + dy), self.area_size, self.arrow_size))

    def end_drag(self, _gesture, dx, dy):
        if self.disposed or not self.dragging:
            self.cancel_drag()
            return
        x, y = self.drag_origin
        pointer_x, pointer_y = self.drag_pointer
        previous_edge = self.dock_position.edge
        self.arrow.remove_css_class(previous_edge)
        self.dock_position = self.dock_position.snap(
            (x + dx, y + dy), self.area_size, self.arrow_size, normalize=self.owner.normalize_widget_snap
        )
        self.owner.widget_position = self.dock_position
        edge = self.dock_position.edge
        self.arrow.add_css_class(edge)
        if (previous_edge in ("left", "right")) != (edge in ("left", "right")):
            # GTK recalculates the transposed CSS size on the next layout.
            self.arrow_size = self.arrow_size[::-1]
        self.update_arrow_icon()
        x, y = self.dock_position.origin(self.area_size, self.arrow_size)
        width, height = self.arrow_size
        self.require_fresh_hover = x <= pointer_x + dx < x + width and y <= pointer_y + dy < y + height
        self.cancel_drag()

    def cancel_drag(self, *_):
        if self.drag_origin is None:
            return
        self.drag_origin = None
        self.drag_pointer = None
        was_dragging = self.dragging
        self.dragging = False
        if self.disposed or self.transitioning or self.persistent_reminder:
            return
        if was_dragging:
            self.arrow.set_cursor_from_name("grab")
            self.move_arrow(self.dock_position.origin(self.area_size, self.arrow_size))
            self.position_summary()
        self.set_arrow_input(True)
        self.set_bar_input(self.expanded)
        if self.expanded and not (self.pointer_windows or self.focus_windows):
            self.schedule_collapse()

    def update_arrow_icon(self):
        directions = OUTWARD_DIRECTION if self.expanded else INWARD_DIRECTION
        direction = directions[self.dock_position.edge]
        icon_direction = {"left": "start", "right": "end"}.get(direction, direction)
        self.arrow.set_icon_name(f"pan-{icon_direction}-symbolic")

    def add_controllers(self, window, root, name):
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self.pointer_enter(name))
        motion.connect("leave", lambda *_: self.pointer_leave(name))
        root.add_controller(motion)
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: self.focus_changed(window, name))
        focus.connect("leave", lambda *_: self.focus_leave(name))
        root.add_controller(focus)
        window.connect("notify::focus-visible", lambda *_: self.focus_changed(window, name))
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.key_pressed, name)
        root.add_controller(keys)

    def set_bar_input(self, enabled, *, update_keyboard=True):
        surface = self.bar_window.get_surface()
        if surface is not None:
            surface.set_input_region(None if enabled else cairo.Region())
        if update_keyboard:
            mode = LayerShell.KeyboardMode.ON_DEMAND if enabled else LayerShell.KeyboardMode.NONE
            if LayerShell.get_keyboard_mode(self.bar_window) != mode:
                LayerShell.set_keyboard_mode(self.bar_window, mode)

    def set_arrow_input(self, enabled):
        surface = self.get_surface()
        if surface is not None:
            if enabled and self.drag_origin is not None:
                region = None
            elif enabled and self.arrow_origin is not None:
                region = cairo.Region(cairo.RectangleInt(*self.arrow_origin, *self.arrow_size))
            else:
                region = cairo.Region()
            surface.set_input_region(region)
        mode = LayerShell.KeyboardMode.ON_DEMAND if enabled else LayerShell.KeyboardMode.NONE
        if LayerShell.get_keyboard_mode(self) != mode:
            LayerShell.set_keyboard_mode(self, mode)

    def set_expanded(self, expanded):
        if self.disposed or self.transitioning or self.persistent_reminder or self.drag_origin is not None or expanded == self.expanded:
            return
        self.expanded = expanded
        self.update_arrow_icon()
        self.set_bar_input(expanded)
        self.fade_to(1.0 if expanded else 0.0)

    def stop_fade(self):
        if self.fade_id:
            self.bar_window.remove_tick_callback(self.fade_id)
            self.fade_id = 0
        self.fade_complete = None

    def fade_to(self, opacity, complete=None):
        self.stop_fade()
        self.fade_complete = complete
        self.fade_start_opacity = self.bar.get_opacity()
        self.fade_target_opacity = opacity
        self.fade_started_us = None
        self.fade_id = self.bar_window.add_tick_callback(self.fade_frame)

    def enter_persistent(self, *_, keyboard=False):
        if self.disposed or self.persistent_reminder or self.transitioning or self.dragging:
            return
        self.persistent_reminder = True
        self.focus_reminder_controls = keyboard
        self.begin_mode_transition()
        self.set_arrow_input(False)
        self.set_focus_visible(False)
        # Top-level opacity is not a reliable hide for native layer surfaces.
        # Unmap the arrow once per mode change; retain its configured height.
        self.set_visible(False)
        generation = self.transition_generation
        self.fade_to(0.0, lambda: self.reposition_mode(generation))

    def return_to_hover(self, *_):
        if self.disposed or not self.persistent_reminder or self.transitioning:
            return
        self.persistent_reminder = False
        self.begin_mode_transition()
        self.bar_window.set_focus_visible(False)
        generation = self.transition_generation
        self.fade_to(0.0, lambda: self.reposition_mode(generation))

    def begin_mode_transition(self):
        self.transition_generation += 1
        self.transitioning = True
        self.cancel_collapse()
        self.pointer_windows.clear()
        self.focus_windows.clear()
        self.set_bar_input(False)

    def reposition_mode(self, generation):
        if self.disposed or generation != self.transition_generation:
            return
        # Resize/reanchor only while completely transparent, then wait for stable
        # allocations before fading in. The summary itself is never remapped.
        self.minimize_button.set_visible(self.persistent_reminder)
        self.position_summary()
        if not self.persistent_reminder:
            self.expanded = False
            self.update_arrow_icon()
            self.set_visible(True)
            self.set_arrow_input(True)
        self.settle_started_us = None
        self.settle_size = None
        self.settle_stable_frames = 0
        self.settle_id = self.bar_window.add_tick_callback(self.settle_layout, generation)

    def settle_layout(self, _widget, clock, generation):
        if self.disposed or generation != self.transition_generation:
            self.settle_id = 0
            return GLib.SOURCE_REMOVE
        now_us = clock.get_frame_time()
        if self.settle_started_us is None:
            self.settle_started_us = now_us
        size = (self.bar_window.get_width(), self.bar_window.get_height())
        self.settle_stable_frames = self.settle_stable_frames + 1 if size == self.settle_size else 0
        self.settle_size = size
        if min(size) <= 0 or self.settle_stable_frames < 2 or now_us - self.settle_started_us < LAYOUT_SETTLE_SECONDS * 1000000:
            return GLib.SOURCE_CONTINUE
        self.settle_id = 0
        self.transitioning = False
        if self.persistent_reminder:
            self.expanded = True
            self.set_bar_input(True)
            if self.focus_reminder_controls:
                self.bar_window.present()
                self.bar_window.set_focus_visible(True)
                self.pause_button.grab_focus()
            self.fade_to(1.0)
        else:
            # If revealing the arrow put it under the cursor, require leaving
            # it first; an ordinary later hover still opens it immediately.
            self.require_fresh_hover = "arrow" in self.pointer_windows
            self.pointer_windows.clear()
            self.focus_windows.clear()
        return GLib.SOURCE_REMOVE

    def fade_frame(self, _widget, clock):
        if self.disposed:
            self.fade_id = 0
            return GLib.SOURCE_REMOVE
        now_us = clock.get_frame_time()
        if self.fade_started_us is None:
            self.fade_started_us = now_us
        fraction = min(1.0, (now_us - self.fade_started_us) / (FADE_DURATION_SECONDS * 1000000))
        eased = fraction * fraction * (3 - 2 * fraction)
        self.bar.set_opacity(self.fade_start_opacity + (self.fade_target_opacity - self.fade_start_opacity) * eased)
        if fraction >= 1:
            self.fade_id = 0
            complete = self.fade_complete
            self.fade_complete = None
            if complete is not None:
                complete()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def cancel_collapse(self):
        if self.collapse_id:
            GLib.source_remove(self.collapse_id)
            self.collapse_id = 0

    def pointer_enter(self, name="arrow"):
        self.pointer_windows.add(name)
        if self.transitioning or self.persistent_reminder or self.require_fresh_hover or self.dragging:
            return
        self.cancel_collapse()
        self.set_expanded(True)

    def pointer_leave(self, name="arrow"):
        self.pointer_windows.discard(name)
        if name == "arrow":
            self.require_fresh_hover = False
        self.schedule_collapse()

    def focus_changed(self, window, name):
        # Mouse-assigned focus cannot hold the bar open after leaving it.
        if window.get_focus_visible() and window.get_focus() is not None:
            self.focus_windows.add(name)
            self.cancel_collapse()
            self.set_expanded(True)
        else:
            self.focus_leave(name)

    def focus_leave(self, name):
        self.focus_windows.discard(name)
        self.schedule_collapse()

    def schedule_collapse(self):
        self.cancel_collapse()
        if self.transitioning or self.persistent_reminder or self.drag_origin is not None:
            return
        self.collapse_id = GLib.timeout_add(LEAVE_GRACE_MS, self.collapse)

    def collapse(self):
        self.collapse_id = 0
        if not self.persistent_reminder and not self.transitioning and not (self.pointer_windows or self.focus_windows):
            self.set_expanded(False)
        return GLib.SOURCE_REMOVE

    def key_pressed(self, _controller, keyval, _keycode, _state, name):
        if keyval == Gdk.KEY_Escape:
            self.owner.restore_main()
            return True
        if name == "arrow" and keyval in (Gdk.KEY_Return, Gdk.KEY_space):
            self.enter_persistent(keyboard=True)
            return True
        inward_key = getattr(Gdk, f"KEY_{INWARD_DIRECTION[self.dock_position.edge].capitalize()}")
        if name == "arrow" and keyval in (inward_key, Gdk.KEY_Tab):
            self.set_expanded(True)
            self.bar_window.present()
            self.bar_window.set_focus_visible(True)
            self.pause_button.grab_focus()
            return True
        return False

    def update(self):
        summary = timer_summary(self.owner.timer)
        self.state_label.set_text(f"{summary.phase} · {summary.clock}")
        self.detail_label.set_text(summary.detail)
        self.pause_button.set_label(summary.action)
        for window in (self, self.bar_window):
            window.remove_css_class("rest")
            if not self.owner.timer.is_work:
                window.add_css_class("rest")
        self.arrow.set_tooltip_text(f"{summary.phase} · {summary.clock} · {summary.detail}\nHover to show the timer or drag to move it")

    def on_close(self, *_):
        self.owner.restore_main()
        return True

    def dispose_widget(self):
        self.disposed = True
        self.transition_generation += 1
        self.cancel_collapse()
        if self.settle_id:
            self.bar_window.remove_tick_callback(self.settle_id)
            self.settle_id = 0
        self.stop_fade()
        self.bar_window.destroy()
        self.destroy()
