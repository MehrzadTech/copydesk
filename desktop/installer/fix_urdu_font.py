"""Run on a new copy of Noto Nastaliq Urdu before putting it in assets/fonts (needs: pip install fonttools).

    python fix_urdu_font.py NotoNastaliqUrdu-Regular.ttf ../assets/fonts/NotoNastaliqUrdu-Regular.ttf

The font ties letters together at numbered outline points, and Qt looks up the wrong points: words such as
پاکستان, مضمون and مختصر came out broken or on top of each other. Every such tie also carries its plain
position, so this keeps the position and drops the point number. Letter shapes are not changed.
"""
import sys

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables


def fix(src: str, dst: str) -> int:
    font = TTFont(src, recalcTimestamp=False)
    changed, seen, todo = 0, set(), [font["GPOS"].table]
    while todo:
        x = todo.pop()
        if id(x) in seen:
            continue
        seen.add(id(x))
        if isinstance(x, otTables.Anchor):
            if x.Format == 2:
                x.Format = 1
                del x.AnchorPoint
                changed += 1
        elif isinstance(x, (list, tuple)):
            todo += x
        elif isinstance(x, dict):
            todo += x.values()
        elif hasattr(x, "__dict__"):
            if hasattr(x, "ensureDecompiled"):
                x.ensureDecompiled()
            todo += x.__dict__.values()
    font.save(dst)
    return changed


if __name__ == "__main__":
    print(fix(sys.argv[1], sys.argv[2]), "ties changed")
