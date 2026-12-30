#!/usr/bin/env python3
"""
generate_printable_pdf_from_images.py

Places every PNG image found in a folder onto a printable PDF, arranged in
a grid of `rows` x `cols` images per page, sorted by filename. Every image
is scaled to the SAME physical size, given in millimetres (--width-mm /
--height-mm). Each placed image gets small cut/crop marks in its four
corners so you can trim the printed sheet with a knife or scissors -- since
every image is forced to the same target size, the marks line up into a
clean, uniform trim grid across the whole page.

Usage:
    python3 generate_printable_pdf_from_images.py --papersize a4 --rows 2 --cols 3 --width-mm 50 --height-mm 50
    python3 generate_printable_pdf_from_images.py -p a3 -r 3 -c 3 -w 70 -H 40 -o output.pdf
    python3 generate_printable_pdf_from_images.py -p a4 -r 2 -c 2 -w 60 -H 60 --orientation landscape
    python3 generate_printable_pdf_from_images.py -p a4 -r 2 -c 2 -w 60 -H 60 --stretch
    python3 generate_printable_pdf_from_images.py -p a4 -r 2 -c 3 -w 40 -H 40 --directory ./scans
    python3 generate_printable_pdf_from_images.py -p a4 -r 2 -c 3 -w 40 -H 40 --margin-mm 15
    python3 generate_printable_pdf_from_images.py -p a4 -r 2 -c 3 -w 40 -H 40 --margin-long-mm 20 --margin-short-mm 10

    Paper orientation defaults to portrait. Use --orientation landscape (or
    -O landscape) to rotate the page.

Notes on sizing:
    Every image is scaled down (or up) to fit within a --width-mm x
    --height-mm box, so all printed images end up exactly the same size.
    By default the image's aspect ratio is preserved (it's fitted inside
    the box and centered, so it may not fill the box completely on one
    axis). Pass --stretch to instead force the image to fill the box
    exactly on both axes, distorting the aspect ratio if needed.

    Cut marks are always drawn at the corners of the target box itself
    (not the possibly-smaller scaled image), so every cut mark on the page
    is the same size and forms a uniform grid, regardless of each source
    image's original aspect ratio.

    Use --border-width-pt to draw a thin black border around each card.
    The border is drawn inside the target box, so it does not change the
    card size or cut marks.

    Use --rotate-90 to rotate images 90 degrees before placing them.
    --orientation controls paper orientation.

    If the target box (plus margins) doesn't fit into the rows x cols
    grid, the script FAILS with an error instead of silently overflowing
    images into neighboring cells. Shrink --width-mm/--height-mm, reduce
    margins, reduce rows/cols, or pick a bigger paper size instead.

Notes on margins:
    Margins are given in millimetres and measured from the paper edge in
    on that axis. Use a single --margin-mm for the same margin all around,
    or set --margin-long-mm and --margin-short-mm separately:
      - "long-edge margin" is the margin along the pair of page edges that
        run the LONG way (e.g. left/right margins on a portrait page).
      - "short-edge margin" is the margin along the pair of page edges
        that run the SHORT way (e.g. top/bottom margins on a portrait
        page).
    These are defined relative to the physical page dimensions (after
    orientation is applied), so e.g. --margin-long-mm always refers to the
    margin next to the paper's longer sides, in both portrait and
    landscape. --margin-long-mm / --margin-short-mm, if given, override
    --margin-mm for that edge pair.

Notes on input files:
    All *.png files directly inside --directory (default: current folder)
    are used, sorted alphabetically by filename (case-insensitive).
"""

import argparse
import glob
import os
import sys

from PIL import Image
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


PAPER_SIZES = {
    "a3": A3,
    "a4": A4,
}

DEFAULT_MARGIN_MM = 10.0
DEFAULT_MARK_LENGTH_PT = 10.0
DEFAULT_MARK_GAP_PT = 3.0
DEFAULT_MARK_LINE_WIDTH_PT = 0.5
DEFAULT_BORDER_WIDTH_PT = 0.0


