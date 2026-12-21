"""Uncompressed MusicXML score-partwise interchange profile.

Exact rational score timing and finite-decimal chromatic alterations.
Repeats become linear time and grace notes an extension. No score engraving
or inferred transposition.
"""
from collections import Counter
from fractions import Fraction
import re
import xml.etree.ElementTree as ET

from .common import (ConversionError, Report, baseline_losses, exact_grid, frac,
                     kind, make_document, merge_marker, pair, require_valid,
                     ticks, times, voice_groups)
from .repeats import agreed_marks, play_order

BEAT_LENGTHS = {"whole":Fraction(4), "half":Fraction(2), "quarter":Fraction(1),
                "eighth":Fraction(1,2), "16th":Fraction(1,4), "32nd":Fraction(1,8),
                "64th":Fraction(1,16), "128th":Fraction(1,32)}
MAX_DIVISIONS = 1_000_000
MAX_MEASURES = 10000
MAX_LANE_MEASURES = 100000
JUMP_TEXT = re.compile(r"\bD\.?\s?[CS]\b|\b[Dd]a\s+[Cc]apo\b|\b[Dd]al\s+[Ss]egno\b|\bDA\s+CAPO\b|\bDAL\s+SEGNO\b")
GRACE_EXTENSION = "omc.grace/0.1"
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
    meter={frac(m["at"]):m for m in doc["timeline"]["meter"]}
    keys={frac(m["at"]):m for m in doc["timeline"].get("key_signature",[])}
    cuts=sorted(set(meter)|set(keys))
    end=max((frac(e["at"])+frac(e["duration"]) for e in doc["events"]),default=Fraction(0))
    last_marker=max((frac(m["at"]) for markers in doc["timeline"].values() for m in markers),default=Fraction(0))
    start=Fraction(0); current=meter[start]; out=[]
    meter_reported=False
    while start < end or start <= last_marker or not out:
        if len(out)>=MAX_MEASURES:
            raise ConversionError("MusicXML profile exceeds 10000 measures")
        current=meter.get(start,current)
        bar=Fraction(int(current["numerator"])*4,int(current["denominator"]))
        if bar<=0:
            raise ConversionError("Invalid meter length")
        finish=start+bar
        later=next((v for v in cuts if start < v < finish),None)
        if later is not None:
            finish=later
            if not meter_reported:
                report.add("partial-measures", "An interior meter/key marker starts a new implicit partial measure.", "/timeline", "normalisation")
                meter_reported=True
        if end>start and end<finish and last_marker<end:
            finish=end
        out.append((start,finish,finish-start!=bar))
        start=finish
    return out


def split_segments(events,bounds,report):
    """Assign independent lanes where events overlap; split at measure boundaries."""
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
            result.append((mi,lane+1,lo,hi,e,i>0,i+1<len(segments)))
    if len(lanes)>1:
        report.add("voice-split", "Overlapping events assigned independent MusicXML voices within one part.", category="normalisation")
    return result


def grace_groups(doc, report):
    """Validated grace groups keyed by the event they precede."""
    extension=doc.get("extensions",{}).get(GRACE_EXTENSION)
    if extension is None:return {}
    if set(extension)!={"groups"} or not isinstance(extension["groups"],list):
        raise ConversionError(f"{GRACE_EXTENSION} must contain exactly a groups list")
    events={e["id"]:e for e in doc["events"]}; result={}
    for i,group in enumerate(extension["groups"]):
        path=f"/extensions/{GRACE_EXTENSION}/groups/{i}"
        if not isinstance(group,dict) or set(group)-{"before","voice","at","notes"} or not isinstance(group.get("notes"),list) or not group["notes"]:
            raise ConversionError(f"{path}: expected notes and optional before, voice, at")
        for item in group["notes"]:
            if (not isinstance(item,dict) or set(item)-{"pitches","slash","type"} or not isinstance(item.get("pitches"),list) or not item["pitches"]
                    or not isinstance(item.get("slash",False),bool) or item.get("type","eighth") not in GRACE_TYPES):
                raise ConversionError(f"{path}: invalid grace note")
            # The core schema and semantic rules define what a pitch is.
            probe=dict(spec=doc["spec"],id="grace",timeline=doc["timeline"],
                       events=[dict(id=str(n),at=[0,1],duration=[1,1],pitch=p) for n,p in enumerate(item["pitches"])])
            require_valid(probe)
            for p in item["pitches"]:
                if not 0<=p["octave"]<=9:raise ConversionError("MusicXML octave must be 0..9; OMC octave -1 is outside this profile")
                decimal_string(frac(p.get("alter",[0,1])))
        before=group.get("before")
        if before is None:
            report.add("grace-not-exported","Grace group has no following event to attach to.",path)
        elif before not in events or kind(events[before])=="rest" or before in result:
            raise ConversionError(f"{path}: before must name one sounding event, once")
        else:
            result[before]=group["notes"]
            if "at" in group and group["at"]!=events[before]["at"]:
                report.add("grace-position","Grace group was written before a barline or rest; exported directly before its event.",path)
    return result


