"""Ikona bota (cztery warianty) i ikony SVG panelu – w kodzie, bez czcionek ikon i bez zasobów z zewnątrz."""

from __future__ import annotations

from markupsafe import Markup

# Ikona bota w czterech wariantach; wybrany podaje `icon` w config.yaml (ekran „Wygląd”). To jedyne źródło rysunków.
# Po zmianie uruchom landing/ikona.py: rozłoży je do plików panelu, awatarów, strony produktu i publicznej kopii.
_BUBBLE = (
    "M32 11.5A18.5 18.5 0 0 1 32 48.5A18.5 18.5 0 0 1 23.6 46.5L15.9 49.9C14.4 50.6 12.9 49.1 13.5 47.6L16.2 40"
    "A18.5 18.5 0 0 1 32 11.5Z"
)
MARKS: dict[str, str] = {  # wnętrze kafelka 64×64; @ = przedrostek id gradientów
    # dymek wiadomości, który jest tarczą zegara; wskazówki układają się w ptaszek „zrobione”
    "clock": f'<g transform="matrix(1.08 0 0 1.08 -2.16 -1.85)"><path d="{_BUBBLE}" fill="url(#@-b)"/>'
             '<path d="M45.9 30h-2.6M32 43.9v-2.6M18.1 30h2.6" stroke="#c3b8ff" stroke-width="2.6" stroke-linecap="round"/>'
             '<path d="M32 16.1v3" stroke="#f29a1f" stroke-width="3.1" stroke-linecap="round"/>'
             '<path d="m25.4 28.7 6.2 5.6 7.9-10.9" fill="none" stroke="#3b25b0" stroke-width="5" stroke-linecap="round" '
             'stroke-linejoin="round"/></g>',
    # dzwonek w dymku
    "bell": f'<g transform="matrix(1.08 0 0 1.08 -2.16 -1.85)"><path d="{_BUBBLE}" fill="url(#@-b)"/>'
            '<g transform="matrix(.88 0 0 .88 3.84 2.92)"><path d="M32 15.6a2.9 2.9 0 0 0-2.9 2.9v.6c-4.3 1.2-7 5-7 9.6v5'
            'l-2.6 3.8c-.9 1.3 0 3 1.6 3h21.8c1.6 0 2.5-1.7 1.6-3l-2.6-3.8v-5c0-4.6-2.7-8.4-7-9.6v-.6A2.9 2.9 0 0 0 32 15.6Z" '
            'fill="#3b25b0"/><path d="M28 42.5a4.1 4.1 0 0 0 8 0Z" fill="#f29a1f"/></g></g>',
    # kartka z kalendarza, która jest dymkiem
    "calendar": '<g transform="translate(0 1.4)"><path d="M19.5 13.5h25a7 7 0 0 1 7 7v19a7 7 0 0 1-7 7H28.4l-8.6 6.9'
                'c-1.3 1-3.2.1-3.2-1.5v-5.9a7 7 0 0 1-4.1-6.5v-19a7 7 0 0 1 7-7Z" fill="url(#@-b)"/>'
                '<path d="M12.5 24.6v-4.1a7 7 0 0 1 7-7h25a7 7 0 0 1 7 7v4.1Z" fill="#c3b8ff"/>'
                '<path d="M23 9.8v7M41 9.8v7" stroke="#2b1a8c" stroke-width="4.6" stroke-linecap="round"/>'
                '<path d="m24 35.4 5.8 5.5 10.6-11" fill="none" stroke="#f29a1f" stroke-width="5.4" stroke-linecap="round" '
                'stroke-linejoin="round"/></g>',
    # dzięcioł z dymka: stuka, aż zrobisz
    "woodpecker": '<g transform="matrix(.95 0 0 .95 -4.1 5.8)"><path d="M17.5 19.5C15.5 11 20.5 5 29.5 4.5c-1.7 1.8-2.2 3.5'
                  '-1.9 5C32 6 38.2 5.9 42.7 8.7c-2.6.3-4.2 1.2-5 2.6 3.5.8 6 2.6 7.7 5.3Z" fill="#ffb547"/>'
                  f'<path d="{_BUBBLE}" fill="url(#@-b)"/><path d="M48.6 22.6 63 29.3c1.3.6 1.3 2.4 0 3l-14.1 5.4'
                  'c1.7-4.9 1.6-10.4-.3-15.1Z" fill="#ffb547"/><path d="M50 30.8h11.5" stroke="#c97a10" stroke-width="1.7" '
                  'stroke-linecap="round"/><circle cx="39" cy="27.8" r="5.4" fill="#2b1a8c"/><circle cx="41" cy="26" r="1.7" '
                  'fill="#fff"/><path d="m31.6 20.2 13 3.2" stroke="#2b1a8c" stroke-width="3.4" stroke-linecap="round"/>'
                  '<path d="M17.5 33.5c4.5 4.5 12 6.5 20.5 5" fill="none" stroke="#c3b8ff" stroke-width="4" '
                  'stroke-linecap="round"/></g>',
}


