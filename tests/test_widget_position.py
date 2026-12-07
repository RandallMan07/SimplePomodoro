import unittest

from simplepomodoro.widget_position import DockPosition, keep_inside


class WidgetPositionTests(unittest.TestCase):
    area = (1280, 873)
    arrow = (46, 24)
    summary = (280, 62)

    def test_arrow_starts_in_top_center(self):
        self.assertEqual(DockPosition().origin(self.area, self.arrow), (617, 0))

    def test_release_snaps_to_nearest_edge_and_preserves_along_edge_position(self):
        for origin, expected_edge, expected_origin in (
            ((240, 32), "top", (240, 0)),
            ((1160, 550), "right", (1234, 550)),
            ((850, 804), "bottom", (850, 849)),
            ((48, 320), "left", (0, 320)),
        ):
            with self.subTest(edge=expected_edge):
                position = DockPosition().snap(origin, self.area, self.arrow)
                self.assertEqual(position.edge, expected_edge)
                self.assertEqual(position.origin(self.area, self.arrow), expected_origin)

    def test_summary_opens_inward_and_stays_inside_the_corner(self):
        cases = (
            ("top", 0.02, (0, 30)),
            ("right", 0.02, (948, 0)),
            ("bottom", 0.98, (1000, 781)),
            ("left", 0.98, (52, 811)),
        )
        for edge, fraction, expected_origin in cases:
            with self.subTest(edge=edge):
                inset = (self.arrow[1] if edge in ("top", "bottom") else self.arrow[0]) + 6
                position = DockPosition(edge, fraction)
                self.assertEqual(position.origin(self.area, self.summary, inset), expected_origin)

    def test_corner_tie_preserves_current_edge(self):
        self.assertEqual(DockPosition("right").snap((5000, -50), self.area, self.arrow).edge, "right")

    def test_fraction_scales_to_a_different_work_area(self):
        position = DockPosition("left", 0.75)
        self.assertEqual(position.origin((1080, 1800), self.arrow), (0, 1338))

    def test_arrow_cannot_be_dragged_past_the_usable_bounds(self):
        self.assertEqual(keep_inside((-30, 2000), self.area, self.arrow), (0, 849))
