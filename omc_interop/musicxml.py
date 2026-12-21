"""MusicXML score-partwise interchange profile.

Exact rational score timing and finite-decimal chromatic alterations.
Repeats become linear time, transposing parts become concert pitch, and grace
notes and performance marks go to extensions. No engraving is inferred.
"""
from collections import Counter
from fractions import Fraction
import io
import re
import zipfile
import xml.etree.ElementTree as ET

from omc_validate import extension_errors
from .common import (MARKERS, ConversionError, Report, baseline_losses, exact_grid, frac,
                     kind, make_document, pair, require_valid, staff_reduction,
                     ticks, times, voice_groups)
from .repeats import agreed_marks, collect_signs, full_order, given_order, lost_ending_starts

BEAT_LENGTHS = {"whole":Fraction(4), "half":Fraction(2), "quarter":Fraction(1),
                "eighth":Fraction(1,2), "16th":Fraction(1,4), "32nd":Fraction(1,8),
                "64th":Fraction(1,16), "128th":Fraction(1,32)}
MAX_DIVISIONS = 1_000_000
MAX_MEASURES = 10000
MAX_LANE_MEASURES = 100000
JUMP_TEXT = re.compile(r"\bD\.?\s?[CS]\b|\b[Dd]a\s+[Cc]apo\b|\b[Dd]al\s+[Ss]egno\b|\bDA\s+CAPO\b|\bDAL\s+SEGNO\b")
GRACE_EXTENSION = "omc.grace/0.1"
NOTATION_EXTENSION = "omc.notation/0.1"
ARTICULATIONS = ("accent", "strong-accent", "staccato", "staccatissimo", "tenuto", "detached-legato", "spiccato")
DYNAMICS = set("n pppppp ppppp pppp ppp pp p mp mf f ff fff ffff fffff ffffff pf fp sf sfp sfpp sfz sfzp sffz fz rf rfz".split())
MAX_XML_BYTES = 64_000_000
JUMP_SOUNDS = ("dacapo", "dalsegno", "tocoda", "fine", "segno", "coda", "forward-repeat", "time-only")
MODES = ("major", "minor", "ionian", "dorian", "phrygian", "lydian", "mixolydian", "aeolian", "locrian")
STEPS = "CDEFGAB"
SEMITONES = (0, 2, 4, 5, 7, 9, 11)
GRACE_TYPES = {"breve", "long", "maxima", "256th", "512th", "1024th", *BEAT_LENGTHS}
SPACER_ID = re.compile(r"omc-spacer-P[0-9]+-M[0-9]+-V[0-9]+-N[0-9]+")


def element(parent, name, text=None, **attrs):
    node = ET.SubElement(parent,name,attrs)
    if text is not None:
        node.text = str(text)
    return node


def decimal_string(value):
    """Exact decimal representation, or reject a non-terminating fraction."""
    q = Fraction(value); n,d=q.numerator,q.denominator
    places=0
    while d % 2 == 0:
        d//=2; places+=1
    twos=places; fives=0
    while d % 5 == 0:
        d//=5; fives+=1
    if d != 1:
        raise ConversionError(f"MusicXML decimal cannot exactly encode {q}")
    places=max(twos,fives)
    if places > 18:
        raise ConversionError("MusicXML decimal exceeds the profile's 18-place bound")
    scaled=abs(n)*(10**places)//q.denominator
    sign="-" if n<0 else ""
    if not places:
        return sign + str(scaled)
    s=str(scaled).zfill(places+1)
    return sign + s[:-places]+"."+s[-places:]


def number(text, label):
    if text is None or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text.strip()):
        raise ConversionError(f"Invalid decimal {label}: {text!r}")
    return Fraction(text.strip())


def integer(text,label):
    n=number(text,label)
    if n.denominator!=1:
        raise ConversionError(f"{label} must be an integer")
    return n.numerator


def measure_bounds(doc, report):
    """Bars as (start, end, partial). Every meter marker starts a new bar."""
    meter={frac(m["at"]):m for m in doc["timeline"]["meter"]}
    end=max((frac(e["at"])+frac(e["duration"]) for e in doc["events"]),default=Fraction(0))
    if "end" in doc["timeline"]:end=max(end,frac(doc["timeline"]["end"]))
    last_marker=max(frac(m["at"]) for name in MARKERS for m in doc["timeline"].get(name,[]))
    start=Fraction(0); current=meter[start]; out=[]; reported=False
    while start < end or start <= last_marker or not out:
        if len(out)>=MAX_MEASURES:
            raise ConversionError("MusicXML profile exceeds 10000 measures")
        current=meter.get(start,current)
        bar=Fraction(int(current["numerator"])*4,int(current["denominator"]))
        finish=start+bar
        later=min((v for v in meter if start < v < finish),default=None)
        if later is not None:
            finish=later
            if not reported:
                report.add("partial-measures", "A meter marker inside a bar ends that bar early; it is written as an implicit partial measure.", "/timeline", "normalisation")
                reported=True
        if end>start and end<finish and last_marker<end:
            finish=end
        out.append((start,finish,finish-start!=bar))
        start=finish
    return out


def split_segments(events,bounds,report,first_lane):
    """Assign independent lanes where events overlap; split at measure boundaries.

    events is one voice. Returns its segments and the number of lanes used.
    """
    lanes=[]; result=[]
    for e in events:
        start=frac(e["at"]); end=start+frac(e["duration"])
        lane=next((i for i,stop in enumerate(lanes) if stop<=start),len(lanes))
        if lane==len(lanes):lanes.append(end)
        else:lanes[lane]=end
        segments=[]
        for mi,(a,b,_) in enumerate(bounds):
            lo=max(a,start); hi=min(b,end)
            if lo<hi:segments.append((mi,lo,hi))
        if not segments:
            raise ConversionError("Event outside generated measures")
        if kind(e)=="rest" and len(segments)>1:
            report.add("split-rest", "Rest spans bars; MusicXML expresses it as multiple rests.", "/events/"+e["id"])
        for i,(mi,lo,hi) in enumerate(segments):
            result.append((mi,first_lane+lane,lo,hi,e,i>0,i+1<len(segments)))
    if len(lanes)>1:
        report.add("voice-split", "Overlapping events assigned independent MusicXML voices within one part.", category="normalisation")
    return result,len(lanes)


