"""Application preferences and an interactive preview of widget snapping."""
import math
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk
from .theme import rgb

PREVIEW_TAB_SIZE = (46, 24)  # Original tab footprint in logical pixels.
DEFAULT_MONITOR_SIZE = (1920, 1080)
PREVIEW_PADDING_PX = 12
KEY_STEP = 0.04


class SnapPreview(Gtk.Box):
    def __init__(self, owner):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
        self.owner = owner
        self.area_size = None
        self.canvas = Gtk.DrawingArea(content_height=172, hexpand=True, focusable=True)
        self.canvas.set_draw_func(self.draw)
        self.canvas.update_property(
            [Gtk.AccessibleProperty.LABEL, Gtk.AccessibleProperty.DESCRIPTION],
            ["Test drop position", "Use the arrow keys to move the test point."],
        )
        self.canvas.connect("notify::has-focus", lambda *_: self.canvas.queue_draw())
        self.append(self.canvas)

        self.result = Gtk.Label(xalign=0, wrap=True)
        self.result.add_css_class("heading")
        self.append(self.result)
        instructions = Gtk.Label(
            label="Move the test point in this preview with the pointer or arrow keys.",
            xalign=0, wrap=True,
        )
        instructions.add_css_class("dim-label")
        self.append(instructions)

        drag = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        drag.connect("drag-begin", self.begin_drag)
        drag.connect("drag-update", self.move_drag)
        self.canvas.add_controller(drag)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.move_key)
        self.canvas.add_controller(keys)
        self.set_area_size(DEFAULT_MONITOR_SIZE)

    def tab_size(self):
        if self.owner.widget_position.edge in ("left", "right"):
            return PREVIEW_TAB_SIZE[::-1]
        return PREVIEW_TAB_SIZE

    def set_area_size(self, size):
        if size != self.area_size:
            self.area_size = size
            width, height = size
            tab_width, tab_height = self.tab_size()
            # Pick an example between the two edge boundaries on nonsquare displays.
            longer_gap = 0.20
            shorter_gap = min(0.28, longer_gap * (1 + max(width / height, height / width)) / 2)
            gap_x, gap_y = (longer_gap, shorter_gap) if width >= height else (shorter_gap, longer_gap)
            self.point = (gap_x + tab_width / (2 * width), gap_y + tab_height / (2 * height))
        self.update_selection()

    def update_selection(self):
        width, height = self.area_size
        tab_width, tab_height = self.tab_size()
        point_x, point_y = self.point
        self.selection = self.owner.widget_position.snap(
            (point_x * width - tab_width / 2, point_y * height - tab_height / 2),
            self.area_size, (tab_width, tab_height), normalize=self.owner.normalize_widget_snap,
        )
        self.result.set_text(f"Snaps to the {self.selection.edge} edge")
        self.canvas.queue_draw()

    def screen_transform(self, available_width, available_height):
        width, height = self.area_size
        scale = min(max(1, available_width - 2 * PREVIEW_PADDING_PX) / width,
                    max(1, available_height - 2 * PREVIEW_PADDING_PX) / height)
        return (available_width - width * scale) / 2, (available_height - height * scale) / 2, scale

    def set_point(self, x, y):
        self.point = (max(0, min(1, x)), max(0, min(1, y)))
        self.update_selection()

    def point_at_pointer(self, x, y):
        left, top, scale = self.screen_transform(self.canvas.get_width(), self.canvas.get_height())
        width, height = self.area_size
        self.set_point((x - left) / (width * scale), (y - top) / (height * scale))

    def begin_drag(self, _gesture, x, y):
        self.canvas.grab_focus()
        self.point_at_pointer(x, y)

    def move_drag(self, gesture, dx, dy):
        started, x, y = gesture.get_start_point()
        if started:
            self.point_at_pointer(x + dx, y + dy)

    def move_key(self, _controller, key, _keycode, _state):
        direction = {
            Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
            Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1),
        }.get(key)
        if direction is None:
            return False
        dx, dy = direction
        x, y = self.point
        self.set_point(x + dx * KEY_STEP, y + dy * KEY_STEP)
        return True

    def draw(self, canvas, cr, available_width, available_height):
        palette = self.owner.palette
        left, top, scale = self.screen_transform(available_width, available_height)
        width, height = (extent * scale for extent in self.area_size)
        right, bottom = left + width, top + height
        cr.rectangle(left, top, width, height)
        cr.set_source_rgb(*rgb(palette.control))
        cr.fill_preserve()
        cr.set_source_rgb(*rgb(palette.muted))
        cr.set_line_width(1)
        cr.stroke()

        edge = self.selection.edge
        horizontal = edge in ("top", "bottom")
        tab_width, tab_height = PREVIEW_TAB_SIZE if horizontal else PREVIEW_TAB_SIZE[::-1]
        tab_x, tab_y = self.selection.origin(self.area_size, (tab_width, tab_height))
        snap_x, snap_y = left + (tab_x + tab_width / 2) * scale, top + (tab_y + tab_height / 2) * scale
        start, end = {
            "top": ((left, top), (right, top)),
            "right": ((right, top), (right, bottom)),
            "bottom": ((left, bottom), (right, bottom)),
            "left": ((left, top), (left, bottom)),
        }[edge]
        drop_x = left + self.point[0] * width
        drop_y = top + self.point[1] * height
        cr.set_source_rgb(*rgb(palette.foreground))
        cr.set_dash([3, 4])
        cr.move_to(drop_x, drop_y)
        cr.line_to(snap_x, snap_y)
        cr.stroke()
        cr.set_dash([])
        cr.arc(drop_x, drop_y, 4, 0, math.tau)
        cr.fill()
        cr.set_source_rgb(*rgb(palette.focus))
        cr.set_line_width(3)
        cr.move_to(*start)
        cr.line_to(*end)
        cr.stroke()
        marker_width, marker_height = (16, 8) if horizontal else (8, 16)
        cr.rectangle(snap_x - marker_width / 2, snap_y - marker_height / 2, marker_width, marker_height)
        cr.fill()
        if canvas.has_focus():
            cr.set_source_rgb(*rgb(palette.foreground))
            cr.set_line_width(1)
            cr.rectangle(left - 5, top - 5, width + 10, height + 10)
            cr.stroke()


class SettingsDialog(Adw.PreferencesDialog):
    def __init__(self, owner):
        super().__init__(title="Settings", search_enabled=False, content_width=520, content_height=505)
        self.owner = owner
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Compact widget")
        self.normalize_row = Adw.SwitchRow(
            title="Normalize snap distance",
            subtitle="Compare each gap as a percentage of the screen width or height.",
            active=owner.normalize_widget_snap,
        )
        group.add(self.normalize_row)
        page.add(group)
        preview_group = Adw.PreferencesGroup(title="Snap preview")
        self.preview = SnapPreview(owner)
        preview_group.add(self.preview)
        page.add(preview_group)
        self.add(page)
        self.normalize_row.connect("notify::active", self.normalization_changed)

    def normalization_changed(self, row, _property):
        self.owner.normalize_widget_snap = row.get_active()
        self.preview.update_selection()
        if not self.owner.save_settings():
            self.add_toast(Adw.Toast(title="Settings could not be saved"))

    def refresh_monitor(self):
        surface = self.owner.get_surface()
        monitor = self.owner.get_display().get_monitor_at_surface(surface) if surface is not None else None
        geometry = monitor.get_geometry() if monitor is not None else None
        size = ((geometry.width, geometry.height)
                if geometry is not None and min(geometry.width, geometry.height) > 0 else DEFAULT_MONITOR_SIZE)
        self.preview.set_area_size(size)
