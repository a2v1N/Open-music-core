# Music as source code

[SPEC.md](../SPEC.md) defines the document that systems exchange. This page describes a
shorter way to **write** one: a plain text that `omc_code.py` compiles into exactly one
document. The same text always gives the same document, and so the same
[performance plan](../PRODUCTION.md). The text is a convenience and not part of the
standard; the compiled document is what counts.

```sh
python omc_code.py compile piece.omc piece.omc.json
python omc_code.py show piece.omc.json     # a document back as text
python omc_parts.py piece.omc parts/       # one written page for each instrument
```

Every mistake is reported with its line.

## A first piece

```
omc 0.6
title "First piece"
meter 3/4
tempo 96
tuning A4 = 440

voice flute = flute
voice cello = cello

flute:
  !mp ( E5:1 D5:1/2 C5:1/2 B4:1 ) | <f A4:2 B4:1 | > C5:3.fermata |

cello:
  !p A2:3 | F2:3 | [A2 E3]:3.fermata |
```

The first line names the version. Lines that start at the margin are the **header**.
A name followed by a colon starts the notes of a voice, and its lines are indented.
`//` starts a comment.

## Header

| Line | Meaning |
| --- | --- |
| `title "…"`, `rights "…"`, `source "…"`, `by "Name" role`, `id name` | about the piece |
| `meter 4/4` | a meter; `meter 7/8 3+2+2` groups the beats; `meter free` has no bars |
| `meter 3/4 for drum` | a meter for some voices only |
| `tempo 96`, `tempo 60 beat 3/2` | beats per minute, and the beat's length in quarter notes |
| `at 16 meter 2/4` | any of the lines above from position 16 on |
| `at 24 ramp 60 until 32` | the tempo moves evenly to 60 between 24 and 32 |
| `at 0 swing 2 unit 1/2 until 32 for sax` | eighth notes are played long and short, two to one |
| `at 0 section A "Theme" until 16` | a section; `phrase` likewise. Add `returns A` and `varied` for a return |
| `at 16 open solo for sax until 32 "what to play"` | the player invents this passage; then optionally `scale NAME`, `low Bb3`, `high F5`, `sounds a b c` |
| `key -2 minor`, `key 1 for flute` | a key signature; it changes no note |
| `end 40` | the length of the piece, if it lasts beyond its last note |
| `tuning A4 = 440` | the reference pitch |
| `octave 1203` | the size of the octave in cents, if not 1200 |
| `tune Ak = -10`, `tune E = -14 for viola` | cents added to one letter, in all octaves |
| `scale NAME = a b c` | a scale and its degrees, lowest first |
| `scale NAME from 268 period 1210 = a:0 b:231 c:474` | the same, tuned: tonic in hertz or as a letter pitch, and the cents of each degree |
| `sound NAME = "instrument" "how it is struck"` | a new unpitched sound; then optionally `with`, `place`, `ring`, `register`, `of A B` |
| `voice NAME = instrument` | a voice; then optionally `part X`, `role X`, `players N`, `scale NAME` |
| `define NAME: notes` | a passage to use again as `$NAME` |

An instrument is a name from the [list](../extensions/omc.instruments/0.1/instruments.json),
`percussion`, or a description in quotes.

## Notes

| Text | Meaning |
| --- | --- |
| `G4:1` | G above middle C for one quarter note; lengths are fractions such as `3/2` or `1/3` |
| `F#4` `Bb3` `C##5` `Ebb4` | sharps and flats |
| `Ak4` `Fs4` `B{-1/3}4` | koron, sori, or any alteration in semitones |
| `'ji:1` `'ji+1:1` `'nem-1:1` | a degree of the voice's scale, and its register |
| `[C4 E4 G4]:2` | a chord |
| `r:1` | a written rest; `_:1` moves on in silence |
| `*snare-drum:1/2` `*tabla-dha:1` | an unpitched sound from the lists, or one defined with `sound` |
| `*(a low knock on wood):1` | an unpitched sound described in words |
| `\|` | a bar line; it is an error if the bar does not add up for this voice's meter |
| `@12` | continue at position 12 |
| `!mf` `!sfz` | a dynamic mark from here |
| `<f … >` | a swell reaching `f` at the `>` |
| `( … )` | a slur |
| `->` | between two notes: the first glides to the second |
| `~C5` | a grace note before the next note |
| `.staccato` `.accent` `.fermata` `.pizzicato` | marks after a note; several may follow |
| `"la"` | a syllable sung on the note before |
| `vib(5,30)` `vib(5,30,1)` | after a note: vibrato of 5 cycles a second and 30 cents, optionally from 1 quarter note in |
| `bend(0:0,1/2:-50,1:0)` | after a note: its pitch in cents at moments counted in quarter notes from its start |
| `level(0:0,1:20,2:-10)` | after a note: level added at those moments, for a swell inside one note |
| `repeat 4 { … }` | the notes four times |

## Other pitch systems, free time, several meters