def part_groups(doc):
    """[(part name, [(voice id, events)])]: voices sharing a part are written together."""
    voices={v["id"]:v for v in doc.get("voices",[])}
    parts={}
    for voice,events in (voice_groups(doc) or {None:[]}).items():
        data=voices.get(voice,{})
        label=("part",data["part"]) if "part" in data else ("voice",voice)
        name=data.get("instrument_hint",data.get("part",voice or "Unspecified"))
        parts.setdefault(label,(name,[]))[1].append((voice,events))
    return list(parts.values())


def notation_marks(doc, report):
    """Checked omc.notation/0.1 content, arranged for writing."""
    body=doc.get("extensions",{}).get(NOTATION_EXTENSION,{})
    place={}
    for number_,(_,members) in enumerate(part_groups(doc)):
        for voice,_ in members:place[voice]=number_
    events={e["id"]:e for e in doc["events"]}
    slurs={}; busy={}
    pairs=sorted(body.get("slurs",[]),key=lambda q:(frac(events[q["from"]]["at"]),-frac(events[q["to"]]["at"]),q["from"],q["to"]))
    for slur in pairs:
        a,b=events[slur["from"]],events[slur["to"]]
        part=place[a.get("voice")]
        slots=busy.setdefault(part,{})
        free=next((n for n in range(1,17) if slots.get(n,Fraction(-1))<frac(a["at"])),None)
        if part!=place[b.get("voice")] or free is None:
            report.add("slur-not-exported","A slur between parts, or beyond 16 at once, cannot be written.","/events/"+a["id"])
            continue
        slots[free]=frac(b["at"])
        slurs.setdefault(a["id"],[]).append(("start",free))
        slurs.setdefault(b["id"],[]).append(("stop",free))
    dynamics={}
    for mark in body.get("dynamics",[]):
        targets={place[v] for v in mark["voices"]} if "voices" in mark else set(place.values())
        for part in targets:dynamics.setdefault(part,[]).append((frac(mark["at"]),mark["mark"]))
    return body.get("events",{}),slurs,dynamics


def grace_groups(doc, report):
    """Grace groups keyed by the event they precede."""
    events={e["id"]:e for e in doc["events"]}; result={}
    for i,group in enumerate(doc.get("extensions",{}).get(GRACE_EXTENSION,{}).get("groups",[])):
        path=f"/extensions/{GRACE_EXTENSION}/groups/{i}"
        for item in group["notes"]:
            for p in item["pitches"]:
                if not 0<=p["octave"]<=9:raise ConversionError("MusicXML octave must be 0..9; OMC octave -1 is outside this profile")
                decimal_string(frac(p.get("alter",[0,1])))
        if "before" not in group:
            report.add("grace-not-exported","Grace group has no following event to attach to.",path)
            continue
        result[group["before"]]=group["notes"]
        if "at" in group and group["at"]!=events[group["before"]]["at"]:
            report.add("grace-position","Grace group was written before a barline or rest; exported directly before its event.",path)
    return result


def write_key(attributes, marker):
    key=element(attributes,"key");element(key,"fifths",int(marker["fifths"]))
    if "mode" in marker:element(key,"mode",marker["mode"])


def write_pitch(node, pitch_value):
    pitch=element(node,"pitch");element(pitch,"step",pitch_value["step"])
    alter=frac(pitch_value.get("alter",[0,1]))
    if alter:element(pitch,"alter",decimal_string(alter))
    element(pitch,"octave",int(pitch_value["octave"]))


