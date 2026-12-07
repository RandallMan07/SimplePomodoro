"""Position the arrow and summary within a monitor's usable area."""
from dataclasses import dataclass


def keep_inside(origin, area_size, widget_size):
    return tuple(
        max(0, min(round(position), available - extent))
        for position, available, extent in zip(origin, area_size, widget_size)
    )


@dataclass(frozen=True)
class DockPosition:
    edge: str = "top"
    fraction: float = 0.5

    def origin(self, area_size, widget_size, inset=0):
        area_width, area_height = area_size
        width, height = widget_size
        if self.edge in ("top", "bottom"):
            x = self.fraction * area_width - width / 2
            y = inset if self.edge == "top" else area_height - height - inset
        else:
            x = inset if self.edge == "left" else area_width - width - inset
            y = self.fraction * area_height - height / 2
        return keep_inside((x, y), area_size, widget_size)

    def snap(self, origin, area_size, widget_size, *, normalize=True):
        area_width, area_height = area_size
        width, height = widget_size
        x, y = keep_inside(origin, area_size, widget_size)
        gaps = {
            "top": y,
            "right": area_width - x - width,
            "bottom": area_height - y - height,
            "left": x,
        }
        # Compare gaps in a unit square before positioning in logical pixels.
        if normalize:
            for edge in gaps:
                gaps[edge] /= area_height if edge in ("top", "bottom") else area_width
        edge = min(gaps, key=lambda edge: (gaps[edge], edge != self.edge))
        fraction = (x + width / 2) / area_width if edge in ("top", "bottom") else (y + height / 2) / area_height
        return DockPosition(edge, fraction)
