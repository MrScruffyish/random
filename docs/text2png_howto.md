# `text2png.sh`

Converts a plain text file into a PNG image by rendering its contents as monospaced text on a white background.

The script escapes `&`, `<`, and `>` for Pango markup and renders the text using ImageMagick's `convert` with the Pango text renderer.

## Requirements

- `bash`
- ImageMagick (`convert`) with Pango support
- A `Courier` font available to ImageMagick/fontconfig (or adjust the script)

## Usage

```bash
./bin/text2png.sh input.txt output.png
```

- `input.txt` — source text file
- `output.png` — output image file

If either argument is missing, the script prints usage and exits with status `1`.

## Behavior

- Reads and renders the entire contents of `input.txt`.
- Escapes XML/Pango special characters: `&` → `&amp;`, `<` → `&lt;`, `>` → `&gt;`.
- Renders as `<tt>...</tt>` (teletype/monospaced) via `pango:...`.
- Fixed styling in the script:
  - background: white
  - text color: black
  - font: `Courier`
  - point size: `18`
- Prints `Saved to <output.png>` on completion.

## Notes

- Output image dimensions are determined by the rendered text (ImageMagick/Pango sizing), not fixed by the script.
- To change appearance (font, size, colors, margins), edit the `convert` options in `bin/text2png.sh`.