def export_musicxml(doc):
    require_valid(doc); report=Report("omc","musicxml-4.0-partwise")
    problems=[e for e in extension_errors(doc) if e.startswith(("/extensions/omc.grace~","/extensions/omc.notation~"))]
    if problems:raise ConversionError("Extension validation failed: "+"; ".join(problems[:5]))
    baseline_losses(doc,report,"MusicXML",(GRACE_EXTENSION,NOTATION_EXTENSION))
    doc=staff_reduction(doc,report)
    marks,slurs,dynamics=notation_marks(doc,report)
    graces=grace_groups(doc,report)
    bounds=measure_bounds(doc,report)
    grid=exact_grid([*times(doc),*(v for a,b,_ in bounds for v in (a,b)),*(at for group in dynamics.values() for at,_ in group)],MAX_DIVISIONS)
    # Reject pitch decimals that cannot be represented exactly.
    for e in doc["events"]:
        if kind(e)=="note":
            if not 0<=e["pitch"]["octave"]<=9:
                raise ConversionError("MusicXML octave must be 0..9; OMC octave -1 is outside this profile")
            decimal_string(frac(e["pitch"].get("alter",[0,1])))
    root=ET.Element("score-partwise",{"version":"4.0"})
    metadata=doc.get("metadata",{})
    if "title" in metadata:element(root,"movement-title",metadata["title"])
    if set(metadata)-{"title"}:
        identification=element(root,"identification")
        for person in metadata.get("creators",[]):
            element(identification,"creator",person["name"],**({"type":person["role"]} if "role" in person else {}))
        if "rights" in metadata:element(identification,"rights",metadata["rights"])
        if "source" in metadata:element(identification,"source",metadata["source"])
    part_list=element(root,"part-list")
    meter={frac(m["at"]):m for m in doc["timeline"]["meter"]}
    tempos={frac(m["at"]):m for m in doc["timeline"]["tempo"]}
    spacer_count=0
    for pi,(part_name,members) in enumerate(part_groups(doc),1):
        pid=f"P{pi}"; score_part=element(part_list,"score-part",id=pid)
        # The part name is a human-facing label; IDs remain format-specific.
        element(score_part,"part-name",part_name)
        events=[e for _,group in members for e in group]
        ids={voice for voice,_ in members}
        keys={}
        for m in doc["timeline"].get("key_signature",[]):
            covered=ids & set(m["voices"]) if "voices" in m else ids
            if not covered:continue
            if covered!=ids:report.add("key-scope","One MusicXML part has one key signature here; the one written applies to all its voices.","/timeline/key_signature")
            keys[frac(m["at"])]=m
        instruments={}
        for e in events:
            if kind(e)=="unpitched":
                sound=e["unpitched"]["sound"]
                if sound not in instruments:
                    iid=f"{pid}-I{len(instruments)+1}"; instruments[sound]=iid
                    instrument=element(score_part,"score-instrument",id=iid)
                    element(instrument,"instrument-name",sound)
        part=element(root,"part",id=pid)
        segments=[]; lane_count=0
        for _,group in members:
            found,used=split_segments(group,bounds,report,lane_count+1)
            segments+=found; lane_count+=used
        lane_count=max(lane_count,1)
        written_meter=None
        if lane_count*len(bounds)>MAX_LANE_MEASURES:
            raise ConversionError("MusicXML profile exceeds 100000 voice-lane measures in one part")
        by_measure={}
        for seg in segments:
            by_measure.setdefault((seg[0],seg[1]),[]).append(seg)
        for mi,(a,b,implicit) in enumerate(bounds):
            attrs={"number":str(mi+1)}
            if implicit:attrs["implicit"]="yes"
            measure=element(part,"measure",**attrs)
            new_meter=a in meter and (int(meter[a]["numerator"]),int(meter[a]["denominator"]))
            if new_meter==written_meter:new_meter=False
            if mi==0 or new_meter or a in keys:
                att=element(measure,"attributes")
                if mi==0:element(att,"divisions",grid)
                if a in keys:write_key(att,keys[a])
                if new_meter:
                    written_meter=new_meter
                    t=element(att,"time");element(t,"beats",int(meter[a]["numerator"]));element(t,"beat-type",int(meter[a]["denominator"]))
            # A key change inside the bar: move there, write it, and move back.
            for at in sorted(t for t in keys if a<t<b):
                element(element(measure,"forward"),"duration",ticks(at-a,grid))
                write_key(element(measure,"attributes"),keys[at])
                element(element(measure,"backup"),"duration",ticks(at-a,grid))
            for at,mark in dynamics.get(pi-1,[]):
                if a<=at<b:
                    direction=element(measure,"direction")
                    element(element(element(direction,"direction-type"),"dynamics"),mark)
                    if at!=a:element(direction,"offset",ticks(at-a,grid))
            # All global directions are in the first part. Offset is relative to measure start.
            if pi==1:
                for at,m in sorted(tempos.items()):
                    if a<=at<b:
                        qpm=frac(m["bpm"])*frac(m["beat"])
                        try: tempo_text=decimal_string(qpm)
                        except ConversionError:
                            scaled=round(qpm*10**9)
                            if scaled<=0:raise ConversionError("Tempo below MusicXML decimal profile resolution")
                            tempo_text=decimal_string(Fraction(scaled,10**9))
                            report.add("tempo-quantisation",f"Quarter-note BPM {qpm} rounded to {tempo_text}.","/timeline/tempo")
                        if frac(m["beat"])!=1:
                            report.add("tempo-beat-normalised","MusicXML playback tempo expressed in quarter notes/minute.","/timeline/tempo","normalisation")
                        direction=element(measure,"direction")
                        met=element(element(direction,"direction-type"),"metronome")
                        element(met,"beat-unit","quarter");element(met,"per-minute",tempo_text)
                        if at!=a:element(direction,"offset",ticks(at-a,grid),sound="yes")
                        element(direction,"sound",tempo=tempo_text)
            # Give every lane a complete measure span. Some independent score
            # readers discard trailing <forward> time and shorten sparse measures.
            # A hidden, explicitly labelled rest expresses the same silent
            # duration without inventing a core rest when the profile reimports it.
            def spacer(duration,lane):
                nonlocal spacer_count
                if duration<0:raise ConversionError("Overlapping segments in one MusicXML export lane")
                if duration==0:return
                spacer_count+=1
                n=element(measure,"note",id=f"omc-spacer-{pid}-M{mi+1}-V{lane}-N{spacer_count}",
                          **{"print-object":"no"})
                element(n,"rest")
                element(n,"duration",ticks(duration,grid))
                element(n,"voice",lane)
            for lane in range(1,lane_count+1):
                if lane>1:
                    element(element(measure,"backup"),"duration",ticks(b-a,grid))
                cursor=a
                for _,_,lo,hi,e,stop_tie,start_tie in sorted(
                        by_measure.get((mi,lane),[]),key=lambda seg:(seg[2],seg[4]["id"])):
                    spacer(lo-cursor,lane)
                    for item in graces.get(e["id"],[]) if not stop_tie else []:
                        for i,p in enumerate(item["pitches"]):
                            g=element(measure,"note")
                            element(g,"grace",**({"slash":"yes"} if item.get("slash") else {}))
                            if i:element(g,"chord")
                            write_pitch(g,p)
                            element(g,"voice",lane)
                            if "type" in item:element(g,"type",item["type"])
                    n=element(measure,"note")
                    k=kind(e)
                    if k=="note":write_pitch(n,e["pitch"])
                    elif k=="rest":element(n,"rest")
                    else:element(n,"unpitched")
                    element(n,"duration",ticks(hi-lo,grid))
                    if k!="rest":
                        for flag,typ in ((stop_tie,"stop"),(start_tie,"start")):
                            if flag:element(n,"tie",type=typ)
                    if k=="unpitched":element(n,"instrument",id=instruments[e["unpitched"]["sound"]])
                    element(n,"voice",lane)
                    own={} if stop_tie else marks.get(e["id"],{})
                    bows=[] if stop_tie else sorted(slurs.get(e["id"],[]),reverse=True)
                    if k!="rest" and (stop_tie or start_tie or bows or "fermata" in own or "articulations" in own):
                        notations=element(n,"notations")
                        for flag,typ in ((stop_tie,"stop"),(start_tie,"start")):
                            if flag:element(notations,"tied",type=typ)
                        for typ,slot in bows:element(notations,"slur",type=typ,number=str(slot))
                        if "articulations" in own:
                            signs=element(notations,"articulations")
                            for sign in own["articulations"]:element(signs,sign)
                        if "fermata" in own:element(notations,"fermata")
                    for lyric in own.get("lyrics",[]):
                        l=element(n,"lyric",**({"number":lyric["verse"]} if "verse" in lyric else {}))
                        if "syllabic" in lyric:element(l,"syllabic",lyric["syllabic"])
                        element(l,"text",lyric["text"])
                    cursor=hi
                spacer(b-cursor,lane)
    if spacer_count:
        report.add("xml-spacer-rests",f"{spacer_count} hidden, labelled spacing rests preserve exact measure and voice-lane lengths.",category="normalisation")
    span=bounds[-1][1]
    if any(at>=span for group in dynamics.values() for at,_ in group):
        report.add("dynamics-after-end","A dynamic mark at or after the end of the piece is not exported.")
    ET.indent(root,space="  ")
    report.add("notation-profile","No engraving, note types or audio rendering inferred.",category="inference")
    data=ET.tostring(root,encoding="utf-8",xml_declaration=True)
    xml_root(data)  # reject text containing characters prohibited in XML
    return data,report


