"""Shared exact-time and loss-reporting helpers (no format-specific guesses)."""
from dataclasses import dataclass, field
from fractions import Fraction
from math import lcm, log2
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


LETTERS = (("C", 0), ("C", 1), ("D", 0), ("E", -1), ("E", 0), ("F", 0), ("F", 1), ("G", 0), ("A", -1), ("A", 0), ("B", -1), ("B", 0))


def staff_reduction(doc, report, powers_of_two=False):
    """A copy that staff-based formats can carry, with every loss reported.

    Degrees of a scale become the nearest letter with an exact alteration, taken from
    omc.tuning/0.2. A free meter becomes one long bar. Meters for single voices are dropped.
    """
    events, body = doc["events"], doc.get("extensions", {}).get("omc.tuning/0.2", {})
    if any("scale" in e.get("pitch", {}) for e in events):
        reference = body.get("reference", dict(step="A", octave=4, hz=[440, 1]))
        if frac(body.get("octave", [1200, 1])) != 1200 or body.get("offsets") or frac(reference["hz"]) != 440 or (reference["step"], reference["octave"], frac(reference.get("alter", [0, 1]))) != ("A", 4, 0):
            raise ConversionError("Degrees of a scale can be written on a staff only against plain A4 = 440 Hz letters; this document tunes the letters too.")
        tuned, rounded = body.get("scales", {}), set()

        def spell(pitch):
            scale = tuned.get(pitch["scale"])
            if scale is None:
                raise ConversionError(f"Scale {pitch['scale']!r} needs a tuning in omc.tuning/0.2 to be written on a staff.")
            tonic = scale["tonic"]
            if "hz" in tonic:
                # A frequency has no exact place among the letters; a ten-thousandth of a semitone is kept.
                base = 69 + Fraction(round(120000 * log2(frac(tonic["hz"]) / 440)), 10000)
                rounded.add(pitch["scale"])
            else:
                base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[tonic["step"]] + 12 * (int(tonic["octave"]) + 1) + frac(tonic.get("alter", [0, 1]))
            height = base + (frac(scale.get("period", [1200, 1])) * int(pitch["octave"]) + frac(scale["degrees"][pitch["degree"]])) / 100
            nearest = int(height + Fraction(1, 2)) if height >= 0 else -int(-height + Fraction(1, 2))
            step, alter = LETTERS[nearest % 12]
            octave = nearest // 12 - 1
            if not -1 <= octave <= 9:
                raise ConversionError("A degree lies outside the range of letter pitches")
            alter += height - nearest
            return dict(step=step, octave=octave, **({"alter": pair(alter)} if alter else {}))
        events = [dict(e, pitch=spell(e["pitch"])) if "scale" in e.get("pitch", {}) else e for e in events]
        for scale in sorted(rounded):
            report.add("degree-rounded", f"Scale {scale} starts from a frequency; its pitches are placed to a hundredth of a cent.", "/scales/" + scale)
        report.add("degree-names", "Degrees of a scale are written as the nearest letter with an exact alteration; their names and scale are lost.", "/scales")
    meters, general = [], [m for m in doc["timeline"]["meter"] if "voices" not in m]
    if len(general) < len(doc["timeline"]["meter"]):
        report.add("meter-per-voice", "Meters given for single voices are not carried; all voices are barred by the general meter.", "/timeline/meter")
    last = max([frac(e["at"]) + frac(e["duration"]) for e in events] + [frac(doc["timeline"].get("end", [0, 1]))] + [frac(m["at"]) for m in general])
    for i, marker in enumerate(general):
        plain = {k: marker[k] for k in ("at", "numerator", "denominator") if k in marker}
        if "groups" in marker:
            report.add("meter-groups", "The grouping of beats inside the bar is not carried.", "/timeline/meter")
        if "free" in marker:
            length = (frac(general[i + 1]["at"]) if i + 1 < len(general) else last) - frac(marker["at"])
            size = Fraction(length, 4) if length else Fraction(1)
            if powers_of_two and (size.denominator & (size.denominator - 1) or size.numerator > 255):
                size = Fraction(1)
            plain.update(numerator=size.numerator, denominator=size.denominator)
            report.add("free-meter", f"Music without meter is written as one bar of {size.numerator}/{size.denominator}.", "/timeline/meter")
        meters.append(plain)
    reduced = dict(doc, events=events, timeline=dict(doc["timeline"], meter=meters), spec="open-music-core/0.5")
    reduced.pop("scales", None)
    return reduced


def meters_for(doc, ids):
    """The document with the meters that the given voices follow, as general meters."""
    def own(voice):
        found = {}
        for m in sorted((m for m in doc["timeline"]["meter"] if voice in m.get("voices", [voice])), key=lambda m: (frac(m["at"]), "voices" in m)):
            found[frac(m["at"])] = {k: v for k, v in m.items() if k != "voices"}
        return [found[at] for at in sorted(found)]
    lists = [own(v) for v in ids]
    meter = lists[0] if lists and all(l == lists[0] for l in lists) else [m for m in doc["timeline"]["meter"] if "voices" not in m]
    return dict(doc, timeline=dict(doc["timeline"], meter=meter))
