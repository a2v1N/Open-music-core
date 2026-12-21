"""Turn written repeats and numbered endings into a linear play order.

OMC core time is linear, so a repeated passage becomes repeated events.
Anything without one clear reading is rejected rather than guessed.
"""
import re

from .common import ConversionError

MAX_PASSES = 32


def ending_numbers(text):
    numbers = set()
    for item in re.split(r"[,\s]+", (text or "").strip()):
        match = re.fullmatch(r"([0-9]{1,2})\.?(?:-([0-9]{1,2})\.?)?", item)
        if not match or not int(match[1]) or (match[2] and int(match[2]) < int(match[1])):
            raise ConversionError(f"Ending has no usable pass number: {text!r}")
        numbers.update(range(int(match[1]), int(match[2] or match[1]) + 1))
    return frozenset(numbers)


def lost_ending_starts(measures):
    """{first measure: (last measure, numbers)} for first endings that lack their start.

    Some editors write "stop" and the backward repeat but lose the start when an
    ending begins on a new system. The next ending then tells its number, and its
    own length is the best guide to the length of the lost one.
    """
    signs = [[(e.get("type"), (e.get("number") or "").strip()) for e in m.findall("barline/ending")] for m in measures]
    found, is_open = {}, False
    for index, here in enumerate(signs):
        starts = any(kind == "start" for kind, _ in here)
        stops = any(kind != "start" for kind, _ in here)
        if stops and not starts and not is_open and index + 1 < len(signs) and any(
                r.get("direction") == "backward" for r in measures[index].findall("barline/repeat")):
            following = [number for kind, number in signs[index + 1] if kind == "start"]
            if following and following[0].isdigit() and int(following[0]) > 1:
                last = next((i for i in range(index + 1, len(signs)) if any(k != "start" for k, _ in signs[i])), index + 1)
                first = max(0, index - (last - index - 1))
                found[first] = (index, frozenset(range(1, int(following[0]))))
        is_open = (is_open or starts) and not stops
    return found


def measure_marks(measures):
    """Per measure: (forward repeat, backward pass count or None, ending numbers or None)."""
    repaired = lost_ending_starts(measures)
    closing = {last for last, _ in repaired.values()}
    marks, open_ending = [], None
    for index, measure in enumerate(measures):
        forward, backward = False, None
        if index in repaired:
            open_ending = (repaired[index][1], index)
        closes = index in closing
        children = list(measure)
        for position, line in enumerate(children):
            if line.tag != "barline":
                continue
            repeat = line.find("repeat")
            ending = line.find("ending")
            if repeat is None and ending is None:
                continue
            side = line.get("location", "right")
            sounding = ("note", "backup", "forward")
            if (side == "middle" or (side == "left" and any(c.tag in sounding for c in children[:position]))
                    or (side == "right" and any(c.tag in sounding for c in children[position + 1:]))):
                raise ConversionError("Repeat or ending inside a measure is unsupported")
            if repeat is not None:
                direction = repeat.get("direction")
                if direction == "forward" and side == "left":
                    forward = True
                elif direction == "backward" and side == "right":
                    times = repeat.get("times", "2")
                    if not re.fullmatch(r"[0-9]{1,3}", times) or not 1 <= int(times) <= MAX_PASSES:
                        raise ConversionError(f"Repeat count must be 1..{MAX_PASSES}")
                    backward = int(times)
                else:
                    raise ConversionError("Repeat direction does not match its barline side")
            if ending is not None and not (index in closing and ending.get("type") != "start"):
                kind = ending.get("type")
                if kind == "start":
                    if open_ending is not None:
                        raise ConversionError("Ending starts before the previous one stops")
                    open_ending = (ending_numbers(ending.get("number")), index)
                elif kind in ("stop", "discontinue"):
                    if open_ending is None:
                        raise ConversionError("Ending stops without a start")
                    closes = True
                else:
                    raise ConversionError("Unknown ending type")
        # The group identity (start index) separates adjacent endings.
        marks.append((forward, backward, open_ending))
        if closes:
            open_ending = None
    if open_ending is not None:
        raise ConversionError("Ending has no stop")
    return marks


def agreed_marks(parts):
    """Repeat marks must agree; parts without any mark follow the others."""
    chosen = None
    for measures in parts:
        marks = measure_marks(measures)
        if all(mark == (False, None, None) for mark in marks):
            continue
        if chosen is not None and marks != chosen:
            raise ConversionError("Parts disagree about repeats or endings")
        chosen = marks
    return chosen