def write_pitch(node, pitch_value):
    pitch=element(node,"pitch");element(pitch,"step",pitch_value["step"])
    alter=frac(pitch_value.get("alter",[0,1]))
    if alter:element(pitch,"alter",decimal_string(alter))
    element(pitch,"octave",int(pitch_value["octave"]))


def export_musicxml(doc):
    require_valid(doc); report=Report("omc/0.4","musicxml-4.0-partwise")
    baseline_losses(doc,report,"MusicXML",(GRACE_EXTENSION,))
    graces=grace_groups(doc,report)
    bounds=measure_bounds(doc,report)
    grid=exact_grid([*times(doc),*(v for a,b,_ in bounds for v in (a,b))],MAX_DIVISIONS)
    # Reject pitch decimals that cannot be represented exactly.
    for e in doc["events"]:
        if kind(e)=="note":
            if not 0<=e["pitch"]["octave"]<=9:
                raise ConversionError("MusicXML octave must be 0..9; OMC octave -1 is outside this profile")
            decimal_string(frac(e["pitch"].get("alter",[0,1])))
    root=ET.Element("score-partwise",{"version":"4.0"})
    element(root,"movement-title",doc["id"])
    part_list=element(root,"part-list")
    groups=voice_groups(doc)
    if not groups:groups={None:[]}
    voices={v["id"]:v for v in doc.get("voices",[])}
    meter={frac(m["at"]):m for m in doc["timeline"]["meter"]}
    keys={frac(m["at"]):m for m in doc["timeline"].get("key_signature",[])}
    tempos={frac(m["at"]):m for m in doc["timeline"]["tempo"]}
    spacer_count=0
    for pi,(voice,events) in enumerate(groups.items(),1):
        pid=f"P{pi}"; score_part=element(part_list,"score-part",id=pid)
        # The part name is a human-facing label; IDs remain format-specific.
        element(score_part,"part-name",voices.get(voice,{}).get("instrument_hint",voice or "Unspecified"))
        instruments={}
        for e in events:
            if kind(e)=="unpitched":
                sound=e["unpitched"]["sound"]
                if sound not in instruments:
                    iid=f"{pid}-I{len(instruments)+1}"; instruments[sound]=iid
                    instrument=element(score_part,"score-instrument",id=iid)
                    element(instrument,"instrument-name",sound)
        part=element(root,"part",id=pid)
        segments=split_segments(events,bounds,report)
        lane_count=max((seg[1] for seg in segments),default=1)
        if lane_count*len(bounds)>MAX_LANE_MEASURES:
            raise ConversionError("MusicXML profile exceeds 100000 voice-lane measures in one part")
        by_measure={}
        for seg in segments:
            by_measure.setdefault((seg[0],seg[1]),[]).append(seg)
        for mi,(a,b,implicit) in enumerate(bounds):
            attrs={"number":str(mi+1)}
            if implicit:attrs["implicit"]="yes"
            measure=element(part,"measure",**attrs)
            if mi==0 or a in meter or a in keys:
                att=element(measure,"attributes")
                if mi==0:element(att,"divisions",grid)
                if a in keys:
                    k=element(att,"key");element(k,"fifths",int(keys[a]["fifths"]))
                    if "mode" in keys[a]:element(k,"mode",keys[a]["mode"])
                if a in meter:
                    t=element(att,"time");element(t,"beats",int(meter[a]["numerator"]));element(t,"beat-type",int(meter[a]["denominator"]))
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
                    if k!="rest" and (stop_tie or start_tie):
                        notations=element(n,"notations")
                        for flag,typ in ((stop_tie,"stop"),(start_tie,"start")):
                            if flag:element(notations,"tied",type=typ)
                    cursor=hi
                spacer(b-cursor,lane)
    if spacer_count:
        report.add("xml-spacer-rests",f"{spacer_count} hidden, labelled spacing rests preserve exact measure and voice-lane lengths.",category="normalisation")
    ET.indent(root,space="  ")
    report.add("notation-profile","No engraving, notation types, dynamics, articulation or audio rendering inferred.",category="inference")
    data=ET.tostring(root,encoding="utf-8",xml_declaration=True)
    xml_root(data)  # reject text containing characters prohibited in XML
    return data,report


