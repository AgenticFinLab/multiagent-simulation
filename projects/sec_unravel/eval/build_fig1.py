"""Render Figure 1 vector PDF and high-DPI PNG from HTML/SVG master.

Uses headless Chromium via Playwright to export an exact-cropped publication
vector PDF and 3x Retina PNG for the SEC-Unravel Hero visual abstract.
"""

import logging
import pathlib
import argparse

from playwright.sync_api import sync_playwright


DEFAULT_HTML = pathlib.Path("papers/sec-omission/figures/fig1_hero.html")
DEFAULT_PDF = pathlib.Path("papers/sec-omission/figures/fig1_hero.pdf")
DEFAULT_PNG = pathlib.Path("papers/sec-omission/figures/fig1_hero.png")
CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 580


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for Figure 1 rendering."""
    parser = argparse.ArgumentParser(
        description="Render Figure 1 HTML/SVG hero diagram to PDF and PNG."
    )
    parser.add_argument(
        "--html",
        type=pathlib.Path,
        default=DEFAULT_HTML,
        help="Input HTML/SVG master path.",
    )
    parser.add_argument(
        "--pdf",
        type=pathlib.Path,
        default=DEFAULT_PDF,
        help="Output vector PDF path.",
    )
    parser.add_argument(
        "--png",
        type=pathlib.Path,
        default=DEFAULT_PNG,
        help="Output high-DPI PNG path.",
    )
    return parser


def render_hero(
    html_path: pathlib.Path,
    pdf_path: pathlib.Path,
    png_path: pathlib.Path,
) -> None:
    """Render HTML hero template to exact-sized vector PDF and 3x PNG.

    :param html_path: Source HTML/SVG file path.
    :param pdf_path: Destination vector PDF file path.
    :param png_path: Destination 3x high-DPI PNG file path.

    Saved output layout:
        papers/sec-omission/figures/
        |-- fig1_hero.pdf
        `-- fig1_hero.png
    """
    abs_html = html_path.resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    uri = abs_html.as_uri()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        context = browser.new_context(
            viewport={"width": CANVAS_WIDTH, "height": CANVAS_HEIGHT},
            device_scale_factor=3,
        )
        page = context.new_page()
        page.goto(uri, wait_until="networkidle")
        page.screenshot(
            path=str(png_path),
            clip={"x": 0, "y": 0, "width": CANVAS_WIDTH, "height": CANVAS_HEIGHT},
        )
        page.pdf(
            path=str(pdf_path),
            width=f"{CANVAS_WIDTH}px",
            height=f"{CANVAS_HEIGHT}px",
            print_background=True,
            margin={"top": "0px", "right": "0px", "bottom": "0px", "left": "0px"},
        )
        browser.close()

    logging.info("Rendered Hero PDF: %s", str(pdf_path))
    logging.info("Rendered Hero PNG: %s", str(png_path))


def main() -> None:
    """Parse arguments and execute Hero Figure 1 rendering."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    render_hero(args.html, args.pdf, args.png)


if __name__ == "__main__":
    main()