class LayoutError(Exception):
    """Raised when the requested layout cannot fit on the page."""


def find_png_files(directory="."):
    """Return a sorted (by filename, case-insensitive) list of all .png
    files directly inside `directory`."""
    files = sorted(
        glob.glob(os.path.join(directory, "*.png")),
        key=lambda p: os.path.basename(p).lower(),
    )
    return files


def get_draw_size_pt(path, target_w_pt, target_h_pt, stretch, rotate_90=False):
    """
    Return (draw_width_pt, draw_height_pt) for the image at `path` when
    scaled to the target box (target_w_pt x target_h_pt).

    If `stretch` is False (default), the image is scaled uniformly so it
    fits entirely within the target box, preserving its aspect ratio
    (letterboxed/centered if the aspect ratio doesn't match).

    If `stretch` is True, the image is scaled independently on each axis
    to exactly fill the target box, which may distort its aspect ratio.

    If rotate_90 is True, the image is rotated 90 degrees before scaling.
    """
    with Image.open(path) as im:
        px_w, px_h = im.size

    if rotate_90:
        px_w, px_h = px_h, px_w

    if stretch:
        return target_w_pt, target_h_pt

    scale = min(target_w_pt / px_w, target_h_pt / px_h)
    return px_w * scale, px_h * scale


def resolve_margins_pt(page_width, page_height, margin_mm, margin_long_mm, margin_short_mm):
    """
    Resolve horizontal/vertical margins (in points) from the user's
    mm settings and the actual (post-orientation) page dimensions.

    "long-edge margin" applies next to the pair of edges that run along
    the page's LONGER dimension (left/right edges on a portrait page,
    top/bottom edges on a landscape page).
    "short-edge margin" applies next to the other pair of edges.
    """
    long_mm = margin_long_mm if margin_long_mm is not None else margin_mm
    short_mm = margin_short_mm if margin_short_mm is not None else margin_mm
    long_pt = long_mm * mm
    short_pt = short_mm * mm

    if page_height >= page_width:
        # Portrait-like: left/right edges are the long edges.
        margin_horizontal = long_pt
        margin_vertical = short_pt
    else:
        # Landscape-like: top/bottom edges are the long edges.
        margin_horizontal = short_pt
        margin_vertical = long_pt

    return margin_horizontal, margin_vertical


def draw_crop_marks(c, x0, y0, x1, y1, mark_len, gap, line_width):
    """
    Draw small L-shaped crop marks at each of the four corners of the
    rectangle (x0, y0)-(x1, y1), offset outward by `gap`, with each leg
    `mark_len` long.
    """
    if mark_len <= 0:
        return
    c.saveState()
    c.setLineWidth(line_width)
    c.setStrokeColorRGB(0, 0, 0)

    # Each corner: (corner_x, corner_y, x_direction, y_direction)
    # direction is -1 or +1, i.e. which way the mark points (away from box)
    corners = [
        (x0, y0, -1, -1),  # bottom-left
        (x1, y0, +1, -1),  # bottom-right
        (x0, y1, -1, +1),  # top-left
        (x1, y1, +1, +1),  # top-right
    ]

    for cx, cy, dx, dy in corners:
        # Horizontal leg
        c.line(cx + dx * gap, cy, cx + dx * (gap + mark_len), cy)
        # Vertical leg
        c.line(cx, cy + dy * gap, cx, cy + dy * (gap + mark_len))

    c.restoreState()


def draw_border(c, x0, y0, width, height, line_width):
    """Draw a thin black border inside the given rectangle."""
    if line_width <= 0:
        return

    c.saveState()
    c.setLineWidth(line_width)
    c.setStrokeColorRGB(0, 0, 0)
    c.setFillColorRGB(0, 0, 0, 0)

    # Inset by half the stroke width so the full stroke stays inside
    # the target box and does not change the cut size.
    inset = line_width / 2.0
    c.rect(
        x0 + inset,
        y0 + inset,
        width - line_width,
        height - line_width,
        stroke=1,
        fill=0,
    )
    c.restoreState()


