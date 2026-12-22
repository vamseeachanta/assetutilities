"""Check the gallery arithmetic on every PR without building the full site."""

from scripts import build_gallery
from tests.gallery_checks import (
    check_additional_calculations,
    check_fatigue,
    check_pipeline,
    check_units,
)


def test_pipeline_hand_calculation():
    check_pipeline(build_gallery.pipeline_page().results)


def test_fatigue_hand_calculation():
    check_fatigue(build_gallery.fatigue_page().results)


def test_units_hand_calculation():
    check_units(build_gallery.units_page().results)


def test_additional_calculations_by_hand():
    check_additional_calculations(
        build_gallery.riser_page().results,
        build_gallery.wellhead_page().results,
        build_gallery.cost_page().results,
    )