def xml_root(data):
    # ElementTree does not retrieve the external MusicXML DTD. Disallow entity declarations.
    # Search after decoding to cover UTF-16 and Unicode input; this profile accepts UTF-8 only.
    try: raw=data.decode("utf-8-sig")
    except UnicodeError as e:raise ConversionError("MusicXML profile requires UTF-8, uncompressed XML") from e
    if re.search(r"<!\s*ENTITY\b",raw,re.IGNORECASE):
        raise ConversionError("XML entity declarations are not supported")
    try:root=ET.fromstring(raw)
    except ET.ParseError as e:raise ConversionError(f"Invalid MusicXML: {e}") from e
    if root.tag!="score-partwise":
        raise ConversionError("Only uncompressed MusicXML score-partwise is supported")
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


def note_payload(node, instruments, report):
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
        if alter:pitch["alter"]=pair(alter)
        return dict(kind="note",pitch=pitch)
    instrumental=node.find("instrument")
    iid=instrumental.get("id") if instrumental is not None else None
    name=instruments.get(iid)
    if not name:
        name="unpitched"
        report.add("unpitched-sound-unspecified","Unpitched note has no resolvable instrument name; retained as generic unpitched sound.",category="inference")
    return dict(kind="unpitched",unpitched={"sound":name})