def compute_layout(
    page_width,
    page_height,
    papersize_key,
    rows,
    cols,
    width_mm,
    height_mm,
    orientation,
    rotate_90,
    margin_mm,
    margin_long_mm,
    margin_short_mm,
    zero_distance,
):
    margin_horizontal, margin_vertical = resolve_margins_pt(
        page_width, page_height, margin_mm, margin_long_mm, margin_short_mm
    )

    target_w_pt = width_mm * mm
    target_h_pt = height_mm * mm

    # Rotating the image 90 degrees swaps its effective aspect, so the
    # target box/border/cut marks should also be swapped to match.
    if rotate_90:
        target_w_pt, target_h_pt = target_h_pt, target_w_pt

    usable_width = page_width - 2 * margin_horizontal
    usable_height = page_height - 2 * margin_vertical

    if usable_width <= 0 or usable_height <= 0:
        raise LayoutError(
            "Margins leave no usable space on the page "
            f"({page_width / mm:.1f}x{page_height / mm:.1f}mm page, "
            f"{margin_horizontal / mm:.1f}mm horizontal / "
            f"{margin_vertical / mm:.1f}mm vertical margin each side)."
        )

    if zero_distance:
        # Pack cards as tightly as possible: no gaps between boxes.
        grid_width = cols * target_w_pt
        grid_height = rows * target_h_pt
        if grid_width > usable_width or grid_height > usable_height:
            raise LayoutError(
                f"Target image size ({width_mm}x{height_mm}mm) does not fit "
                f"as a {rows}x{cols} zero-distance grid "
                f"({grid_width / mm:.2f}x{grid_height / mm:.2f}mm) on "
                f"{papersize_key.upper()} {orientation} with "
                f"{margin_horizontal / mm:.1f}mm horizontal / "
                f"{margin_vertical / mm:.1f}mm vertical margins. Reduce "
                f"--width-mm/--height-mm, reduce margins, reduce rows/cols, "
                f"or use a bigger paper size."
            )
        cell_width = target_w_pt
        cell_height = target_h_pt
        grid_origin_x = margin_horizontal + (usable_width - grid_width) / 2.0
        grid_origin_y_top = page_height - margin_vertical
    else:
        cell_width = usable_width / cols
        cell_height = usable_height / rows

        if target_w_pt > cell_width or target_h_pt > cell_height:
            raise LayoutError(
                f"Target image size ({width_mm}x{height_mm}mm) does not fit "
                f"into a grid cell ({cell_width / mm:.2f}x{cell_height / mm:.2f}mm) "
                f"for a {rows}x{cols} grid on {papersize_key.upper()} "
                f"{orientation} with {margin_horizontal / mm:.1f}mm horizontal / "
                f"{margin_vertical / mm:.1f}mm vertical margins. Reduce "
                f"--width-mm/--height-mm, reduce margins, reduce rows/cols, "
                f"or use a bigger paper size."
            )
        grid_origin_x = margin_horizontal
        grid_origin_y_top = page_height - margin_vertical

    return {
        "target_w_pt": target_w_pt,
        "target_h_pt": target_h_pt,
        "cell_width": cell_width,
        "cell_height": cell_height,
        "grid_origin_x": grid_origin_x,
        "grid_origin_y_top": grid_origin_y_top,
    }


def box_for_cell(layout, row, col, page_width, page_height):
    # Cell origin (bottom-left of cell), row 0 at the top of page
    cell_x0 = layout["grid_origin_x"] + col * layout["cell_width"]
    cell_y0 = layout["grid_origin_y_top"] - (row + 1) * layout["cell_height"]

    # Target box, centered within the cell (same for every image)
    box_x0 = cell_x0 + (layout["cell_width"] - layout["target_w_pt"]) / 2.0
    box_y0 = cell_y0 + (layout["cell_height"] - layout["target_h_pt"]) / 2.0
    box_x1 = box_x0 + layout["target_w_pt"]
    box_y1 = box_y0 + layout["target_h_pt"]
    return box_x0, box_y0, box_x1, box_y1