def play_order(marks, maximum):
    """Written measure indices in the order they sound."""
    count = len(marks)
    order, index, start, turn, jumped = [], 0, 0, 1, False
    total = None      # passes needed by the endings of the current section
    while index < count:
        forward, backward, ending = marks[index]
        if ending is None and total is not None and not jumped and marks[index - 1][2] is not None:
            # Past the last ending. Only the final pass may lack its own.
            if turn < total:
                raise ConversionError("Endings do not cover every pass")
            start, turn, total = index, 1, None
        if forward and index != start:
            start, turn = index, 1
            total = None
        if ending is not None:
            if total is None:
                numbers, scan = set(), index
                while scan < count and marks[scan][2] is not None:
                    group = marks[scan][2]
                    if group[1] == scan:
                        if numbers & group[0]:
                            raise ConversionError("Two endings claim the same pass")
                        numbers |= group[0]
                    scan += 1
                total = max(max(numbers), 2)
                if set(range(1, total)) - numbers or total > MAX_PASSES:
                    raise ConversionError("Endings do not cover every pass")
            if turn not in ending[0]:
                index += 1
                continue
        jumped = False
        order.append(index)
        if len(order) > maximum:
            raise ConversionError(f"Expanded repeats exceed {maximum} measures")
        if backward is not None:
            passes = total if ending is not None else backward
            if turn < passes:
                turn += 1
                index, jumped = start, True
                continue
            if ending is None:
                start, turn = index + 1, 1
        elif ending is not None and turn < total and (index + 1 == count or marks[index + 1][2] != ending):
            raise ConversionError("Ending before the last pass has no backward repeat")
        index += 1
    if total is not None and turn < total:
        raise ConversionError("Endings do not cover every pass")
    return order


# ---- da capo, dal segno, fine and coda

_MINUET = r"(?:m\.?|men(?:uetto|uet|\.)?|min(?:uet(?:to)?|\.)?)\s*"
PLAIN_JUMP = re.compile(
    rf"(?P<minuet>{_MINUET})?(?:d\.?\s*(?P<short>[cs])\.?|da\s+(?P<capo>capo)|dal\s+(?P<segno>segno))"
    r"(?:\s+(?P<to>al\s+fine|al\s+coda|al\s+segno)|\s+senza\s+(?:ritornell[oi]|replic[ah]e?|repetizione))?\s*\.?", re.IGNORECASE)
MAX_LATE_TEXT = 3


class Signs:
    """Playback signs of a whole score, by written measure index."""

    def __init__(self):
        self.jumps = {}      # measure -> dict(to="capo"|segno name, until=..., exact=bool, minuet=bool)
        self.segno, self.coda, self.tocoda, self.fine = {}, set(), set(), set()
        self.trio, self.coda_text = set(), set()
        self.unclear = []    # texts that name a jump in words this reader does not follow


def collect_signs(parts, mentions_jump):
    signs = Signs()
    for measures in parts:
        for index, measure in enumerate(measures):
            for node in measure:
                if node.tag not in ("direction", "sound"):
                    continue
                sounds = [node] if node.tag == "sound" else node.findall("sound")
                exact = False
                for sound in sounds:
                    if sound.get("forward-repeat") or sound.get("time-only"):
                        raise ConversionError("Conditional playback (forward-repeat, time-only) is unsupported; give the playing order with --play")
                    if sound.get("segno"):
                        signs.segno[index] = sound.get("segno")
                    if sound.get("coda"):
                        signs.coda.add(index)
                    if sound.get("tocoda"):
                        signs.tocoda.add(index)
                        exact = True
                    if sound.get("fine"):
                        signs.fine.add(index)
                        exact = True
                    if sound.get("dacapo") == "yes" or sound.get("dalsegno"):
                        signs.jumps[index] = dict(to=sound.get("dalsegno") or "capo", exact=True, minuet=False, until=None)
                        exact = True
                if node.find("direction-type/segno") is not None:
                    signs.segno.setdefault(index, "segno")
                if node.find("direction-type/coda") is not None:
                    signs.coda.add(index)
                for words in node.iter("words"):
                    text = " ".join((words.text or "").split())
                    if exact and not mentions_jump(text):
                        continue
                    if re.fullmatch(r"trio\s*[.:]?(?:\s+I)?", text, re.IGNORECASE):
                        signs.trio.add(index)
                    elif re.fullmatch(r"fine\.?", text, re.IGNORECASE):
                        signs.fine.add(index)
                    elif re.fullmatch(r"coda\.?", text, re.IGNORECASE):
                        signs.coda_text.add(index)
                    elif re.fullmatch(r"(?:to|al(?:la)?)\s+coda\.?", text, re.IGNORECASE):
                        signs.tocoda.add(index)
                    elif mentions_jump(text):
                        match = PLAIN_JUMP.fullmatch(text)
                        if not match:
                            signs.unclear.append(text)
                            continue
                        until = (match["to"] or "").lower().split()[-1:] or [None]
                        known = signs.jumps.get(index)
                        if known:
                            known["until"] = known["until"] or until[0]
                        else:
                            capo = match["capo"] or (match["short"] or "").lower() == "c"
                            signs.jumps[index] = dict(to="capo" if capo else "segno", exact=False, minuet=bool(match["minuet"]), until=until[0])
    return signs


