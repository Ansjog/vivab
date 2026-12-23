"""Make the pictures for notifications from the drawings of the containers.

Phones don't show SVG files in a notification, so these are PNG files.
"""

from pathlib import Path
import subprocess
import tempfile

IMAGES = Path(__file__).parent.parent / "custom_components/vivab/frontend/images"
# Phones show a small square, so the containers fill a square picture.
SIZE = 800
# Where the containers are in their drawings, which are 128 wide and high.
CENTER_X, CENTER_Y = 64, 67
# How far apart two containers stand. Less than their width, so they overlap.
STEP = 56

PICTURES = {
    "notis-mat-rest": ["bin-green", "bin-brown"],
    "notis-rest": ["bin-green"],
    "notis-mat": ["bin-brown"],
    "notis-fyrfack-1": ["four-compartment-1"],
    "notis-fyrfack-2": ["four-compartment-2"],
    "notis-fyrfack-1-2": ["four-compartment-1", "four-compartment-2"],
    "notis-slam": ["septic-tank"],
}


def scene(names: list[str]) -> str:
    """Return the drawings close together on a plain background."""
    step = STEP if len(names) > 1 else 0
    side = 112 + step * 0.52
    parts = []
    for index, name in enumerate(names):
        drawing = (IMAGES / f"{name}.svg").read_text(encoding="utf-8")
        inner = drawing[drawing.index(">") + 1 : drawing.rindex("</svg>")]
        # Shapes that are reused by ID must not mix between the drawings.
        inner = (
            inner.replace('id="', f'id="p{index}-')
            .replace("url(#", f"url(#p{index}-")
            .replace('href="#', f'href="#p{index}-')
        )
        # The first container stands to the left, and a little behind.
        x = (index - (len(names) - 1) / 2) * step
        y = (index - (len(names) - 1) / 2) * step * 0.35
        parts.append(f'<g transform="translate({x} {y})">{inner}</g>')
    box = f"{CENTER_X - side / 2} {CENTER_Y - side / 2} {side} {side}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}"'
        f' viewBox="{box}"><rect x="-200" y="-200" width="600" height="600"'
        f' fill="#e6f1e8"/>{"".join(parts)}</svg>'
    )


def main() -> None:
    """Write every picture with rsvg-convert."""
    for target, names in PICTURES.items():
        with tempfile.NamedTemporaryFile("w", suffix=".svg", encoding="utf-8") as file:
            file.write(scene(names))
            file.flush()
            subprocess.run(
                ["rsvg-convert", file.name, "-o", str(IMAGES / f"{target}.png")],
                check=True,
            )


if __name__ == "__main__":
    main()