def backside_transform(image, target_w_pt, target_h_pt, reference_ratio=None):
    """Rotate/scale backside image to cover the target box.

    Compares the backside image aspect ratio (original and rotated 90°)
    to the front images' aspect ratio (or the target box ratio if no
    reference is given) and picks the orientation that matches best.
    Then scales to fully cover the target box (centered).
    """
    bw, bh = image.size
    if bw <= 0 or bh <= 0:
        raise ValueError("Backside image has invalid size")

    target_r = target_w_pt / target_h_pt
    ref_r = reference_ratio if reference_ratio is not None else target_r
    r = bw / bh
    r_rot = bh / bw

    # Rotate if the rotated aspect ratio is closer to the front images
    # (using target box ratio as tie-breaker).
    normal_score = (abs(r - ref_r), abs(r - target_r))
    rotated_score = (abs(r_rot - ref_r), abs(r_rot - target_r))
    rotate = rotated_score < normal_score
    if rotate:
        image = image.rotate(90, expand=True)
        bw, bh = image.size

    # Cover the full target box (may crop edges), preserving aspect.
    scale = max(target_w_pt / bw, target_h_pt / bh)
    draw_w = bw * scale
    draw_h = bh * scale
    return image.copy(), draw_w, draw_h, rotate


def mirrored_col(col, cols, printer_rotate, orientation):
    """Mirror column for duplex back side.

    printer_rotate is 'longside' or 'shortside', interpreted relative to
    the page's physical long/short edge (same convention as margins).
    """
    # On portrait pages, long side is vertical (left/right flip is needed
    # for long-side duplex). On landscape pages, long side is horizontal.
    is_portrait = orientation == "portrait"
    flip_horizontal = (
        (printer_rotate == "longside" and is_portrait)
        or (printer_rotate == "shortside" and not is_portrait)
    )
    return (cols - 1 - col) if flip_horizontal else col


def mirrored_row(row, rows, printer_rotate, orientation):
    is_portrait = orientation == "portrait"
    flip_vertical = (
        (printer_rotate == "shortside" and is_portrait)
        or (printer_rotate == "longside" and not is_portrait)
    )
    return (rows - 1 - row) if flip_vertical else row


