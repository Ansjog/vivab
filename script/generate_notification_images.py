"""Make the pictures for notifications from the drawings of the containers.

Phones don't show SVG files in a notification, so these are PNG files.
"""

from pathlib import Path
import subprocess
import tempfile

IMAGES = Path(__file__).parent.parent / "custom_components/vivab/frontend/images"
WIDTH, HEIGHT = 1000, 500
SIZE = 400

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
    """Return the drawings side by side on a plain background."""
    left = (WIDTH - SIZE * len(names)) / 2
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
        parts.append(
            f'<svg x="{left + index * SIZE}" y="{(HEIGHT - SIZE) / 2}" width="{SIZE}"'
            f' height="{SIZE}" viewBox="0 0 128 128">{inner}</svg>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}">'
        f'<rect width="100%" height="100%" fill="#e6f1e8"/>{"".join(parts)}</svg>'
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