def uncompress(data):
    """The score inside a compressed .mxl file, or the data itself."""
    if not data.startswith(b"PK"):return data
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            def read(name):
                if archive.getinfo(name).file_size>MAX_XML_BYTES:raise ConversionError("Compressed MusicXML is larger than 64 MB")
                return archive.read(name)
            names=archive.namelist()
            if "META-INF/container.xml" in names:
                container=safe_xml(read("META-INF/container.xml"))
                files=[n.get("full-path") for n in container.iter() if n.tag.rpartition("}")[2]=="rootfile"]
            else:files=[n for n in names if n.endswith((".xml",".musicxml"))]
            if not files or files[0] not in names:raise ConversionError("Compressed MusicXML names no score")
            return read(files[0])
    except (zipfile.BadZipFile,NotImplementedError,RuntimeError) as e:
        raise ConversionError(f"Invalid compressed MusicXML: {e}") from e


def safe_xml(data):
    # ElementTree does not retrieve the external MusicXML DTD. Disallow entity declarations.
    # Search after decoding to cover UTF-16 and Unicode input; this profile accepts UTF-8 only.
    try: raw=data.decode("utf-8-sig")
    except UnicodeError as e:raise ConversionError("MusicXML profile requires UTF-8") from e
    if re.search(r"<!\s*ENTITY\b",raw,re.IGNORECASE):
        raise ConversionError("XML entity declarations are not supported")
    try:root=ET.fromstring(raw)
    except ET.ParseError as e:raise ConversionError(f"Invalid MusicXML: {e}") from e
    return root


def xml_root(data):
    root=safe_xml(data)
    if root.tag!="score-partwise":
        raise ConversionError("Only MusicXML score-partwise is supported")
    return root


def metronome_qpm(direction):
    met=direction.find("direction-type/metronome")
    if met is None:return None
    units=met.findall("beat-unit")
    per=met.findtext("per-minute")
    if len(units)!=1 or units[0].text not in BEAT_LENGTHS or not per:
        return None
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)",per.strip()):
        return None
    dots=len(met.findall("beat-unit-dot"))
    return number(per,"per-minute") * BEAT_LENGTHS[units[0].text] * (2-Fraction(1,2**dots))


