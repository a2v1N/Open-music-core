"""Shared exact-time and loss-reporting helpers (no format-specific guesses)."""
from dataclasses import dataclass, field
from fractions import Fraction
from math import lcm
from omc_validate import CURRENT, validate_document

MARKERS = ("meter", "tempo", "key_signature")


class ConversionError(ValueError):
    """The input cannot be represented in the selected profile."""


@dataclass
class Report:
    source: str
    target: str
    notices: list = field(default_factory=list)

    def add(self, code, detail, path="/", category="loss"):
        self.notices.append(dict(code=code, category=category, path=path, detail=detail))

    def as_dict(self):
        counts = {}
        for item in self.notices:
            counts[item["category"]] = counts.get(item["category"], 0) + 1
        return dict(profile="omc-interchange/0.4", source=self.source, target=self.target,
                    counts=counts, notices=self.notices)


def frac(pair):
    return Fraction(int(pair[0]), int(pair[1]))


def pair(q):
    q = Fraction(q)
    return [q.numerator, q.denominator]


def kind(event):
    return event.get("kind", "note" if "pitch" in event else "unpitched")


def exact_grid(values, maximum, preferred=1):
    denominator = 1
    for value in values:
        denominator = lcm(denominator, Fraction(value).denominator)
        if denominator > maximum:
            raise ConversionError(f"Exact time grid needs {denominator} divisions (maximum {maximum}); no rounding performed.")
    combined = lcm(preferred, denominator)
    return combined if combined <= maximum else denominator


def ticks(value, grid):
    n = Fraction(value) * grid
    if n.denominator != 1:
        raise ConversionError("Time is outside the exact division grid")
    return n.numerator


def times(doc):
    for event in doc["events"]:
        yield frac(event["at"])
        yield frac(event["duration"])
    for name in MARKERS:
        for marker in doc["timeline"].get(name, []):
            yield frac(marker["at"])
    if "end" in doc["timeline"]:
        yield frac(doc["timeline"]["end"])


def require_valid(doc):
    errors = validate_document(doc)
    if errors:
        raise ConversionError("OMC validation failed: " + "; ".join(errors[:5]))


def voice_groups(doc):
    """Stable voice grouping; None is the explicitly unspecified voice."""
    groups = {v["id"]: [] for v in doc.get("voices", [])}
    for event in doc["events"]:
        groups.setdefault(event.get("voice"), []).append(event)
    for events in groups.values():
        events.sort(key=lambda e: (frac(e["at"]), e["id"]))
    return groups


def baseline_losses(doc, report, format_name, handled_extensions=()):
    report.add("identifiers", f"{format_name} does not carry OMC document/event/voice identity; import regenerates identifiers.", category="normalisation")
    for name in sorted(doc.get("extensions", {})):
        if name not in handled_extensions:
            report.add("extension-not-exported", f"Extension {name} is not carried by {format_name}.", "/extensions/" + name)
    for v in doc.get("voices", []):
        for field_name in ("role", "instrument_hint"):
            if field_name in v:
                report.add("voice-metadata", f"{field_name} is not a normative {format_name} mapping.", "/voices/" + v["id"])


def merge_marker(markers, at, fields, label):
    if at < 0:
        raise ConversionError(f"Negative {label} position")
    previous = markers.get(at)
    if previous is not None and previous != fields:
        raise ConversionError(f"Conflicting {label} markers at quarter-note {at}")
    markers[at] = fields


def make_document(identifier, meter, tempo, key, voices, events, report, extensions=None, end=None, metadata=None):
    """key maps a time to fields, or to a list of fields scoped by voices."""
    if Fraction(0) not in meter:
        meter[Fraction(0)] = dict(numerator=4, denominator=4)
        report.add("default-meter", "No initial meter; assumed 4/4.", "/timeline/meter", "inference")
    if Fraction(0) not in tempo:
        tempo[Fraction(0)] = dict(bpm=[120, 1], beat=[1, 1])
        report.add("default-tempo", "No initial tempo; assumed 120 quarter notes/minute.", "/timeline/tempo", "inference")
    def ordered(markers):
        return [dict(at=pair(at), **fields) for at, fields in sorted(markers.items())]
    timeline = dict(meter=ordered(meter), tempo=ordered(tempo))
    if key:
        timeline["key_signature"] = [dict(at=pair(at), **fields) for at, scoped in sorted(key.items())
                                     for fields in (scoped if isinstance(scoped, list) else [scoped])]
    if end is not None and end > max((frac(e["at"]) + frac(e["duration"]) for e in events), default=Fraction(0)):
        timeline["end"] = pair(end)
    events.sort(key=lambda event: (frac(event["at"]), event.get("voice", ""), event["id"]))
    doc = dict(spec=CURRENT, id=identifier or "imported-score")
    if metadata:
        doc["metadata"] = metadata
    doc.update(timeline=timeline, voices=voices, events=events)
    if extensions:
        doc["extensions"] = extensions
    require_valid(doc)
    return doc
