"""Tests for multi-monitor & high-DPI (including 2560x1440) positioning and clamping."""

from __future__ import annotations

from global_rewriter.win32_dpi import (
    MonitorMetrics,
    compute_clamped_physical_pos,
    compute_right_of_selection_pos,
)


def test_icon_position_on_2560x1440_125_percent_dpi() -> None:
    metrics = MonitorMetrics(
        work_left=0, work_top=0, work_right=2560, work_bottom=1400, dpi=120
    )
    assert metrics.scale == 1.25

    x, y, w, h = compute_clamped_physical_pos(
        anchor_x=1000,
        anchor_y=600,
        logical_width=24,
        logical_height=24,
        metrics=metrics,
        offset_dp_x=12,
        offset_dp_y=12,
    )
    assert (w, h) == (30, 30)
    assert (x, y) == (1015, 615)


def test_popup_flips_inside_work_area_near_bottom_right_edge() -> None:
    metrics = MonitorMetrics(
        work_left=0, work_top=0, work_right=2560, work_bottom=1400, dpi=144
    )  # 150% DPI -> 420x300 becomes 630x450
    x, y, w, h = compute_clamped_physical_pos(
        anchor_x=2500,
        anchor_y=1350,
        logical_width=420,
        logical_height=300,
        metrics=metrics,
        offset_dp_x=10,
        offset_dp_y=14,
        margin_dp=8,
    )
    assert (w, h) == (630, 450)
    assert x >= metrics.work_left + 12
    assert y >= metrics.work_top + 12
    assert x + w <= metrics.work_right - 12
    assert y + h <= metrics.work_bottom - 12


def test_secondary_monitor_with_negative_coordinates() -> None:
    metrics = MonitorMetrics(
        work_left=-2560, work_top=0, work_right=0, work_bottom=1400, dpi=96
    )
    x, y, w, h = compute_clamped_physical_pos(
        anchor_x=-50,
        anchor_y=1380,
        logical_width=420,
        logical_height=300,
        metrics=metrics,
    )
    assert metrics.work_left + 8 <= x
    assert x + w <= metrics.work_right - 8
    assert metrics.work_top + 8 <= y
    assert y + h <= metrics.work_bottom - 8


def test_right_of_selection_placement_and_edge_flip() -> None:
    metrics = MonitorMetrics(
        work_left=0, work_top=0, work_right=2560, work_bottom=1400, dpi=120
    )  # 1.25x -> 38dp canvas becomes 48px, shadow pad 2dp -> 2px, gap 3dp -> (3-2)*1.25 = 1px

    # Standard mid-screen selection: badge visible left is 3dp right of text,
    # badge visible top (y + pad_px) aligns exactly with anchor_bottom_y (522)!
    x, y, w, h = compute_right_of_selection_pos(
        anchor_right_x=900,
        anchor_bottom_y=522,
        logical_width=38,
        logical_height=38,
        metrics=metrics,
        gap_dp_x=3,
        anchor_left_x=700,
        anchor_top_y=500,
        shadow_pad_dp=2,
    )
    pad_px = round(2 * 1.25)
    assert (w, h) == (48, 48)
    assert x == 900 + round((3 - 2) * 1.25)
    assert y + pad_px == 522

    # Near right edge & bottom edge of 2560x1400 monitor: flips cleanly left & above selection!
    fx, fy, fw, fh = compute_right_of_selection_pos(
        anchor_right_x=2540,
        anchor_bottom_y=1385,
        logical_width=38,
        logical_height=38,
        metrics=metrics,
        gap_dp_x=3,
        anchor_left_x=2300,
        anchor_top_y=1360,
        shadow_pad_dp=2,
    )
    assert fx == 2300 - round((3 - 2) * 1.25) - 48
    assert fy == 1360 - 48 + pad_px