def build_pdf(
    image_paths,
    output_path,
    papersize_key,
    rows,
    cols,
    width_mm,
    height_mm,
    orientation="portrait",
    rotate_90=False,
    stretch=False,
    margin_mm=DEFAULT_MARGIN_MM,
    margin_long_mm=None,
    margin_short_mm=None,
    mark_len=DEFAULT_MARK_LENGTH_PT,
    mark_gap=DEFAULT_MARK_GAP_PT,
    mark_line_width=DEFAULT_MARK_LINE_WIDTH_PT,
    border_width_pt=DEFAULT_BORDER_WIDTH_PT,
    zero_distance=False,
    backside=None,
    printer_rotate=None,
):
    page_size = PAPER_SIZES[papersize_key]
    if orientation == "landscape":
        page_size = landscape(page_size)
    page_width, page_height = page_size

    layout = compute_layout(
        page_width,
        page_height,
        papersize_key,
        rows,
        cols,
        width_mm,
        height_mm,
        orientation,
        rotate_90,
        margin_mm,
        margin_long_mm,
        margin_short_mm,
        zero_distance,
    )
    target_w_pt = layout["target_w_pt"]
    target_h_pt = layout["target_h_pt"]

    per_page = rows * cols
    total_images = len(image_paths)
    total_pages = max(1, -(-total_images // per_page))  # ceil division

    # Prepare backside image once. It is always drawn to exactly cover the
    # target box (no border, no cut marks). Rotation is chosen by comparing
    # aspect ratios against the front images (and target box).
    backside_image = None
    backside_draw_w = backside_draw_h = 0
    if backside:
        with Image.open(image_paths[0]) as first_front:
            fw, fh = first_front.size
        if rotate_90:
            fw, fh = fh, fw
        reference_ratio = fw / fh if fh else None

        with Image.open(backside) as raw_backside:
            backside_image, backside_draw_w, backside_draw_h, did_rotate = (
                backside_transform(
                    raw_backside, target_w_pt, target_h_pt, reference_ratio
                )
            )
        print(
            f"Backside: rotated 90° = {did_rotate}; "
            f"covering target box ({backside_draw_w / mm:.1f}x"
            f"{backside_draw_h / mm:.1f}mm)."
        )

    c = canvas.Canvas(output_path, pagesize=page_size)

    idx = 0
    for page_num in range(total_pages):
        # Front side
        for r in range(rows):
            for col in range(cols):
                if idx >= total_images:
                    break
                path = image_paths[idx]
                idx += 1

                box_x0, box_y0, box_x1, box_y1 = box_for_cell(
                    layout, r, col, page_width, page_height
                )

                draw_w, draw_h = get_draw_size_pt(
                    path, target_w_pt, target_h_pt, stretch, rotate_90
                )

                # Center the scaled image within the target box (matters
                # only when aspect ratio is preserved and doesn't match
                # the box's aspect ratio exactly)
                img_x0 = box_x0 + (target_w_pt - draw_w) / 2.0
                img_y0 = box_y0 + (target_h_pt - draw_h) / 2.0

                image = Image.open(path)
                if rotate_90:
                    # Counter-clockwise, expand keeps the full image.
                    image = image.rotate(90, expand=True)
                c.drawImage(
                    ImageReader(image),
                    img_x0,
                    img_y0,
                    width=draw_w,
                    height=draw_h,
                    preserveAspectRatio=False,
                    mask="auto",
                )

                # Crop marks always mark the fixed target box, so every
                # mark on the page is identical and forms a uniform grid.
                draw_crop_marks(
                    c,
                    box_x0,
                    box_y0,
                    box_x1,
                    box_y1,
                    mark_len,
                    mark_gap,
                    mark_line_width,
                )

                # Optional border inside the target box. It does not affect
                # the card size or the cut marks.
                draw_border(
                    c,
                    box_x0,
                    box_y0,
                    target_w_pt,
                    target_h_pt,
                    border_width_pt,
                )

        c.showPage()

        # Back side: same positions mirrored for duplex printing.
        if backside_image is not None:
            # Determine how many slots were used on this front page.
            page_start = page_num * per_page
            page_count = min(per_page, total_images - page_start)
            for i in range(page_count):
                r = i // cols
                col = i % cols
                back_r = mirrored_row(r, rows, printer_rotate, orientation)
                back_col = mirrored_col(col, cols, printer_rotate, orientation)
                box_x0, box_y0, box_x1, box_y1 = box_for_cell(
                    layout, back_r, back_col, page_width, page_height
                )
                # Cover the whole target box (centered); no border/cut marks.
                back_x = box_x0 + (target_w_pt - backside_draw_w) / 2.0
                back_y = box_y0 + (target_h_pt - backside_draw_h) / 2.0
                c.saveState()
                clip_path = c.beginPath()
                clip_path.rect(box_x0, box_y0, target_w_pt, target_h_pt)
                c.clipPath(clip_path, stroke=0, fill=0)
                c.drawImage(
                    ImageReader(backside_image),
                    back_x,
                    back_y,
                    width=backside_draw_w,
                    height=backside_draw_h,
                    preserveAspectRatio=False,
                    mask="auto",
                )
                c.restoreState()
            c.showPage()

    c.save()
    return total_pages


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Place all PNG images in a folder onto a printable PDF, each "
            "scaled to the same fixed size in millimetres, sorted by "
            "filename, arranged in a rows x cols grid per page, with "
            "corner cut marks."
        )
    )
    parser.add_argument(
        "--papersize",
        "-p",
        choices=sorted(PAPER_SIZES.keys()),
        required=True,
        help="Paper size: a3 or a4",
    )
    parser.add_argument(
        "--rows", "-r", type=int, required=True, help="Number of rows per page"
    )
    parser.add_argument(
        "--cols", "-c", type=int, required=True, help="Number of columns per page"
    )
    parser.add_argument(
        "--width-mm",
        "-w",
        type=float,
        required=True,
        help="Target width, in millimetres, that every image is scaled to",
    )
    parser.add_argument(
        "--height-mm",
        "-H",
        type=float,
        required=True,
        help="Target height, in millimetres, that every image is scaled to",
    )
    parser.add_argument(
        "--stretch",
        action="store_true",
        help=(
            "Force each image to exactly fill the width-mm x height-mm "
            "box on both axes, distorting its aspect ratio if needed. "
            "By default, aspect ratio is preserved and the image is "
            "fitted inside the box and centered."
        ),
    )
    parser.add_argument(
        "--output",
        "-o",
        default="printable_output.pdf",
        help="Output PDF filename (default: printable_output.pdf)",
    )
    parser.add_argument(
        "--directory",
        "-d",
        default=".",
        help="Directory to look for PNG files in (default: current directory)",
    )
    parser.add_argument(
        "--orientation",
        "-O",
        choices=["portrait", "landscape"],
        default="portrait",
        help="Paper orientation: portrait or landscape (default: portrait)",
    )
    parser.add_argument(
        "--rotate-90",
        action="store_true",
        help="Rotate each image 90 degrees counter-clockwise before placing it.",
    )
    parser.add_argument(
        "--margin-mm",
        type=float,
        default=DEFAULT_MARGIN_MM,
        help=(
            "Page margin in millimetres, applied to all four edges unless "
            f"overridden by --margin-long-mm / --margin-short-mm (default: {DEFAULT_MARGIN_MM})"
        ),
    )
    parser.add_argument(
        "--margin-long-mm",
        type=float,
        default=None,
        help=(
            "Margin in millimetres along the page's LONG edges (left/right "
            "on a portrait page, top/bottom on a landscape page). "
            "Overrides --margin-mm for those edges."
        ),
    )
    parser.add_argument(
        "--margin-short-mm",
        type=float,
        default=None,
        help=(
            "Margin in millimetres along the page's SHORT edges (top/bottom "
            "on a portrait page, left/right on a landscape page). "
            "Overrides --margin-mm for those edges."
        ),
    )
    parser.add_argument(
        "--mark-length",
        type=float,
        default=DEFAULT_MARK_LENGTH_PT,
        help=f"Length of each crop mark leg in points (default: {DEFAULT_MARK_LENGTH_PT})",
    )
    parser.add_argument(
        "--mark-gap",
        type=float,
        default=DEFAULT_MARK_GAP_PT,
        help=(
            "Gap between the target box edge and the start of the crop "
            f"mark, in points (default: {DEFAULT_MARK_GAP_PT})"
        ),
    )
    parser.add_argument(
        "--border-width-pt",
        type=float,
        default=DEFAULT_BORDER_WIDTH_PT,
        help=(
            "Draw a black border around each card, inside the target box, "
            f"in points. 0 disables (default: {DEFAULT_BORDER_WIDTH_PT})"
        ),
    )
    parser.add_argument(
        "--zero-distance",
        action="store_true",
        help=(
            "Place image boxes directly next to each other with no gaps. "
            "The grid is centered on the usable page area."
        ),
    )
    parser.add_argument(
        "--backside",
        default=None,
        help=(
            "Image file to print on the reverse side of each card. The image "
            "is scaled to exactly cover the card box (no border/cut marks). "
            "Requires --printer-rotate."
        ),
    )
    parser.add_argument(
        "--printer-rotate",
        choices=["longside", "shortside"],
        default=None,
        help=(
            "How the printer flips paper for duplex when using --backside: "
            "longside or shortside. Used to mirror backside positions so they "
            "align with the front."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()

    if args.rows < 1 or args.cols < 1:
        print("Error: --rows and --cols must both be at least 1.", file=sys.stderr)
        sys.exit(1)

    if args.width_mm <= 0 or args.height_mm <= 0:
        print("Error: --width-mm and --height-mm must both be positive.", file=sys.stderr)
        sys.exit(1)

    for name, value in (
        ("--margin-mm", args.margin_mm),
        ("--margin-long-mm", args.margin_long_mm),
        ("--margin-short-mm", args.margin_short_mm),
    ):
        if value is not None and value < 0:
            print(f"Error: {name} must not be negative.", file=sys.stderr)
            sys.exit(1)

    if args.border_width_pt < 0:
        print("Error: --border-width-pt must not be negative.", file=sys.stderr)
        sys.exit(1)

    if args.zero_distance and args.mark_length > 0:
        print(
            "Warning: --zero-distance with non-zero --mark-length can produce "
            "overlapping/touching cut marks. Consider --mark-length 0.",
            file=sys.stderr,
        )

    if args.zero_distance and args.border_width_pt > 0:
        print(
            "Warning: --zero-distance with borders draws a border per card; "
            "adjacent cards will have double-thickness shared edges.",
            file=sys.stderr,
        )

    if args.backside and not args.printer_rotate:
        print("Error: --backside requires --printer-rotate (longside or shortside).", file=sys.stderr)
        sys.exit(1)
    if args.printer_rotate and not args.backside:
        print("Error: --printer-rotate requires --backside.", file=sys.stderr)
        sys.exit(1)
    if args.backside and not os.path.isfile(args.backside):
        print(f"Error: backside image '{args.backside}' does not exist.", file=sys.stderr)
        sys.exit(1)

    if not os.path.isdir(args.directory):
        print(f"Error: directory '{args.directory}' does not exist.", file=sys.stderr)
        sys.exit(1)

    image_paths = find_png_files(args.directory)
    if not image_paths:
        print(f"No PNG files found in '{args.directory}'.", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(image_paths)} PNG file(s) in '{args.directory}' (sorted by filename):")
    for p in image_paths:
        print(f"  - {os.path.basename(p)}")

    try:
        total_pages = build_pdf(
            image_paths=image_paths,
            output_path=args.output,
            papersize_key=args.papersize,
            rows=args.rows,
            cols=args.cols,
            width_mm=args.width_mm,
            height_mm=args.height_mm,
            orientation=args.orientation,
            rotate_90=args.rotate_90,
            stretch=args.stretch,
            margin_mm=args.margin_mm,
            margin_long_mm=args.margin_long_mm,
            margin_short_mm=args.margin_short_mm,
            mark_len=args.mark_length,
            mark_gap=args.mark_gap,
            mark_line_width=DEFAULT_MARK_LINE_WIDTH_PT,
            border_width_pt=args.border_width_pt,
            zero_distance=args.zero_distance,
            backside=args.backside,
            printer_rotate=args.printer_rotate,
        )
    except LayoutError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    per_page = args.rows * args.cols
    sides = "front+back" if args.backside else "front only"
    sheet_pages = total_pages * (2 if args.backside else 1)
    box_w, box_h = args.width_mm, args.height_mm
    if args.rotate_90:
        box_w, box_h = box_h, box_w
    print(
        f"\nDone. Wrote {sheet_pages} PDF page(s) ({total_pages} sheet side-set(s), {sides}) "
        f"({per_page} slot(s) per page, {args.papersize.upper()} "
        f"{args.orientation}, target box {box_w}x{box_h}mm) to '{args.output}'."
    )


if __name__ == "__main__":
    main()