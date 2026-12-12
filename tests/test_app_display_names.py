"""Friendly application names instead of raw .exe file names."""
from tracker.categorizer import display_name


def test_known_apps_get_friendly_names():
    assert display_name("VALORANT-Win64-Shipping.exe") == "Valorant"
    assert display_name("Code.exe") == "Visual Studio Code"
    assert display_name("claude.exe") == "Claude"
    assert display_name("DigitalWellbeing.exe") == "Notch"


def test_unknown_apps_are_prettified_without_engine_suffixes():
    assert display_name("SomeGame-Win64-Shipping.exe") == "Somegame"
    assert display_name("my_cool_app.exe") == "My Cool App"
    assert not display_name("random-tool.exe").endswith(".exe")
