"""Verify token parity between tokens.css & design-system.md and check WCAG 2.2 AA contrast."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
TOKENS_CSS = ROOT / "frontend" / "src" / "styles" / "tokens.css"
DESIGN_DOC = ROOT / "docs" / "design" / "design-system.md"


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def _channel_luminance(c: float) -> float:
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    return (
        0.2126 * _channel_luminance(r)
        + 0.7152 * _channel_luminance(g)
        + 0.0722 * _channel_luminance(b)
    )


def contrast_ratio(fg: str, bg: str) -> float:
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def parse_tokens_css(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    root_match = re.search(r":root\s*\{(.*?)\}", text, flags=re.DOTALL)
    dark_match = re.search(r"\.dark\s*\{(.*?)\}", text, flags=re.DOTALL)
    if not root_match or not dark_match:
        raise RuntimeError("Could not parse :root and .dark blocks in tokens.css")

    def extract(block: str) -> dict[str, str]:
        return {
            name: val.upper()
            for name, val in re.findall(r"(--color-[a-z0-9-]+)\s*:\s*(#[0-9A-Fa-f]{6})\s*;", block)
        }

    return extract(root_match.group(1)), extract(dark_match.group(1))


def main() -> int:
    light_tokens, dark_tokens = parse_tokens_css(TOKENS_CSS)
    doc_text = DESIGN_DOC.read_text(encoding="utf-8")

    # 1. Verify documented tokens in Section 1.1 and Section 1.2 match tokens.css
    sec_light = re.search(
        r"### 1\.1 Light Theme Tokens(.*?)### 1\.2 Dark Theme Tokens",
        doc_text,
        re.DOTALL,
    )
    sec_dark = re.search(
        r"### 1\.2 Dark Theme Tokens(.*?)\n---\r?\n",
        doc_text,
        re.DOTALL,
    )
    if not sec_light or not sec_dark:
        print("ERROR: Could not locate Section 1.1 / 1.2 token tables in design-system.md", file=sys.stderr)
        return 1

    failures = []
    for label, block, css_map in (
        ("light", sec_light.group(1), light_tokens),
        ("dark", sec_dark.group(1), dark_tokens),
    ):
        doc_map = {
            name: val.upper()
            for name, val in re.findall(
                r"\|\s*`(--color-[a-z0-9-]+)`\s*\|\s*`(#[0-9A-Fa-f]{6})`\s*\|", block
            )
        }
        for token, doc_val in doc_map.items():
            css_val = css_map.get(token)
            if css_val != doc_val:
                failures.append(
                    f"Token mismatch ({label}): {token} documented={doc_val}, tokens.css={css_val}"
                )
        for token, css_val in css_map.items():
            if token not in doc_map:
                failures.append(f"Undocumented token in tokens.css ({label}): {token}={css_val}")

    # 2. Verify every contrast row in Section 2 meets WCAG 2.2 AA (4.5 text, 3.0 UI)
    sec_contrast = re.search(
        r"## 2\. Measured WCAG 2\.2 AA Contrast Verification(.*?)\n---\r?\n",
        doc_text,
        re.DOTALL,
    )
    if not sec_contrast:
        print("ERROR: Could not locate Section 2 contrast table in design-system.md", file=sys.stderr)
        return 1

    pair_rows = re.findall(
        r"\|\s*([^|]+?)\s*\|\s*`(#[0-9A-Fa-f]{6})`\s*/\s*`(#[0-9A-Fa-f]{6})`\s*\|\s*\*\*([0-9.]+):1\*\*\s*\|\s*`>=\s*([0-9.]+):1`",
        sec_contrast.group(1),
    )
    if len(pair_rows) < 20:
        failures.append(f"Expected >= 20 contrast rows in Section 2, found {len(pair_rows)}")

    for desc, fg, bg, doc_ratio, threshold_str in pair_rows:
        measured = contrast_ratio(fg, bg)
        threshold = float(threshold_str)
        if abs(measured - float(doc_ratio)) > 0.08:
            failures.append(
                f"Contrast ratio drift for '{desc}' ({fg}/{bg}): doc={doc_ratio}:1 vs measured={measured:.2f}:1"
            )
        if measured < threshold:
            failures.append(
                f"WCAG failure for '{desc}' ({fg}/{bg}): {measured:.2f}:1 < {threshold:.1f}:1"
            )

    if failures:
        for item in failures:
            print(f"FAIL: {item}", file=sys.stderr)
        return 1

    print(
        f"PASS: Verified {len(light_tokens)} light tokens, {len(dark_tokens)} dark tokens, "
        f"and {len(pair_rows)} WCAG 2.2 AA contrast pairs cleanly."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