```
omc 0.6
meter free
at 12 meter 7/8 2+2+3
at 12 meter 7/4 for drum
tempo 66

scale slendro from 268 period 1210 = ji:0 ro:231 lu:474 ma:717 nem:955
voice saron = "saron, a bronze metallophone" scale slendro
voice drum = percussion

saron:
  !mf 'ji:5 'lu:7 | repeat 8 { 'ro:1/2 'lu:1/2 'ma:1/2 'lu:1/2 'ro:1/2 'ji:1/2 'nem-1:1/2 | }
drum:
  _:12 !mf repeat 4 { *tabla-dha:1 *tabla-dhin:2 *tabla-na:1 *tabla-tin:2 *tabla-ge:1 | }
```

The whole of this is in [`three-traditions.omc`](../examples/three-traditions.omc).
In free time a bar line is allowed anywhere and checks nothing.

## Swing, form and a solo

[`night-session.omc`](../examples/night-session.omc) has a swung theme, a passage left to
the player with a range to keep, and the theme again marked as a return.
[`night-session-played.omc.json`](../examples/night-session-played.omc.json) is the same
score after a player filled the passage; `python omc_perform.py realised` checks it.

## Grammar

The text is read line by line. In this grammar `SP` is one or more spaces or tabs, and
literal words stand in quotes. A line is cut into **tokens** at spaces, except that a
text in double quotes, written as a JSON string, is one token, and so is a chord in
square brackets with what follows it up to the next space. A token that begins with
`//` ends the line. Blank lines are skipped. A line that begins with a space or tab
continues the voice or definition above it.

```
source     = version { header | definition | voice-block }
version    = "omc" SP ( "0.6" | "0.5" )
header     = [ "at" SP number SP ] statement
statement  = ( "title" | "rights" | "source" ) SP text
           | "by" SP text [ SP word ]
           | "id" SP word
           | "meter" SP ( "free" | count "/" count [ SP count { "+" count } ] ) [ for ]
           | "tempo" SP number [ SP "beat" SP number ]
           | "ramp" SP number SP "until" SP number [ SP "beat" SP number ]
           | "key" SP [ "-" ] digit [ SP mode ] [ for ]
           | "end" SP number
           | "tuning" SP letter octave SP "=" SP number
           | "octave" SP number
           | "tune" SP letter [ sign ] SP "=" SP signed [ for ]
           | "scale" SP word [ SP "from" SP ( number | pitch ) ] [ SP "period" SP number ]
                     SP "=" SP degree-name [ ":" number ] { SP degree-name [ ":" number ] }
           | "sound" SP word SP "=" SP text SP text { SP stroke-key SP word } [ SP "of" SP word { SP word } ]
           | "swing" SP number { SP ( "unit" SP number | "until" SP number | "for" voices ) }
           | ( "section" | "phrase" ) SP word { SP ( text | "until" SP number | "returns" SP word | "varied" | "for" voices ) }
           | "open" SP word { SP ( text | "until" SP number | "for" voices | "scale" SP word
                              | "low" SP pitch | "high" SP pitch | "sounds" SP word { SP word } ) }
           | "voice" SP word SP "=" SP ( word | text ) { SP voice-key SP ( word | text ) }
for        = SP "for" voices
voices     = SP word { SP word }
definition = "define" SP name ":" { SP item }
voice-block = word ":" { SP item }

item       = "|" | "@" number | "!" mark | "<" level-mark | ">" | "(" | ")" | "->"
           | text | "$" name | "repeat" SP count SP "{" { SP item } SP "}"
           | "~" ( pitch | chord )
           | ( pitch | chord | "r" | "_" | "*" word | "*(" words ")" ) ":" number { "." mark-name }
           | "vib(" number "," number [ "," number ] ")"
           | ( "bend(" | "level(" ) number ":" signed { "," number ":" signed } ")"
chord      = "[" pitch { SP pitch } "]"
pitch      = letter [ sign ] octave | "'" degree-name [ ( "+" | "-" ) digit ]
letter     = "A" | "B" | "C" | "D" | "E" | "F" | "G"
sign       = "#" | "b" | "##" | "bb" | "k" | "s" | "{" [ "-" ] number "}"
octave     = "-1" | digit
number     = count [ "/" count ]            (the second count is not zero)
signed     = [ "+" | "-" ] number
count      = digit { digit }
name       = a letter, then letters, digits, "_" or "-"
degree-name = letters and digits
word       = any run of characters without a space or a double quote
text       = a JSON string in double quotes
```

`mode`, `mark`, `level-mark`, `mark-name`, `stroke-key` and `voice-key` are the words
listed in the tables above. In `swing`, `section`, `phrase` and `open`, each keyword may
appear once, `until` is required, and `open` needs `for` and exactly one text.

A text that fits this grammar can still be refused: a voice that is not declared, a bar
that does not add up, a sound that is not defined, or anything the document rules of
[SPEC.md](../SPEC.md) forbid. [`conformance/code`](../conformance/code) holds texts with
the content hash each must compile to, and texts that must be refused with the line of
the mistake.

## What the text cannot write

`show` lists these when it meets them: pedal, a voice that mixes letters with a scale or
uses two scales, a mark that falls inside a note, overlapping slurs, readings and
provenance. Ids of events are given by the compiler, so a document whose ids matter,
such as one being passed between agents, is edited as a document, not as text.
