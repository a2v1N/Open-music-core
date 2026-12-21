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


def measure_marks(measures):
    """Per measure: (forward repeat, backward pass count or None, ending numbers or None)."""
    marks, open_ending = [], None
    for index, measure in enumerate(measures):
        forward, backward, closes = False, None, False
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
            if ending is not None:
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
