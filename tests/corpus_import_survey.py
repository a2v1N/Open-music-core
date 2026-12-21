"""How many real scores does the MusicXML importer accept? A survey, not a gate.

Reads the MusicXML files packaged with Music21 (nothing is redistributed here)
and counts accepted scores and rejection reasons.

  python tests/corpus_import_survey.py
"""
from collections import Counter
from pathlib import Path
import re
import sys
import zipfile

import music21

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from omc_interop import ConversionError  # noqa: E402
from omc_interop.musicxml import import_musicxml  # noqa: E402


def main():
    root = Path(music21.__file__).parent / "corpus"
    accepted, total, reasons = Counter(), Counter(), Counter()
    for path in sorted(p for p in root.rglob("*") if p.suffix in (".xml", ".musicxml", ".mxl")):
        data = path.read_bytes()
        if path.suffix == ".mxl":
            with zipfile.ZipFile(path) as archive:
                names = [n for n in archive.namelist() if not n.startswith("META-INF") and n.endswith(("xml",))]
                data = archive.read(names[0]) if names else b""
        if b"<score-partwise" not in data:
            continue
        group = path.relative_to(root).parts[0]
        total[group] += 1
        try:
            import_musicxml(data)
            accepted[group] += 1
        except ConversionError as error:
            reasons[re.sub(r"[0-9]+(/[0-9]+)?|'.*'", "N", str(error))] += 1
    print(f"Music21 {music21.__version__}: accepted {sum(accepted.values())}/{sum(total.values())}")
    for group in sorted(total):
        print(f"  {group}: {accepted[group]}/{total[group]}")
    for reason, count in reasons.most_common():
        print(f"{count:4} {reason}")


if __name__ == "__main__":
    main()
