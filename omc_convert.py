"""Convert OMC 0.4 to/from SMF MIDI or uncompressed MusicXML with a loss report."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from omc_validate import load_document
from omc_interop import ConversionError
from omc_interop.midi import export_midi, import_midi
from omc_interop.musicxml import export_musicxml, import_musicxml


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".omc-", delete=False) as stream:
        tmp=Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode("utf-8")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=["midi-export","midi-import","musicxml-export","musicxml-import"])
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--report",type=Path,help="Loss report; default OUTPUT.loss.json")
    parser.add_argument("--play",metavar="ORDER",help="MusicXML import only: playing order in written measures counted from 1, such as 1-28,1-55; replaces repeat signs and jumps")
    parser.add_argument("--force",action="store_true",help="Allow replacement of existing output/report")
    args=parser.parse_args(argv)
    report_path=args.report or args.output.with_name(args.output.name+".loss.json")
    try:
        paths=[args.source.resolve(),args.output.resolve(),report_path.resolve()]
        if len(set(paths))!=3:
            raise ConversionError("Source, output and report must be distinct paths")
        for p in (args.output,report_path):
            if p.exists() and not args.force:raise ConversionError(f"Refusing to overwrite {p}; use --force")
            if not p.parent.is_dir():raise ConversionError(f"Output directory does not exist: {p.parent}")
        if args.play is not None and args.operation!="musicxml-import":
            raise ConversionError("--play applies only to musicxml-import")
        if args.operation.endswith("-export"):
            doc=load_document(args.source)
            data,report=(export_midi if args.operation=="midi-export" else export_musicxml)(doc)
        else:
            source=args.source.read_bytes()
            doc,report=(import_midi(source,args.source.stem) if args.operation=="midi-import"
                        else import_musicxml(source,args.source.stem,args.play))
            data=json_bytes(doc)
        # Write the report first, so no successful output is produced without its disclosure.
        atomic_write(report_path,json_bytes(report.as_dict()))
        atomic_write(args.output,data)
    except (OSError,ValueError,ArithmeticError,RecursionError,OverflowError) as e:
        print(f"Conversion failed: {e}",file=sys.stderr)
        return 1
    print(f"{args.output}: written; compatibility report: {report_path}")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