def read_transpose(node):
    """(diatonic steps, semitones) from written to sounding pitch."""
    chromatic=number(node.findtext("chromatic","0"),"chromatic")
    octaves=integer(node.findtext("octave-change","0"),"octave-change")
    if chromatic.denominator!=1 or node.find("double") is not None:
        raise ConversionError("Microtonal or doubled MusicXML transposition is unsupported")
    chromatic=int(chromatic)
    if node.find("diatonic") is not None:diatonic=integer(node.findtext("diatonic"),"diatonic")
    else:
        # Name the usual interval for this many semitones.
        size=(0,1,1,2,2,3,3,4,5,5,6,6)[abs(chromatic)%12]+7*(abs(chromatic)//12)
        diatonic=size if chromatic>=0 else -size
    return diatonic+7*octaves,chromatic+12*octaves


def transpose_pitch(pitch, shift):
    diatonic,chromatic=shift
    if not diatonic and not chromatic:return pitch
    place=STEPS.index(pitch["step"])+7*pitch["octave"]
    target=place+diatonic
    height=lambda q:12*(q//7)+SEMITONES[q%7]
    alter=frac(pitch.get("alter",[0,1]))+height(place)+chromatic-height(target)
    while abs(alter)>2:
        # Respell rather than write a triple accidental.
        step=1 if alter>0 else -1
        alter+=height(target)-height(target+step);target+=step
    if not -1<=target//7<=9:raise ConversionError("Transposed pitch is outside octaves -1..9")
    result=dict(step=STEPS[target%7],octave=target//7)
    if alter:result["alter"]=pair(alter)
    return result


def transpose_fifths(fifths, shift, report):
    result=fifths+7*shift[1]-12*shift[0]
    if not -7<=result<=7:
        report.add("key-respelled","Concert key signature would exceed seven accidentals; written as its enharmonic equivalent.",category="normalisation")
        while result>7:result-=12
        while result<-7:result+=12
    return result


def read_marks(node, discarded):
    """Articulations, fermata, slurs and lyrics of one written note."""
    marks={}; slurs=[]
    for group in node.findall("notations"):
        for child in group:
            if child.tag=="tied":continue
            if child.tag=="slur" and child.get("type") in ("start","stop"):slurs.append((child.get("type"),child.get("number","1")))
            elif child.tag=="fermata":marks["fermata"]=True
            elif child.tag=="articulations":
                for sign in child:
                    if sign.tag in ARTICULATIONS:
                        signs=marks.setdefault("articulations",[])
                        if sign.tag not in signs:signs.append(sign.tag)
                    else:discarded["articulation "+sign.tag]+=1
            elif child.tag!="slur":discarded["notation "+child.tag]+=1
    for lyric in node.findall("lyric"):
        texts=[t.text for t in lyric.findall("text") if t.text]
        if not texts:
            discarded["lyric without text"]+=1
            continue
        entry={}
        if lyric.get("number"):entry["verse"]=lyric.get("number")
        entry["text"]=" ".join(texts)
        if lyric.findtext("syllabic") in ("single","begin","middle","end"):entry["syllabic"]=lyric.findtext("syllabic")
        marks.setdefault("lyrics",[]).append(entry)
    return marks,slurs


def note_payload(node, instruments, report, shift=(0,0)):
    matches=[k for k in ("pitch","rest","unpitched") if node.find(k) is not None]
    if len(matches)!=1:raise ConversionError("MusicXML note must contain exactly one pitch/rest/unpitched")
    k=matches[0]
    if k=="rest":return {"kind":"rest"}
    if k=="pitch":
        p=node.find("pitch");step=p.findtext("step")
        octave=integer(p.findtext("octave"),"octave")
        if not 0<=octave<=9:raise ConversionError("MusicXML octave must be 0..9")
        pitch=dict(step=step,octave=octave)
        alter=number(p.findtext("alter","0"),"alter")
        if step not in tuple(STEPS):raise ConversionError(f"Invalid MusicXML pitch step: {step!r}")
        if alter:pitch["alter"]=pair(alter)
        return dict(kind="note",pitch=transpose_pitch(pitch,shift))
    instrumental=node.find("instrument")
    iid=instrumental.get("id") if instrumental is not None else None
    name=instruments.get(iid)
    if not name:
        name="unpitched"
        report.add("unpitched-sound-unspecified","Unpitched note has no resolvable instrument name; retained as generic unpitched sound.",category="inference")
    return dict(kind="unpitched",unpitched={"sound":name})


def parse_part(part, instruments, report):
    """Parse each measure relative to its start; align parts after all are read."""
    div=Fraction(1); meter_length=Fraction(4); result=[]; discarded=Counter(); spacers=0; shift=(0,0); moved=False
    for mi,measure in enumerate(part.findall("measure")):
        if mi>=MAX_MEASURES:raise ConversionError("MusicXML profile exceeds 10000 measures")
        cursor=Fraction(0); high=Fraction(0); last=None; events=[]; markers=[]; graces=[]; dynamics=[]
        nominal=meter_length
        for node in measure:
            tag=node.tag
            if tag=="attributes":
                v=node.findtext("divisions")
                if v is not None:
                    div=number(v,"divisions")
                    if div<=0:raise ConversionError("MusicXML divisions must be positive")
                changes={read_transpose(t) for t in node.findall("transpose")}
                if len(changes)>1:raise ConversionError("Staves of one part with different transpositions are unsupported")
                if changes:
                    shift=changes.pop();moved=moved or shift!=(0,0)
                for t in node.findall("time"):
                    if len(t.findall("beats"))!=1 or len(t.findall("beat-type"))!=1 or t.find("senza-misura") is not None:
                        raise ConversionError("Composite or unmeasured MusicXML meter is unsupported")
                    numerator=integer(t.findtext("beats"),"beats");den=integer(t.findtext("beat-type"),"beat-type")
                    if numerator<=0 or den<=0:raise ConversionError("Invalid MusicXML meter")
                    meter_length=Fraction(numerator*4,den)
                    if cursor==0:nominal=meter_length
                    markers.append(("meter",cursor,dict(numerator=numerator,denominator=den)))
                for k in node.findall("key"):
                    if k.findtext("fifths") is None:raise ConversionError("Nontraditional MusicXML key signatures are unsupported")
                    fields=dict(fifths=transpose_fifths(integer(k.findtext("fifths"),"fifths"),shift,report))
                    mode=k.findtext("mode")
                    if mode in MODES:fields["mode"]=mode
                    elif mode is not None:report.add("key-mode",f"Mode {mode!r} omitted; written fifths retained.")
                    markers.append(("key",cursor,fields))
                for child in node:
                    if child.tag not in ("divisions","time","key","transpose"):discarded[child.tag]+=1
            elif tag in ("backup","forward"):
                duration=number(node.findtext("duration"),tag+" duration")/div
                if duration<0:raise ConversionError("Backup/forward duration must not be negative")
                cursor += duration if tag=="forward" else -duration
                if cursor<0:raise ConversionError("MusicXML backup crosses measure start")
                high=max(high,cursor);last=None
            elif tag=="note":
                grace=node.find("grace")
                if node.find("cue") is not None:
                    # Cue notes show another player's music; they are not this part's sound.
                    discarded["cue note"]+=1
                    if grace is None:
                        if node.find("chord") is None:
                            cursor+=number(node.findtext("duration"),"cue duration")/div
                            high=max(high,cursor)
                        last=None
                    continue
                if grace is not None:
                    payload=note_payload(node,instruments,report,shift)
                    if payload["kind"]!="note":raise ConversionError("Only pitched grace notes are supported")
                    graces.append(dict(at=cursor,order=len(events),voice=node.findtext("voice","1"),pitch=payload["pitch"],
                                       chord=node.find("chord") is not None,slash=grace.get("slash")=="yes",
                                       type=node.findtext("type"),tied=any(t.get("type")=="start" for t in node.findall("tie"))))
                    for name in set(grace.attrib)-{"slash"}:discarded["grace "+name]+=1
                    for child in node:
                        if child.tag not in ("grace","pitch","voice","chord","tie","type"):discarded[child.tag]+=1
                    continue
                duration=number(node.findtext("duration"),"note duration")/div
                if duration<=0:raise ConversionError("MusicXML note duration must be positive")
                voice=node.findtext("voice","1")
                chord=node.find("chord") is not None
                if chord:
                    # The chord sign fixes the time, even if the voice is written differently.
                    if last is None:raise ConversionError("Chord note has no preceding note")
                    onset=last[0]
                else:
                    onset=cursor;cursor+=duration;last=(onset,voice)
                high=max(high,onset+duration,cursor)
                payload=note_payload(node,instruments,report,shift)
                ties={t.get("type") for t in node.findall("tie")}
                if not ties:
                    ties={t.get("type") for t in node.findall("notations/tied") if t.get("type") in ("start","stop")}
                if not ties<= {"start","stop"}:raise ConversionError("Unsupported MusicXML tie type")
                if payload["kind"]=="rest" and ties:raise ConversionError("Tied rest is unsupported")
                if (payload["kind"]=="rest" and not chord and not ties
                        and node.get("print-object")=="no" and SPACER_ID.fullmatch(node.get("id",""))
                        and {child.tag for child in node}=={"rest","duration","voice"}
                        and len(node)==3 and not node.find("rest").attrib and len(node.find("rest"))==0):
                    # Reserved profile marker only; unlabelled hidden rests remain
                    # explicit source rest events. Timing still advances above.
                    spacers+=1
                    last=None
                    continue
                marks,slurs=read_marks(node,discarded)
                if payload["kind"]=="rest" and (marks or slurs):
                    discarded["mark on a rest"]+=1;marks,slurs={},[]
                events.append((onset,duration,voice,payload,ties,marks,slurs))
                for child in node:
                    if child.tag not in ("pitch","rest","unpitched","duration","voice","chord","tie","instrument","notations","lyric"):discarded[child.tag]+=1
                if node.attrib:discarded["note attributes"]+=1
            elif tag in ("direction","sound"):
                direction_offset=node.find("offset") if tag=="direction" else None
                offset=number(direction_offset.text,"offset")/div if direction_offset is not None else Fraction(0)
                sound=node.find("sound") if tag=="direction" else node
                tempo=sound.get("tempo") if sound is not None else None
                if tempo is not None:
                    playback_offset=sound.find("offset")
                    if playback_offset is not None:
                        offset=number(playback_offset.text,"sound offset")/div
                    elif direction_offset is not None and direction_offset.get("sound")!="yes":
                        offset=Fraction(0)

                met=metronome_qpm(node) if tag=="direction" else None
                qpm=number(tempo,"sound tempo") if tempo is not None else met
                if qpm is not None:
                    if qpm<=0:raise ConversionError("MusicXML tempo must be positive")
                    if met is not None and met!=qpm:
                        report.add("tempo-conflict","Printed metronome and playback tempo differ; playback sound tempo used.")
                    markers.append(("tempo",cursor+offset,dict(bpm=pair(qpm),beat=[1,1])))
                rest_of_it=False
                for kind_ in node.findall("direction-type"):
                    for child in kind_:
                        found=[d.tag for d in child if d.tag in DYNAMICS] if child.tag=="dynamics" else []
                        dynamics+=[(cursor+offset,mark) for mark in found]
                        if child.tag!="metronome" and len(found)!=max(1,len(child)):rest_of_it=True
                if rest_of_it or (sound is not None and set(sound.attrib)-{"tempo",*JUMP_SOUNDS}):discarded["direction/performance metadata"]+=1
            elif tag=="barline":
                # Repeats and endings are handled across parts by play_order.
                if any(child.tag not in ("repeat","ending") for child in node):discarded["barline"]+=1
            else:
                discarded[tag]+=1
        if any(at<0 for _,at,_ in markers):raise ConversionError("Marker crosses measure start")
        high=max([high]+[at for _,at,_ in markers])
        result.append(dict(events=events, markers=markers, graces=graces, dynamics=dynamics, span=high, nominal=nominal,
                           implicit=measure.get("implicit")=="yes"))
    if not result:raise ConversionError("MusicXML part contains no measures")
    if moved:
        report.add("transposed","A transposing part was converted to sounding pitch, with its key signature.",category="normalisation")
    if spacers:
        report.add("xml-spacer-rests",f"{spacers} labelled hidden spacing rests mapped to gaps rather than core rest events.",category="normalisation")
    for code,count in sorted(discarded.items()):
        report.add("xml-unmapped",f"{count} {code} element(s)/attributes not represented.")
    return result


def settle_keys(found, part_voice_ids, report):
    """{time: fields, or a list of fields scoped by voices}.

    found maps a time to (part index, fields) in reading order. If all signatures
    written at a time have the same fifths, one applies to everybody; the mode is
    only a label, kept unless parts contradict each other. Otherwise each
    signature applies to the voices of its own parts.
    """
    result={}
    for at,entries in sorted(found.items()):
        by_part={}
        for part,fields in entries:
            if by_part.get(part,fields)["fifths"]!=fields["fifths"]:raise ConversionError(f"Conflicting key markers at quarter-note {at}")
            by_part.setdefault(part,dict(fields)).update(fields)
        groups={}
        for part,fields in by_part.items():groups.setdefault(fields["fifths"],[]).append(part)
        scoped=[]
        for fifths,members in groups.items():
            fields=dict(fifths=fifths)
            labels={by_part[p]["mode"] for p in members if "mode" in by_part[p]}
            if len(labels)==1:fields["mode"]=labels.pop()
            elif labels:
                report.add("key-mode-conflict",f"Parts label the mode differently at quarter-note {at} under one key signature; mode omitted, fifths retained.","/timeline/key_signature")
            if len(groups)>1:
                ids=[v for p in members for v in part_voice_ids.get(p,[])]
                if not ids:continue
                fields["voices"]=ids
            scoped.append(fields)
        if scoped:result[at]=scoped
    return result


def part_voices(measures):
    return {e[2] for m in measures for e in m["events"]}


def restore_markers(parsed, order, offsets, merge):
    """After a jump, meter, tempo and key return to their written state there.

    Returns the meter in force where each written measure starts.
    """
    count=len(parsed[0][1])
    defaults={"meter":dict(numerator=4,denominator=4),"tempo":dict(bpm=[120,1],beat=[1,1])}
    def slots(i):
        """Markers of written measure i as (slot, time, fields); keys belong to a part."""
        return sorted((((name,p if name=="key" else None),at,fields) for p,(_,measures) in enumerate(parsed)
                       for name,at,fields in measures[i]["markers"]),key=lambda m:m[1])
    everything=[slots(i) for i in range(count)]
    start={("meter",None):defaults["meter"],("tempo",None):defaults["tempo"]}
    state=dict(start); written=[]
    for found in everything:
        written.append(dict(state))
        for slot,_,fields in found:state[slot]=fields
    current=dict(start)
    for play,i in enumerate(order):
        if play and i!=order[play-1]+1:
            own={slot for slot,at,_ in everything[i] if at==0}
            for slot in current.keys()|written[i].keys():
                fields=written[i].get(slot)
                if slot in own or fields==current.get(slot):continue
                if fields is None:raise ConversionError("Repeat returns to a passage with no written key signature")
                merge(slot[0],offsets[play],fields,slot[1])
        current=dict(written[i])
        for slot,_,fields in everything[i]:current[slot]=fields
    return [w["meter",None] for w in written]


def import_musicxml(data,identifier="imported-musicxml",play=None):
    """play is an optional playing order such as "1-28,1-55", which replaces the written signs."""
    root=xml_root(uncompress(data));report=Report("musicxml-4.0-partwise","omc/0.6")
    parts=root.findall("part")
    if not parts:raise ConversionError("Missing MusicXML parts")
    part_names={}
    instrument_names={}
    part_ids=set()
    for sp in root.findall("part-list/score-part"):
        pid=sp.get("id")
        if not pid or pid in part_ids:raise ConversionError("Missing/duplicate score-part id")
        part_ids.add(pid);part_names[pid]=sp.findtext("part-name") or ""
        for si in sp.findall("score-instrument"):
            iid=si.get("id")
            if not iid or iid in instrument_names:raise ConversionError("Missing/duplicate score-instrument id")
            instrument_names[iid]=si.findtext("instrument-name") or ""
    parsed=[];seen=set()
    for part in parts:
        pid=part.get("id")
        if not pid or pid in seen or pid not in part_names:raise ConversionError("Missing, duplicate or undeclared part id")
        seen.add(pid);parsed.append((pid,parse_part(part,instrument_names,report)))
    if seen!=part_ids:raise ConversionError("Declared score parts and actual parts do not match")
    if len({len(m) for _,m in parsed})!=1:raise ConversionError("MusicXML parts have different measure counts; alignment ambiguous")
    count=len(parsed[0][1]);spans=[]
    for i in range(count):
        aligned=[m[i] for _,m in parsed]
        span=max(m["span"] for m in aligned)
        if i<count-1 and not any(m["implicit"] for m in aligned):
            nominal=max(m["nominal"] for m in aligned)
            if 0<span<nominal and all(m["span"]==span and m["nominal"]==nominal for m in aligned):
                # Some writers (including repeat expansion) omit pickup/partial
                # flags even when every part encodes the same shorter span.
                # Prefer the agreed explicit musical extent, and disclose the
                # ambiguity instead of silently inserting a whole-bar pause.
                report.add("partial-measure-inferred",
                           f"Aligned measure {i+1} has a common written span {span} shorter than nominal {nominal}; used the written span.",
                           category="inference")
            elif span<nominal:
                report.add("measure-padding-inferred",
                           f"Aligned measure {i+1} has empty or differing part spans; used nominal meter length {nominal}.",
                           category="inference")
                span=nominal
        if span==0 and i<count-1:raise ConversionError("Empty implicit measure has ambiguous length")
        spans.append(span)
    written_parts=[part.findall("measure") for part in parts]
    if play is not None:
        order=given_order(play,count,MAX_MEASURES)
        report.add("play-order-given",f"The playing order was given by the user: {play}. Written repeats and jumps were not followed.",category="inference")
    else:
        signs=collect_signs(written_parts,lambda text:JUMP_TEXT.search(text) is not None)
        marks=agreed_marks(written_parts) or [(False,None,None)]*count
        order,assumption=full_order(marks,signs,MAX_MEASURES)
        if signs.jumps:
            report.add("jump-expanded","A da capo or dal segno is written out. On the return, repeats are not taken and only last endings are played"+(f"; assumed that {assumption}." if assumption else "."),category="inference")
        if any(lost_ending_starts(m) for m in written_parts):
            report.add("ending-start-inferred","A first ending has no written start; it was given the length of the ending that follows.",category="inference")
    if order!=list(range(count)) and spans[-1]==0:raise ConversionError("Empty measure inside a repeated score has ambiguous length")
    if order!=list(range(count)):
        report.add("repeats-expanded",f"{count} written measures became {len(order)} in linear time; the written repeat signs and endings are not retained.",category="normalisation")
    offsets=[];base=Fraction(0)
    for i in order:
        offsets.append(base);base+=spans[i]
    if len(order)*len(parts)>MAX_LANE_MEASURES:
        raise ConversionError("MusicXML profile exceeds 100000 expanded part-measures")
    meter,tempo,keys={},{},{}
    targets={"meter":meter,"tempo":tempo}
    def merge(name,at,fields,part=None):
        if name=="key":keys.setdefault(at,[]).append((part,fields))
        elif targets[name].setdefault(at,fields)!=fields:
            # OMC has one meter and one tempo for everyone at a time. Positions are exact either way.
            if name=="tempo":
                report.add("tempo-conflict",f"Two tempos at quarter-note {at}; the first written is used.","/timeline/tempo")
            else:
                report.add("meter-conflict",f"Parts have different meters at quarter-note {at}; the first part's meter is used for all. Note positions are not affected.","/timeline/meter")
    meters=restore_markers(parsed,order,offsets,merge)
    # Bars are counted from meter markers, so restate the meter after a bar that
    # is shorter or longer than its meter: a pickup, or a bar split by a repeat.
    extra=set()
    for play,i in enumerate(order[:-1]):
        nominal=max(m[i]["nominal"] for _,m in parsed); following=order[play+1]
        if spans[i]!=nominal and not any(name=="meter" and at==0 for _,m in parsed for name,at,_ in m[following]["markers"]):
            if offsets[play+1] not in meter:
                meter[offsets[play+1]]=dict(meters[following]);extra.add(offsets[play+1])
    voices={};events=[];pending={};groups=[]
    part_voice_ids={};notation={};slurs=[];dynamics=[];loose=Counter()
    for pi,(pid,measures) in enumerate(parsed,1):
        waiting={}; grace_ties={}; ends={}; run=0
        for play,mi in enumerate(order):
            m=measures[mi];offset=offsets[play]
            if play and mi!=order[play-1]+1:
                # A tie cannot cross a jump in playing order.
                for name in [k for k in pending if k[0] in {f"p{pi}:v{v}" for v in part_voices(measures)}]:
                    pending.pop(name);report.add("tie-ended-at-jump",f"Tie in part {pid} ends at the repeat or ending boundary before written measure {mi+1}.",category="inference")
                grace_ties.clear();jumped=True
                run+=1  # nor can a slur
            else:jumped=False
            for name,at,fields in m["markers"]:merge(name,offset+at,fields,pi-1)
            dynamics+=[(pi-1,offset+at,mark) for at,mark in m["dynamics"] if at>=0]
            queue=list(m["graces"])
            def take_graces(limit):
                while queue and queue[0]["order"]<=limit:
                    g=queue.pop(0);vid=f"p{pi}:v{g['voice']}"
                    notes=waiting.setdefault(vid,dict(at=offset+g["at"],notes=[]))["notes"]
                    if g["chord"]:
                        if not notes:raise ConversionError("Grace chord note has no preceding grace note")
                        notes[-1]["pitches"].append(g["pitch"])
                    else:
                        item=dict(pitches=[g["pitch"]])
                        if g["slash"]:item["slash"]=True
                        if g["type"] in GRACE_TYPES:item["type"]=g["type"]
                        notes.append(item)
                    if g["tied"]:grace_ties.setdefault(vid,set()).add(repr(dict(kind="note",pitch=g["pitch"])))
            for order_in_measure,(onset,duration,v,payload,ties,marks,bows) in enumerate(m["events"]):
                take_graces(order_in_measure)
                vid=f"p{pi}:v{v}"
                if vid not in voices:
                    voices[vid]={"id":vid}
                    if part_names[pid]:voices[vid]["instrument_hint"]=part_names[pid]
                    part_voice_ids.setdefault(pi-1,[]).append(vid)
                when=offset+onset
                sound_key=repr(payload)
                pending_key=(vid,sound_key)
                if "stop" in ties and pending_key not in pending:
                    if sound_key in grace_ties.get(vid,()):
                        grace_ties[vid].discard(sound_key);ties=ties-{"stop"}
                        report.add("grace-tie","A tie from a grace note is not retained; the main note keeps its written length.")
                    elif jumped and onset==0:
                        ties=ties-{"stop"}
                        report.add("tie-restarted-after-jump",f"Tie into written measure {mi+1} has no source after the jump; the note is sounded again.",category="inference")
                if "stop" in ties and (pending_key not in pending or frac(pending[pending_key]["at"])+frac(pending[pending_key]["duration"])!=when):
                    # The tie joins nothing here. Keep both notes as written.
                    pending.pop(pending_key,None);ties=ties-{"stop"};loose["tie"]+=1
                if "stop" in ties:
                    event=pending[pending_key]
                    event["duration"]=pair(frac(event["duration"])+duration)
                    if "start" not in ties:pending.pop(pending_key)
                else:
                    event=dict(id=f"e{len(events)+1}",voice=vid,at=pair(when),duration=pair(duration),**payload)
                    events.append(event)
                    if payload["kind"]!="rest" and vid in waiting:
                        group=waiting.pop(vid)
                        groups.append(dict(before=event["id"],voice=vid,at=pair(group["at"]),notes=group["notes"]))
                    if "start" in ties:
                        if pending_key in pending:loose["tie"]+=1
                        pending[pending_key]=event
                if marks:
                    own=notation.setdefault(event["id"],{})
                    for name,value in marks.items():
                        if isinstance(value,list):own[name]=own.get(name,[])+[x for x in value if x not in own.get(name,[])]
                        else:own[name]=value
                for typ,slot in bows:
                    ends.setdefault((run,slot),[]).append((when,typ=="start",len(events),event))
            take_graces(len(m["events"]))
        # Voices are written one after another, so match slur ends by time.
        for marks_ in ends.values():
            first=None
            for _,starts,_,event in sorted(marks_,key=lambda q:q[:3]):
                if starts:
                    if first is not None:loose["slur"]+=1
                    first=event
                elif first is not None and frac(first["at"])<frac(event["at"]):
                    slurs.append({"from":first["id"],"to":event["id"]});first=None
                else:loose["slur"]+=1
            if first is not None:loose["slur"]+=1
        for vid,group in waiting.items():
            if vid not in voices:
                voices[vid]={"id":vid};part_voice_ids.setdefault(pi-1,[]).append(vid)
            groups.append(dict(voice=vid,at=pair(group["at"]),notes=group["notes"]))
    loose["tie"]+=len(pending)
    for what,code,text in (("tie","tie-unresolved","tie(s) join no matching neighbour; the notes are kept separately, as written"),
                           ("slur","slur-unresolved","slur(s) have no matching start or end and are omitted")):
        if loose[what]:report.add(code,f"{loose[what]} {text}.")
    # A restatement on an ordinary barline of the same meter says nothing.
    last=None
    for at,fields in sorted(meter.items()):
        if last is not None and fields==last[1] and (at-last[0])%Fraction(fields["numerator"]*4,fields["denominator"])==0:
            del meter[at];continue
        last=(at,fields)
    restated=len(extra & set(meter))
    if restated:
        report.add("bar-restart",f"The meter is restated {restated} time(s) after a bar of irregular length, so that later bars start in the right place.","/timeline/meter","normalisation")
    key=settle_keys(keys,part_voice_ids,report)
    for part,ids in part_voice_ids.items():
        if len(ids)>1:
            for vid in ids:voices[vid]["part"]=f"p{part+1}"
    extensions={}
    marks={}
    if notation:marks["events"]=notation
    if slurs:marks["slurs"]=slurs
    if dynamics:
        everyone=len(parsed)==1
        marks["dynamics"]=[dict(at=pair(at),mark=mark,**({} if everyone else {"voices":part_voice_ids[part]}))
                           for part,at,mark in sorted(dynamics,key=lambda d:(d[1],d[0])) if everyone or part in part_voice_ids]
        if not marks["dynamics"]:del marks["dynamics"]
    if marks:extensions[NOTATION_EXTENSION]=marks
    if groups:
        extensions[GRACE_EXTENSION]={"groups":groups}
        report.add("grace-extension",f"{len(groups)} grace-note group(s) kept in {GRACE_EXTENSION}; they take no core time.",category="normalisation")
    if any(v.get("instrument_hint") for v in voices.values()):
        report.add("part-name-hint","Part names imported as non-authoritative instrument hints, not instrument assignments.",category="inference")
    report.add("xml-identity","Identifiers generated per part/voice; tie chains joined into single events.",category="normalisation")
    metadata={}
    title=(root.findtext("movement-title") or root.findtext("work/work-title") or "").strip()
    if title:metadata["title"]=title
    creators=[dict(name=c.text.strip(),**({"role":c.get("type")} if c.get("type") else {}))
              for c in root.findall("identification/creator") if (c.text or "").strip()]
    if creators:metadata["creators"]=creators
    for tag in ("rights","source"):
        text=(root.findtext("identification/"+tag) or "").strip()
        if text:metadata[tag]=text
    for tag in ("identification/encoding","identification/miscellaneous","defaults","credit"):
        if root.find(tag) is not None:report.add("xml-document-metadata",f"MusicXML {tag} metadata not represented.")
    return make_document(identifier,meter,tempo,key,list(voices.values()),events,report,extensions,base,metadata),report
