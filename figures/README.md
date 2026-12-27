# figures/

The conceptual overview figure embedded in the top-level `README.md`.

| File | Role |
| --- | --- |
| `pluvioscope_overview.svg` | Committed artifact. Self-contained vector, editable, rendered by GitHub. |
| `build_overview.py` | Generator. Standard library only; `--png` additionally needs `cairosvg`. |

## Which file to edit

- **Small change** — a label, a colour, a position: edit `pluvioscope_overview.svg` directly. No toolchain required.
- **Structural change** — re-composition, a new obstacle, a palette-wide change: edit `build_overview.py`, regenerate, and commit both files.

```bash
python build_overview.py        # rewrite pluvioscope_overview.svg
python build_overview.py --png  # also write pluvioscope_overview.png (needs cairosvg)
```

## Notes

- Keep labels as `<text>` elements, never outlined paths — that is what keeps the figure editable.
- The generator validates its output as XML before writing, so a malformed figure fails loudly.
- The SVG has no external dependencies: no scripts, no `foreignObject`, no remote assets, so GitHub renders it unmodified.
- Scene geometry constants (canvas size, grid dimensions, metre scale, WMO palette, gauge and best-spot cells) are named at the top of `build_overview.py`.