def once_through(marks, start, stop):
    """Measures from start to stop without repeats, taking the last ending of each group."""
    result, index = [], start
    while index <= stop:
        if marks[index][2] is None:
            result.append(index)
            index += 1
            continue
        end = index
        while end < len(marks) and marks[end][2] is not None:
            end += 1
        numbers = set().union(*(marks[i][2][0] for i in range(index, end)))
        # A single bracketed ending is a first ending: the last pass skips it.
        final = max(numbers) if len(numbers) > 1 else 2
        result += [i for i in range(index, min(end, stop + 1)) if final in marks[i][2][0]]
        index = end
    return result


def full_order(marks, signs, maximum):
    """(playing order, explanation of any assumption or None)."""
    count = len(marks)
    if signs.unclear:
        raise ConversionError(f"Written playback jump {signs.unclear[0]!r} has no single reading; give the playing order with --play")
    if not signs.jumps:
        return play_order(marks, maximum), None
    if len(signs.jumps) > 1:
        raise ConversionError("More than one da capo or dal segno; give the playing order with --play")
    (where, jump), = signs.jumps.items()
    codas = sorted(signs.coda | signs.coda_text)
    tocoda = sorted(signs.tocoda)
    if not tocoda and len(signs.coda) == 2:
        # Two coda signs: the first says where to leave, the second where to go.
        tocoda, codas = [min(signs.coda)], [max(signs.coda)]
    after = [c for c in codas if c > where]
    if not jump["exact"]:
        # Printed words often stand a little before the bar they apply to.
        section_end = (after[0] if after else count) - 1
        if section_end - where > MAX_LATE_TEXT:
            raise ConversionError("Music continues after a da capo or dal segno; give the playing order with --play")
        where = section_end
    if where + 1 != count and (not after or after[0] != where + 1):
        raise ConversionError("Music continues after a da capo or dal segno; give the playing order with --play")

    if jump["to"] == "capo":
        start = 0
    else:
        named = [i for i, name in signs.segno.items() if name == jump["to"]] or list(signs.segno)
        if len(named) != 1 or named[0] > where:
            raise ConversionError("Dal segno has no single sign to return to; give the playing order with --play")
        start = named[0]
    fine = [i for i in signs.fine if start <= i <= where]
    if len(fine) > 1 or (jump["until"] == "fine" and not fine) or (jump["until"] == "coda" and not (tocoda and after)):
        raise ConversionError("The end of the da capo or dal segno is not clearly marked; give the playing order with --play")

    assumption, tail = None, []
    if tocoda and after and jump["until"] != "fine":
        if len(tocoda) > 1 or not start <= tocoda[0] <= where:
            raise ConversionError("The way to the coda is not clearly marked; give the playing order with --play")
        stop, tail = tocoda[0], list(range(after[0], count))
    elif fine and not after:
        stop = fine[0]
    elif after and not fine and jump["to"] == "capo" and signs.trio:
        stop, tail = min(signs.trio) - 1, list(range(after[0], count))
        assumption = "the first section ends where the trio begins, and the coda follows it"
    elif fine or after:
        raise ConversionError("Fine and coda contradict each other; give the playing order with --play")
    elif jump["to"] == "capo" and signs.trio:
        stop = min(signs.trio) - 1
        assumption = "the first section ends where the trio begins"
    elif jump["minuet"]:
        sections = [i for i, mark in enumerate(marks) if mark[1] is not None and mark[2] is None or
                    (mark[2] is not None and (i + 1 == count or marks[i + 1][2] is None))]
        if len(sections) != 4:
            raise ConversionError("The end of the minuet is not marked; give the playing order with --play")
        stop = sections[1]
        assumption = "of four repeated sections, the first two are the minuet"
    elif jump["exact"] and jump["until"] is None:
        stop = where
    else:
        raise ConversionError("The end of the da capo or dal segno is not marked; give the playing order with --play")
    if not start <= stop <= where:
        raise ConversionError("The end of the da capo or dal segno lies outside the repeated passage; give the playing order with --play")

    first = play_order(marks[:where + 1], maximum)
    order = first + once_through(marks, start, stop)
    if tail:
        # The coda may hold repeats of its own.
        order += [after[0] + i for i in play_order([(f, b, e and (e[0], e[1] - after[0])) for f, b, e in marks[after[0]:]], maximum)]
    if len(order) > maximum:
        raise ConversionError(f"Expanded repeats exceed {maximum} measures")
    return order, assumption


def given_order(text, count, maximum):
    """A playing order such as "1-28,1-55,29-55" in written measures counted from 1."""
    order = []
    for item in text.split(","):
        match = re.fullmatch(r"\s*([0-9]{1,6})\s*(?:-\s*([0-9]{1,6})\s*)?", item)
        first = int(match[1]) if match else 0
        last = int(match[2] or match[1]) if match else 0
        if not 1 <= first <= last <= count:
            raise ConversionError(f"--play: {item.strip()!r} is not a range of measures 1 to {count}, counted from the first measure")
        order += range(first - 1, last)
        if len(order) > maximum:
            raise ConversionError(f"Expanded repeats exceed {maximum} measures")
    return order
