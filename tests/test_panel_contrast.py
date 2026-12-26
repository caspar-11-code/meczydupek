"""Kontrast kolorów panelu wg WCAG 2.1 AA w obu motywach: tekst ≥ 4,5:1, ramki pól i fokus ≥ 3:1."""

import re
from pathlib import Path

import pytest

from app.config import ICONS

CSS = (Path(__file__).resolve().parents[1] / "app" / "panel" / "static" / "panel.css").read_text(encoding="utf-8")


def block(selector: str) -> dict[str, str]:
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\n\}", CSS, re.S)
    assert match, selector
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", match.group(1)))


LIGHT = block(":root")
DARK = {**LIGHT, **block(':root[data-theme="dark"]')}


def rgb(value: str, under: tuple[int, int, int] | None = None) -> tuple[int, int, int]:
    value = value.strip()
    if value.startswith("#"):
        digits = value[1:] if len(value) == 7 else "".join(c * 2 for c in value[1:])
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b, a = map(float, re.match(r"rgba\(([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)\)", value).groups())
    return tuple(round(a * c + (1 - a) * u) for c, u in zip((r, g, b), under, strict=True))


def luminance(color) -> float:
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = map(channel, color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_dark_theme_is_the_same_in_both_places():
    """Ciemny motyw wg systemu i wybrany przełącznikiem – te same kolory."""
    media = re.search(r'@media \(prefers-color-scheme: dark\) \{\s*:root:not\(\[data-theme="light"\]\) \{(.*?)\n  \}', CSS, re.S)
    assert media and dict(re.findall(r"--([\w-]+):\s*([^;]+);", media.group(1))) == block(':root[data-theme="dark"]')


@pytest.mark.parametrize("name,palette", [("light", LIGHT), ("dark", DARK)])
def test_contrast_aa(name, palette):
    surface = rgb(palette["surface"])

    def color(key):
        return rgb(palette[key], surface)

    problems = []

    def need(fg, bg, minimum, fg_value=None, bg_value=None):
        value = ratio(fg_value or color(fg), bg_value or color(bg))
        if value < minimum:
            problems.append(f"{name}: {fg} na {bg} = {value:.2f}:1 (min {minimum})")

    for bg in ("bg", "surface", "surface-2"):
        for fg in ("text", "muted", "dim", "accent-text", "ok", "warn", "err", "info"):
            need(fg, bg, 4.5)
        need("field-line", bg, 3.0)
        need("accent", bg, 3.0)  # obwódka fokusu
    for tone in ("ok", "warn", "err", "info"):
        need(tone, f"{tone}-soft", 4.5)
        need("text", f"{tone}-soft", 4.5)
    need("accent-text", "accent-soft", 4.5)
    need("on-accent", "accent", 4.5)
    need("on-accent", "accent-hover", 4.5)
    need("on-amber", "amber", 4.5)
    need("top-text", "top-bg", 4.5)
    need("top-dim", "top-bg", 4.5)
    assert not problems, problems


def test_fixed_colors():
    """Kolory stałe (odznaki, lewa część ekranu logowania – zawsze ciemna)."""
    assert ratio(rgb("#062b14"), rgb("#4ade80")) >= 4.5  # odznaka live
    assert ratio(rgb("#141833"), rgb("#e8eaf6")) >= 4.5  # odznaka demo
    for fg in ("#e8eaf6", "#b9bedb", "#ffffff", "#b0a6ff", "#c3c8e3", "#dfe2f3"):
        assert ratio(rgb(fg), rgb("#141931")) >= 4.5, fg
    # obwódka fokusu na górnym pasku (oba motywy) i na lewej części logowania
    assert ".top :focus-visible, .auth-brand :focus-visible { outline-color: #b0a6ff; }" in CSS
    for bg in (LIGHT["top-bg"], DARK["top-bg"], "#141931"):
        assert ratio(rgb("#b0a6ff"), rgb(bg)) >= 3.0


def test_no_external_resources_and_visible_focus():
    own = re.findall(r'url\("ikona-(\w+)\.svg"\)', CSS)  # ikony bota z katalogu static
    assert set(own) == set(ICONS)
    assert len(re.findall(r"url\((?!['\"]?data:)", CSS)) == len(own)
    assert "@import" not in CSS and "@font-face" not in CSS
    assert ":focus-visible" in CSS