def mark(uid: str, radius: float = 15, name: str = "clock") -> str:
    """Wnętrze SVG 64×64. `uid` – przedrostek id gradientów (inny dla każdego znaku na stronie), `radius` 0 – pełny kwadrat."""
    return (
        f'<defs><linearGradient id="{uid}-a" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8e7bff"/>'
        f'<stop offset="1" stop-color="#4f37d4"/></linearGradient><linearGradient id="{uid}-b" x1="0" y1="0" x2=".6" y2="1">'
        '<stop offset=".45" stop-color="#fff"/><stop offset="1" stop-color="#e9e4ff"/></linearGradient></defs>'
        f'<rect width="64" height="64" rx="{radius}" fill="url(#{uid}-a)"/>' + MARKS[name].replace("@", uid)
    )


def mark_svg(name: str = "clock", uid: str = "m", radius: float = 15) -> str:
    """Cały plik SVG wariantu (static/ikona-<wariant>.svg)."""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{mark(uid, radius, name)}</svg>'


# Ikony 24×24, obrys 2 px (currentColor) – dziedziczą kolor tekstu, więc działają w obu motywach.
ICONS: dict[str, str] = {
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/>'
                 '<rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "tasks": '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1.5 1.5L7.5 5M3.5 12l1.5 1.5L7.5 11"/>'
             '<circle cx="5" cy="18" r="1.4"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M10.6 5.1A9.7 9.7 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-2.6 3.5M6.4 6.4C3.6 8.2 2 12 2 12s3.5 7 10 7'
               'c1.8 0 3.4-.5 4.7-1.3"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/><path d="m3 3 18 18"/>',
    "toggle": '<rect x="2" y="6" width="20" height="12" rx="6"/><circle cx="16" cy="12" r="3"/>',
    "calendar": '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M16 2v4M8 2v4M3 10h18M8 15h4"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "people": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8"/>'
              '<path d="M18 14.2a6.5 6.5 0 0 1 3.5 5.8"/>',
    "spark": '<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><path d="m12 7 1.6 3.4L17 12l-3.4 1.6L12 17l-1.6-3.4L7 12l3.4-1.6z"/>',
    "book": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M9 7h7M9 11h5"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.1 0l3-3a5 5 0 0 0-7.1-7.1l-1.2 1.2"/>'
            '<path d="M14 11a5 5 0 0 0-7.1 0l-3 3a5 5 0 0 0 7.1 7.1l1.2-1.2"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18c1.5 0 2.1-1.2 1.6-2.4-.6-1.5.3-2.9 2-2.9H18a3 3 0 0 0 3-3C21 7 17 3 12 3z"/>'
               '<path d="M7.4 12.2h.01M9.4 7.9h.01M14.4 7.5h.01"/>',
    "download": '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 20h16"/>',
    "upload": '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 20h16"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "file": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    "close": '<path d="M18 6 6 18M6 6l12 12"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2'
           'M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "check-circle": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "alert": '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
             '<path d="M12 9v4M12 17h.01"/>',
    "error": '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/><path d="m9 12 2 2 4-4"/>',
    "server": '<rect x="3" y="3" width="18" height="8" rx="2"/><rect x="3" y="13" width="18" height="8" rx="2"/>'
              '<path d="M7 7h.01M7 17h.01"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
    "key": '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.3-9.3M17 6l3 3M14.5 8.5l2 2"/>',
    "filter": '<path d="M3 4h18l-7 8.5V19l-4 2v-8.5z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "arrow-right": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "arrow-left": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "external": '<path d="M15 3h6v6M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    "inbox": '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"/>',
    "archive": '<path d="M3 4h18v4H3z"/><path d="M5 8v11a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8"/><path d="M10 12h4"/>',
    "pause": '<circle cx="12" cy="12" r="9"/><path d="M10 9v6M14 9v6"/>',
    "play": '<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/>',
    "move": '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 10h18M10 15h6M13 12l3 3-3 3"/>',
    "bot": '<rect x="4" y="7" width="16" height="13" rx="3"/><path d="M12 7V3M9 13h.01M15 13h.01M9 17h6"/>',
}


def icon(name: str, cls: str = "", size: int = 18) -> Markup:
    body = ICONS.get(name, ICONS["info"])
    extra = f" {cls}" if cls else ""
    return Markup(
        f'<svg class="ic{extra}" viewBox="0 0 24 24" width="{size}" height="{size}" aria-hidden="true" focusable="false" '
        f'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def logo(size: int = 30) -> Markup:
    """Wybrana ikona bota. Rysunek i rozmiar daje panel.css: wariant z data-icon na <html>, więc zmienia się wszędzie naraz."""
    return Markup(f'<span class="logo-mark logo-{size}" aria-hidden="true"></span>')