def parse_part(part, instruments, report):
    """Parse each measure relative to its start; align parts after all are read."""
    div=Fraction(1); meter_length=Fraction(4); result=[]; discarded=Counter(); spacers=0
    for mi,measure in enumerate(part.findall("measure")):
        if mi>=MAX_MEASURES:raise ConversionError("MusicXML profile exceeds 10000 measures")
        cursor=Fraction(0); high=Fraction(0); last=None; events=[]; markers=[]; graces=[]
        nominal=meter_length
        for node in measure:
            tag=node.tag
            if tag=="attributes":
                v=node.findtext("divisions")
                if v is not None:
                    div=number(v,"divisions")
                    if div<=0:raise ConversionError("MusicXML divisions must be positive")
                for trans in node.findall("transpose"):
                    for field in ("diatonic","chromatic","octave-change"):
                        if number(trans.findtext(field,"0"),field)!=0:raise ConversionError("Transposing MusicXML parts are unsupported; convert to concert pitch first")
                    if trans.find("double") is not None:raise ConversionError("Transposing MusicXML parts are unsupported")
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
                    fields=dict(fifths=integer(k.findtext("fifths"),"fifths"))
                    mode=k.findtext("mode")
                    if mode in ("major","minor"):fields["mode"]=mode
                    elif mode is not None:report.add("key-mode","Non-major/minor mode omitted; written fifths retained.")
                    markers.append(("key",cursor,fields))
                for child in node:
                    if child.tag not in ("divisions","time","key","transpose"):discarded[child.tag]+=1
            elif tag in ("backup","forward"):
                duration=number(node.findtext("duration"),tag+" duration")/div
                if duration<=0:raise ConversionError("Backup/forward duration must be positive")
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
                    payload=note_payload(node,instruments,report)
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
                    if last is None or last[1]!=voice:raise ConversionError("Chord note has no preceding note in its voice")
                    onset=last[0]
                else:
                    onset=cursor;cursor+=duration;last=(onset,voice)
                high=max(high,onset+duration,cursor)
                payload=note_payload(node,instruments,report)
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
                events.append((onset,duration,voice,payload,ties))
                for child in node:
                    if child.tag not in ("pitch","rest","unpitched","duration","voice","chord","tie","instrument"):discarded[child.tag]+=1
                if node.attrib:discarded["note attributes"]+=1
            elif tag in ("direction","sound"):
                for words in node.iter("words"):
                    if JUMP_TEXT.search(words.text or ""):
                        raise ConversionError(f"Written playback jump {words.text.strip()!r} must be expanded before conversion")
                direction_offset=node.find("offset") if tag=="direction" else None
                offset=number(direction_offset.text,"offset")/div if direction_offset is not None else Fraction(0)
                sound=node.find("sound") if tag=="direction" else node
                if sound is not None and set(sound.attrib) & {"dacapo","dalsegno","tocoda","fine","segno","coda","forward-repeat","time-only"}:
                    raise ConversionError("Playback jumps or conditional repeats must be expanded before conversion")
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
                if tag=="direction" or (sound is not None and set(sound.attrib)-{"tempo"}):discarded["direction/performance metadata"]+=1
            elif tag=="barline":
                # Repeats and endings are handled across parts by play_order.
                if any(child.tag not in ("repeat","ending") for child in node):discarded["barline"]+=1
            else:
                discarded[tag]+=1
        if any(at<0 for _,at,_ in markers):raise ConversionError("Marker crosses measure start")
        high=max([high]+[at for _,at,_ in markers])
        result.append(dict(events=events, markers=markers, graces=graces, span=high, nominal=nominal,
                           implicit=measure.get("implicit")=="yes"))
    if not result:raise ConversionError("MusicXML part contains no measures")
    if spacers:
        report.add("xml-spacer-rests",f"{spacers} labelled hidden spacing rests mapped to gaps rather than core rest events.",category="normalisation")
    for code,count in sorted(discarded.items()):
        report.add("xml-unmapped",f"{count} {code} element(s)/attributes not represented.")
    return result


def merge_key(markers, modes, at, fields):
    """Merge one part's key marker. Fifths must agree; mode is only a label.

    Editors often label the mode differently per part under one signature.
    The written accidentals are then unambiguous, so collect the labels and
    let settle_key_modes decide independently of part order.
    """
    merge_marker(markers,at,{"fifths":fields["fifths"]},"key")
    modes.setdefault(at,set())
    if "mode" in fields:modes[at].add(fields["mode"])


def settle_key_modes(markers, modes, report):
    for at,labels in sorted(modes.items()):
        if len(labels)==1:
            markers[at]=dict(markers[at],mode=next(iter(labels)))
        elif labels:
            report.add("key-mode-conflict",f"Parts label the mode differently at quarter-note {at} under one key signature; mode omitted, fifths retained.","/timeline/key_signature")


def part_voices(measures):
    return {e[2] for m in measures for e in m["events"]}


def restore_markers(parsed, order, offsets, merge):
    """After a jump, meter, tempo and key return to their written state there."""
    defaults={"meter":dict(numerator=4,denominator=4),"tempo":dict(bpm=[120,1],beat=[1,1]),"key":None}
    written=[]; state=dict(defaults)
    for i in range(len(parsed[0][1])):
        found=[marker for _,measures in parsed for marker in measures[i]["markers"]]
        written.append((dict(state),{name for name,at,_ in found if at==0}))
        for name,_,fields in sorted(found,key=lambda marker:marker[1]):state[name]=fields
    current=dict(defaults)
    for play,i in enumerate(order):
        before,own=written[i]
        if play and i!=order[play-1]+1:
            for name,fields in before.items():
                if name in own or fields==current[name]:continue
                if fields is None:raise ConversionError("Repeat returns to a passage with no written key signature")
                merge(name,offsets[play],fields)
        found=[marker for _,measures in parsed for marker in measures[i]["markers"]]
        current=dict(before)
        for name,_,fields in sorted(found,key=lambda marker:marker[1]):current[name]=fields


