#!/usr/bin/env bash

# ============================================================
# A6 -> A4 book imposition using pdfimpose 2.9.0
#
# Default:
#   16-page signatures
#   A6 source pages
#   A4 portrait output
#   2 x 2 A6 pages per A4 side (8 A6 pages per A4 sheet)
#   no scaling
#
# Usage:
#
#   ./a6_to_a4_booklet.sh guide.pdf
#
#   ./a6_to_a4_booklet.sh guide.pdf 16
#
#   ./a6_to_a4_booklet.sh guide.pdf 32
#
#   ./a6_to_a4_booklet.sh --help
#
# ============================================================

set -euo pipefail

# ------------------------------------------------------------
# Help
# ------------------------------------------------------------

usage() {
    cat <<EOF
Usage:
    $0 [INPUT.pdf] [SIGNATURE_PAGES]
    $0 -h | --help

Impose A6 pages onto A4 sheets for booklet printing (cut A4 in half
to form two A5 halves, stack them, and fold to A6) using pdfimpose
2.9.0 (hardcover mode, no scaling).

Arguments:
    INPUT.pdf          Source A6 PDF (default: guide.pdf)
    SIGNATURE_PAGES    Pages per signature (default: 16)
                       Must be a multiple of 8 and >= 8.

Output:
    <basename>-A4-<SIGNATURE_PAGES>page-signatures.pdf

Example:
    $0 guide.pdf 32

Print settings:
    Paper:       A4
    Orientation: Portrait
    Scaling:     100% / Actual size
    Duplex:      Yes
    Binding:     Left

Requires:
    pdfimpose 2.9.0 (python3 -m pip install pdfimpose==2.9.0)
EOF
}

for arg in "$@"; do
    case "$arg" in
        -h|--help)
            usage
            exit 0
            ;;
    esac
done

# ------------------------------------------------------------
# Arguments
# ------------------------------------------------------------

INPUT="${1:-guide.pdf}"
SIGNATURE="${2:-16}"

if [[ ! -f "$INPUT" ]]; then
    echo "Error: input file does not exist:"
    echo "  $INPUT"
    exit 1
fi

# ------------------------------------------------------------
# Check signature size
# ------------------------------------------------------------

if ! [[ "$SIGNATURE" =~ ^[0-9]+$ ]]; then
    echo "Error: signature size must be an integer."
    exit 1
fi

if (( SIGNATURE < 8 || SIGNATURE % 8 != 0 )); then
    echo "Error: signature size must be a multiple of 8."
    exit 1
fi

# Number of printed A4 sheets in one signature.
SHEETS=$((SIGNATURE / 8))

# ------------------------------------------------------------
# Check pdfimpose
# ------------------------------------------------------------

if ! command -v pdfimpose >/dev/null 2>&1; then
    echo "Error: pdfimpose is not installed."
    echo
    echo "Install version 2.9.0 with:"
    echo
    echo "    python3 -m pip install pdfimpose==2.9.0"
    echo
    exit 1
fi

# ------------------------------------------------------------
# Check version
# ------------------------------------------------------------

VERSION=$(pdfimpose --version 2>/dev/null || true)

if [[ -n "$VERSION" ]]; then
    echo "pdfimpose: $VERSION"
fi

# ------------------------------------------------------------
# Output filename
# ------------------------------------------------------------

BASENAME="${INPUT%.pdf}"
OUTPUT="${BASENAME}-A4-${SIGNATURE}page-signatures.pdf"

# ------------------------------------------------------------
# Information
# ------------------------------------------------------------

echo
echo "Input PDF:          $INPUT"
echo "Signature:          $SIGNATURE pages"
echo "A4 sheets/signature: $SHEETS"
echo "Layout:             2 x 2 A6 pages"
echo "Output:             $OUTPUT"
echo
echo "No input-page scaling will be requested."
echo

# ------------------------------------------------------------
# Imposition
# ------------------------------------------------------------
#
# hardcover:
#   intended for real books where sheets are individually
#   folded, stacked, and bound.
#
# --signature 2x2:
#   two A6 pages across and two A6 pages down per A4 side
#   (4 A6 pages per side, 8 A6 pages per A4 sheet).
#
#   2 * 105 mm   = 210 mm
#   2 * 148.5 mm = 297 mm
#
#   => A4 portrait.
#
#   After printing, cut each A4 sheet in half across the 297 mm
#   edge to get two A5 halves, stack the two halves, and fold
#   the stack in half to get an 8-page A6 signature.
#
# --group N:
#   group N printed sheets into one signature.
#
# For a 16-page signature:
#
#       16 pages / 8 pages per sheet = 2 sheets
#
# Therefore:
#
#       --group 2
#
# --imargin 0:
#   no additional margin around input pages.
#
# --omargin 0:
#   no additional margin around output pages.
#
# --bind left:
#   book binds on the left.
#
# ------------------------------------------------------------

pdfimpose hardcover \
    --signature 2x2 \
    --group "$SHEETS" \
    --bind left \
    --imargin 0 \
    --omargin 0 \
    --output "$OUTPUT" \
    "$INPUT"

# ------------------------------------------------------------
# Done
# ------------------------------------------------------------

echo
echo "Finished:"
echo
echo "    $OUTPUT"
echo
echo "Each signature contains:"
echo "    $SIGNATURE A6 pages"
echo "    $SHEETS A4 sheets"
echo
echo "Print the resulting PDF:"
echo "    Paper:       A4"
echo "    Orientation: Portrait"
echo "    Scaling:     100% / Actual size"
echo "    Duplex:      Yes"
echo "    Binding:     Left"
echo
