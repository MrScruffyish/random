#!/usr/bin/env python3

import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# sudo apt install python3-pil

HELP = """\
Usage:
    compose.py CONFIG_FILE OUTPUT_FILE

Create an image by placing PNG images and text using Cartesian coordinates.

Configuration format:

    WIDTH HEIGHT
    NAME = EXPRESSION
    background COLOUR
    X Y IMAGE_FILENAME
    X Y W H IMAGE_FILENAME
    text FONT_SIZE X Y TEXT

Example:

    640 480
    MARGIN = 20
    TOP = HEIGHT - 120
    background white
    30 40 img1.png
    40 120 200 100 img2.png
    200 300 img3.png
    text 32 MARGIN TOP Hello, this is some text
    text 24 MARGIN TOP-50 Another piece of text

Coordinates use the standard mathematical Cartesian system:
    (0, 0) is the bottom-left corner.
    X increases to the right.
    Y increases upwards.

For images, X Y specifies the bottom-left corner of the image.
The optional form X Y W H IMAGE_FILENAME scales the image down to fit
inside W x H while keeping its original proportions. Images are never
scaled up. The image is centered inside the box; X Y is the bottom-left
corner of the box. If the box falls outside the canvas, it is skipped.

For text, X Y specifies the bottom-left corner of the text.

Text can contain spaces and does not need quotes.

Numeric fields can be integers or arithmetic expressions using numbers,
variable names, + - * / // % and parentheses. WIDTH and HEIGHT are
available after the first line. You can define your own variables with:

    NAME = EXPRESSION

Lines may include comments starting with # (or a # preceded by
whitespace). Hex colours like #aabbcc are still recognised.

The text is rendered using a bold, easy-to-read font.

The background is white by default. It can be set with:

    background COLOUR

COLOUR can be:
    - a named colour (see list below)
    - a hex value: #RGB, #RRGGBB, #RRGGBBAA
    - rgb(r,g,b) or rgba(r,g,b,a)

Use `background transparent` (or `background colour`) for no background.

Standard named colours:
    black, white, red, green, lime, blue, yellow, cyan, magenta,
    orange, purple, brown, pink, gray/grey, lightgray/lightgrey,
    darkgray/darkgrey, navy, teal, olive, silver, gold,
    transparent/colour

Example:

    compose.py layout.txt output.png
"""


# Standard colours, from CSS/HTML where possible so names behave as people
# expect. Values are (r, g, b) with 0-255 components.
NAMED_COLOURS = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "red": (255, 0, 0),
    "green": (0, 128, 0),
    "lime": (0, 255, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "orange": (255, 165, 0),
    "purple": (128, 0, 128),
    "brown": (165, 42, 42),
    "pink": (255, 192, 203),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169),
    "navy": (0, 0, 128),
    "teal": (0, 128, 128),
    "olive": (128, 128, 0),
    "silver": (192, 192, 192),
    "gold": (255, 215, 0),
}


def parse_colour(value, line_number=None):
    """Parse a colour name, hex value, rgb(...) or rgba(...) into RGBA."""

    def fail(message):
        where = f" at line {line_number}" if line_number is not None else ""
        raise ValueError(f"Invalid colour{where}: {value!r} ({message})")

    value = value.strip()
    lowered = value.lower()

    if lowered in ("transparent", "colour"):
        return (0, 0, 0, 0)

    if lowered in NAMED_COLOURS:
        r, g, b = NAMED_COLOURS[lowered]
        return (r, g, b, 255)

    hex_match = re.fullmatch(r"#([0-9a-fA-F]{3,8})", value)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        if len(digits) in (6, 8):
            components = [
                int(digits[i:i + 2], 16) for i in range(0, len(digits), 2)
            ]
            if len(components) == 3:
                components.append(255)
            return tuple(components)
        fail("hex colours must be #RGB, #RRGGBB or #RRGGBBAA")

    func_match = re.fullmatch(
        r"(rgb|rgba)\s*\(\s*([^)]*)\s*\)", lowered
    )
    if func_match:
        func, args = func_match.groups()
        parts = [part.strip() for part in args.split(",")]
        if func == "rgb" and len(parts) == 3:
            parts.append("255")
        elif func == "rgba" and len(parts) != 4:
            fail("rgb() needs 3 components, rgba() needs 4")

        if len(parts) not in (3, 4):
            fail("expected comma-separated components")

        components = []
        for part in parts:
            try:
                number = float(part)
            except ValueError:
                fail("components must be numbers")
            if not 0 <= number <= 255:
                fail("components must be between 0 and 255")
            components.append(round(number))

        if len(components) == 3:
            components.append(255)
        return tuple(components)

    fail("use a name, #hex, rgb(...) or rgba(...)")


RESAMPLE_FILTER = getattr(getattr(Image, "Resampling", Image), "LANCZOS")