def import_musicxml(data,identifier="imported-musicxml"):
    root=xml_root(data);report=Report("musicxml-4.0-partwise","omc/0.4")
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
    marks=agreed_marks([part.findall("measure") for part in parts])
    order=play_order(marks,MAX_MEASURES) if marks else list(range(count))
    if marks and spans[-1]==0:raise ConversionError("Empty measure inside a repeated score has ambiguous length")
    if order!=list(range(count)):
        report.add("repeats-expanded",f"{count} written measures became {len(order)} in linear time; the written repeat signs and endings are not retained.",category="normalisation")
    offsets=[];base=Fraction(0)
    for i in order:
        offsets.append(base);base+=spans[i]
    if len(order)*len(parts)>MAX_LANE_MEASURES:
        raise ConversionError("MusicXML profile exceeds 100000 expanded part-measures")
    meter,tempo,key={},{},{}
    key_modes={}
    targets={"meter":meter,"tempo":tempo,"key":key}
    def merge(name,at,fields):
        if name=="key":merge_key(key,key_modes,at,fields)
        else:merge_marker(targets[name],at,fields,name)
    restore_markers(parsed,order,offsets,merge)
    voices={};events=[];pending={};groups=[]
    for pi,(pid,measures) in enumerate(parsed,1):
        waiting={}; grace_ties={}
        for play,mi in enumerate(order):
            m=measures[mi];offset=offsets[play]
            if play and mi!=order[play-1]+1:
                # A tie cannot cross a jump in playing order.
                for name in [k for k in pending if k[0] in {f"p{pi}:v{v}" for v in part_voices(measures)}]:
                    pending.pop(name);report.add("tie-ended-at-jump",f"Tie in part {pid} ends at the repeat or ending boundary before written measure {mi+1}.",category="inference")
                grace_ties.clear();jumped=True
            else:jumped=False
            for name,at,fields in m["markers"]:merge(name,offset+at,fields)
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
            for order_in_measure,(onset,duration,v,payload,ties) in enumerate(m["events"]):
                take_graces(order_in_measure)
                vid=f"p{pi}:v{v}"
                if vid not in voices:
                    voices[vid]={"id":vid}
                    if part_names[pid]:voices[vid]["instrument_hint"]=part_names[pid]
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
                if "stop" in ties:
                    if pending_key not in pending:raise ConversionError("MusicXML tie stop has no start")
                    event=pending[pending_key]
                    if frac(event["at"])+frac(event["duration"])!=when:raise ConversionError("Non-contiguous MusicXML tie")
                    event["duration"]=pair(frac(event["duration"])+duration)
                    if "start" not in ties:pending.pop(pending_key)
                else:
                    event=dict(id=f"e{len(events)+1}",voice=vid,at=pair(when),duration=pair(duration),**payload)
                    events.append(event)
                    if payload["kind"]!="rest" and vid in waiting:
                        group=waiting.pop(vid)
                        groups.append(dict(before=event["id"],voice=vid,at=pair(group["at"]),notes=group["notes"]))
                    if "start" in ties:
                        if pending_key in pending:raise ConversionError("Overlapping ties in same voice/pitch")
                        pending[pending_key]=event
            take_graces(len(m["events"]))
        for vid,group in waiting.items():
            if vid not in voices:voices[vid]={"id":vid}
            groups.append(dict(voice=vid,at=pair(group["at"]),notes=group["notes"]))
    if pending:raise ConversionError("Unclosed MusicXML tie")
    settle_key_modes(key,key_modes,report)
    extensions={}
    if groups:
        extensions[GRACE_EXTENSION]={"groups":groups}
        report.add("grace-extension",f"{len(groups)} grace-note group(s) kept in {GRACE_EXTENSION}; they take no core time.",category="normalisation")
    if any(v.get("instrument_hint") for v in voices.values()):
        report.add("part-name-hint","Part names imported as non-authoritative instrument hints, not instrument assignments.",category="inference")
    report.add("xml-identity","Identifiers generated per part/voice; tie chains joined into single events.",category="normalisation")
    for tag in ("identification","defaults","credit","work"):
        if root.find(tag) is not None:report.add("xml-document-metadata",f"MusicXML {tag} metadata not represented.")
    return make_document(identifier,meter,tempo,key,list(voices.values()),events,report,extensions),report