def scale_image_to_fit(image, box_width, box_height):
    """Scale an image down to fit inside W x H, keeping its proportions."""

    if image.width <= 0 or image.height <= 0:
        raise ValueError("Cannot scale an image with zero size")

    # Never enlarge: if the image already fits, leave it at its
    # original size and let the caller center it in the box.
    scale = min(1.0, box_width / image.width, box_height / image.height)
    new_size = (
        max(1, round(image.width * scale)),
        max(1, round(image.height * scale)),
    )

    if new_size == image.size:
        return image

    return image.resize(new_size, RESAMPLE_FILTER)


def find_bold_font():
    """Find a suitable bold font available on common Linux systems."""

    fonts = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]

    for font in fonts:
        if Path(font).is_file():
            return font

    raise RuntimeError(
        "Could not find a suitable bold font. "
        "Install the DejaVu fonts, for example:\n"
        "    sudo apt install fonts-dejavu"
    )


NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def parse_number(token, variables, line_number, name):
    """Parse a number or a simple arithmetic expression.

    Expressions may use numbers, variable names, +, -, *, /, //, %, and
    parentheses. This lets configs stay readable, e.g. HEIGHT-290 or
    TOP+2*GAP.
    """

    if not isinstance(token, str) or not token:
        raise ValueError(f"Invalid {name} at line {line_number}: {token!r}")

    # Fast path for plain integers.
    try:
        return int(token, 10)
    except ValueError:
        pass

    # Only allow a small, safe expression vocabulary.
    if not re.fullmatch(r"[0-9A-Za-z_+\-*/%(). \t]+", token):
        raise ValueError(
            f"Invalid {name} at line {line_number}: {token!r}\n"
            f"Use a number or an expression like HEIGHT-290."
        )

    names = {name for name in NAME_RE.findall(token)}
    unknown = sorted(names - set(variables))
    if unknown:
        raise ValueError(
            f"Unknown variable(s) in {name} at line {line_number}: "
            f"{', '.join(unknown)}"
        )

    try:
        value = eval(  # noqa: S307 - input is restricted by regex and names
            token,
            {"__builtins__": {}},
            variables,
        )
    except Exception as exc:
        raise ValueError(
            f"Invalid {name} at line {line_number}: {token!r}\n"
            f"Use a number or an arithmetic expression."
        ) from exc

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {name} at line {line_number}: {token!r}")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(
                f"{name} must evaluate to an integer at line {line_number}: {token!r}"
            )
        value = int(value)

    return value


def strip_comment(line):
    """Remove a trailing # comment, but not a #hex colour token."""

    for i, ch in enumerate(line):
        if ch != "#":
            continue
        if i != 0 and not line[i - 1].isspace():
            continue

        # Keep hex colours like #fff / #112233 / #11223344.
        rest = line[i + 1:]
        m = re.match(r"[0-9a-fA-F]{3,8}(?:\s|$)", rest)
        if m:
            continue

        return line[:i].rstrip()

    return line.rstrip()


def read_config(filename):
    """Read image size, background colour and placement instructions."""

    instructions = []
    background = (255, 255, 255, 255)  # White by default.

    with open(filename, "r", encoding="utf-8") as f:
        raw_lines = f.readlines()

    # Keep original line numbers for error messages.
    lines = []
    for line_number, raw in enumerate(raw_lines, start=1):
        line = strip_comment(raw.rstrip("\n").rstrip("\r")).strip()
        if line:
            lines.append((line_number, line))

    if not lines:
        raise ValueError("Configuration file is empty")

    # First line: width height
    first_line_number, first_line = lines[0]
    first = first_line.split()

    if len(first) != 2:
        raise ValueError(
            "First line must contain width and height, for example: 640 480"
        )

    width = parse_number(first[0], {}, first_line_number, "width")
    height = parse_number(first[1], {"WIDTH": width}, first_line_number, "height")

    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive")

    variables = {"WIDTH": width, "HEIGHT": height}

    # Remaining lines
    for line_number, line in lines[1:]:

        # Variable assignment:
        #
        # NAME = EXPRESSION
        #
        assign = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)", line)
        if assign:
            name, expr = assign.groups()
            variables[name] = parse_number(expr.strip(), variables, line_number, name)
            continue

        # Background instruction:
        #
        # background COLOUR
        #
        # COLOUR can be a name, #hex, rgb(...) or rgba(...).
        bg_parts = line.split(maxsplit=1)
        if bg_parts[0].lower() == "background":
            if len(bg_parts) != 2:
                raise ValueError(
                    f"Invalid background instruction at line {line_number}:\n"
                    f"    {line}\n"
                    f"Expected: background COLOUR"
                )
            background = parse_colour(bg_parts[1], line_number)
            continue

        parts = line.split(maxsplit=3)

        # Text instruction:
        #
        # text FONT_SIZE X Y TEXT
        #
        # split(maxsplit=3) leaves everything after Y together.
        if parts[0].lower() == "text":

            if len(parts) != 4:
                raise ValueError(
                    f"Invalid text instruction at line {line_number}:\n"
                    f"    {line}\n"
                    f"Expected: text FONT_SIZE X Y TEXT"
                )

            font_size = parse_number(parts[1], variables, line_number, "font size")
            x = parse_number(parts[2], variables, line_number, "X")
            y = parse_number(
                parts[3].split(maxsplit=1)[0],
                variables,
                line_number,
                "Y",
            )

            text_parts = parts[3].split(maxsplit=1)

            if len(text_parts) != 2:
                raise ValueError(
                    f"Missing text at line {line_number}"
                )

            text = text_parts[1]

            if font_size <= 0:
                raise ValueError(
                    f"Font size must be positive at line {line_number}"
                )

            instructions.append(
                ("text", font_size, x, y, text)
            )

        else:
            # Image instructions:
            #
            # X Y FILENAME
            # X Y W H FILENAME
            #
            # The second form scales the image to fit inside W x H,
            # keeping its original proportions.
            candidate = line.split(maxsplit=4)

            coords = None
            if len(candidate) == 5:
                try:
                    coords = tuple(
                        parse_number(candidate[i], variables, line_number, n)
                        for i, n in enumerate(("X", "Y", "W", "H"))
                    )
                except ValueError:
                    pass  # Probably an old-style filename with spaces.

            if coords is not None:
                x, y, box_width, box_height = coords
                filename = candidate[4]

                if box_width <= 0 or box_height <= 0:
                    raise ValueError(
                        f"Image size must be positive at line {line_number}"
                    )

                instructions.append(
                    ("image_scaled", x, y, box_width, box_height, filename)
                )
            else:
                parts = line.split(maxsplit=2)

                if len(parts) != 3:
                    raise ValueError(
                        f"Invalid image instruction at line {line_number}:\n"
                        f"    {line}\n"
                        f"Expected: X Y FILENAME or X Y W H FILENAME"
                    )

                try:
                    x = parse_number(parts[0], variables, line_number, "X")
                    y = parse_number(parts[1], variables, line_number, "Y")
                except ValueError:
                    raise ValueError(
                        f"Invalid coordinates at line {line_number}:\n"
                        f"    {line}\n"
                        f"Expected: X Y FILENAME or X Y W H FILENAME"
                    ) from None

                filename = parts[2]

                instructions.append(
                    ("image", x, y, filename)
                )

    return width, height, background, instructions


def create_image(config_file, output_file):
    width, height, background, instructions = read_config(config_file)

    canvas = Image.new(
        "RGBA",
        (width, height),
        background
    )

    draw = ImageDraw.Draw(canvas)

    font_path = find_bold_font()

    for instruction in instructions:

        if instruction[0] in ("image", "image_scaled"):

            if instruction[0] == "image":
                _, x, y, filename = instruction
                image = Image.open(filename).convert("RGBA")
                place_x, place_y = x, y
                print(f"Placing image {filename} at ({place_x}, {place_y})")

            else:
                _, x, y, box_width, box_height, filename = instruction

                # Ignore scaled images whose target box falls outside
                # the canvas.
                if (
                    x < 0
                    or y < 0
                    or x + box_width > width
                    or y + box_height > height
                ):
                    print(
                        f"Skipping image {filename}: target box "
                        f"({x}, {y}, {box_width}, {box_height}) "
                        f"is outside the canvas"
                    )
                    continue

                image = Image.open(filename).convert("RGBA")
                image = scale_image_to_fit(image, box_width, box_height)

                # Center the scaled image inside the target box.
                place_x = x + (box_width - image.width) // 2
                place_y = y + (box_height - image.height) // 2

                print(
                    f"Placing image {filename} scaled to "
                    f"{image.width}x{image.height}, centered in "
                    f"{box_width}x{box_height} at ({place_x}, {place_y})"
                )

            # Convert Cartesian bottom-left coordinates to
            # Pillow's top-left coordinate system.
            pillow_y = height - place_y - image.height

            canvas.alpha_composite(
                image,
                (place_x, pillow_y)
            )

            # Recreate the drawing object after compositing.
            draw = ImageDraw.Draw(canvas)

        elif instruction[0] == "text":

            _, font_size, x, y, text = instruction

            print(
                f'Writing text "{text}" '
                f"at ({x}, {y}), size {font_size}"
            )

            font = ImageFont.truetype(
                font_path,
                font_size
            )

            # Pillow's text anchor "ls" means:
            #   l = left
            #   s = baseline
            #
            # We want the supplied Cartesian Y coordinate
            # to represent the bottom/baseline of the text.
            pillow_y = height - y

            draw.text(
                (x, pillow_y),
                text,
                font=font,
                fill=(0, 0, 0, 255),
                anchor="ls"
            )

    canvas.save(output_file)

    print(
        f"Created {output_file} "
        f"({width}x{height})"
    )


def main():
    if len(sys.argv) == 2 and sys.argv[1] in ("--help", "-h"):
        print(HELP)
        return

    if len(sys.argv) != 3:
        print(HELP, file=sys.stderr)
        sys.exit(1)

    config_file = sys.argv[1]
    output_file = sys.argv[2]

    try:
        create_image(config_file, output_file)

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()