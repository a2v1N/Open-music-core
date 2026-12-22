# Why Open Music Core is built this way

A short account of where written music came from, what a note is, and which rule of
the standard follows from each finding. It is a review of published sources, not new
research, and it is not normative. Dates of early material are approximate.

## 1. Writing grew one fact at a time

Instruments are far older than notation. Each step of notation moved one more fact
from the player's memory onto the page, when music had to reach someone who had not
heard it.

| When | Where | Put on the page | Still left to memory |
| --- | --- | --- | --- |
| about 1400 BC | Ugarit | intervals and the tuning of a lyre [1] | rhythm; the reading is disputed |
| 1st to 2nd century | Greek world | a whole melody, in signs above the words [2] | frequency |
| 7th century | China, guqin | string, finger position and stroke [3] | the note itself, and rhythm |
| about 1030 | Italy | exact pitch on lines [4] | duration |
| 13th century | Baghdad | seventeen named pitches in the octave [5] | the size of some steps |
| about 1270 | Europe | duration by the shape of the note [6] | speed |
| 1817 | Vienna | speed as a number [7] | a shared frequency |
| 1939 | London | A = 440 Hz [8] | timbre, and what happens between notes |
| 1983 | instrument makers | note messages between machines [9] | spelling, meaning, any pitch outside twelve |

An AI system is the reader who has never heard the piece and shares no teacher with
the writer. Whatever a tradition leaves to memory must be written for it.

## 2. A note is an instruction

A sound has pitch, duration, loudness and timbre. The first three can be numbers.
Timbre is usually defined only as what the other three are not [10], which is why no
notation has ever fixed it. A single note is already a pattern: a string sounds many
harmonics at once, and the ear names the whole as one pitch, even with the lowest
missing [11].

Seeger separated writing that says how music *shall* sound from writing that reports
how a performance *did* sound [12]. Audio is a report. A common language between
systems has to be the first kind.

## 3. Instruments differ in what they can do with a note

The usual classification sorts instruments by what vibrates: a string, a column of
air, a skin, the body itself, or a circuit [13]. From the standard's point of view the
differences that matter are whether pitch is fixed or free, whether the sound dies or
is held, and whether "which note" or "which stroke" is the question. A struck drum is
written by stroke; a bowed string needs its level at the end as well as the start;
bronze instruments carry their own tuning.

Many instruments are written at another pitch than they sound. So the standard stores
only sounding pitch, and derives each player's page from it.

## 4. What is shared across the world, and what is not

A study of 304 recordings from nine regions found no feature present in all music,
and several present in most: discrete pitches, seven or fewer in a scale, unequal
steps, a steady beat grouped in twos or threes, few note lengths [14]. The note as a
separate event is therefore a sound base. Letters, twelve equal steps and bars are not.

| Tradition | What it asks of a notation |
| --- | --- |
| Gamelan, Java and Bali | each set of instruments has its own tuning; no standard form exists [15] |
| Raga, India | pitches are named from a tonic the performer chooses; slides and shakes are part of the note [16] |
| Drumming, West Africa | several rhythms at once; equal boxes of time say more than bars [17] |
| Dastgah, Iran | much of the repertoire has no meter [18]; the size of some steps differs between masters [19] |
| Guqin, China | the page gives the action of the hand [3] |
| Electronic music | timbre is the composition |

## 5. From finding to rule

| Finding | Rule | Where |
| --- | --- | --- |
| Whatever is unwritten is lost between strangers | every event states its full pitch, position and length | SPEC 1, 6 |
| Written and sounding pitch differ by instrument | only sounding pitch is stored; parts are derived | SPEC 6.1 |
| Durations were first fixed by exact ratios | time is exact fractions, never rounded | SPEC 3 |
| Words for speed and loudness are read differently | tempo, reference pitch and level are numbers | PRODUCTION 2 |
| A score is a plan, not a report | one score gives one performance plan | PRODUCTION 3 |
| An interpretation is not the work | readings live apart from facts | SPEC 7, 9 |
| Not all music names pitches by letter | a pitch may be a degree of any declared scale | SPEC 6.1, 6.2 |
| Tunings belong to places, sets and people | every scale has its own tuning; the octave may be stretched; nothing is guessed | PRODUCTION 2.2 |
| The life of a note is often between its pitches | curves and vibrato in cents over time | PRODUCTION 2.2 |
| Not all music has bars, and voices may disagree | free time; a meter for some voices; grouped beats | SPEC 4 |
| Drums speak in strokes | each stroke has a name and a description of how it is made | omc.strokes |
| Timbre resists numbers | named instruments and techniques; timbre is left to the performer | PRODUCTION 2.4 |
| Much music is made in the moment, inside known limits | a passage may be left open, with its scale, range and bounds; what was played is written down and checked | PRODUCTION 2.5 |
| A beat is often played unevenly | swing as an exact rule on written time | PRODUCTION 2.1 |
| A long note swells and fades | a curve of level inside the note | PRODUCTION 2.3 |
| Listeners and players think in sections | form as the maker states it | omc.form |

Not yet answered by any rule: sound that is not made of notes, sung words, timing feel
other than swing, and change of colour inside a note.

## Sources

1. [Hurrian songs](https://en.wikipedia.org/wiki/Hurrian_songs), Wikipedia.
2. [Seikilos epitaph](https://en.wikipedia.org/wiki/Seikilos_epitaph), Wikipedia.
3. [Guqin notation](https://en.wikipedia.org/wiki/Guqin_notation), Wikipedia.
4. [The Guidonian hand](https://www.metmuseum.org/en/perspectives/musical-bodies-guidonian-hand), Metropolitan Museum of Art.
5. [Safi al-Din al-Urmawi](https://www.dailysabah.com/portrait/2017/07/01/safi-al-din-al-urmawi-and-the-origins-of-middle-eastern-classical-music), Daily Sabah.
6. [Franco of Cologne](https://en.wikipedia.org/wiki/Franco_of_Cologne), Wikipedia.
7. M. Pearlman, [Beethoven's metronome markings](https://baroque.boston/beethoven-metronome-markings).
8. [Concert pitch](https://en.wikipedia.org/wiki/Concert_pitch), Wikipedia.
9. [Musical instrument digital interfaces](https://technav.ieee.org/topic/musical-instrument-digital-interfaces/), IEEE.
10. [Timbre of sustained instrument tones](https://pmc.ncbi.nlm.nih.gov/articles/PMC3548835), PMC3548835.
11. [Note recognition without the fundamental](https://pmc.ncbi.nlm.nih.gov/articles/PMC12022334), Scientific Reports, 2025.
12. C. Seeger, [Prescriptive and descriptive music-writing](https://hugoribeiro.com.br/biblioteca-digital/Seeger-Prescriptive_and_Descriptive_music_writing.pdf), 1958.
13. [Hornbostel-Sachs classification](https://www.goshen.edu/arts/instrument-classification/), Goshen College.
14. P. Savage and others, [Statistical universals reveal the structures and functions of human music](https://pmc.ncbi.nlm.nih.gov/articles/4517223), PNAS, 2015.
15. B. Alves, [Pleng](https://pages.hmc.edu/alves/pleng.html); [Pelog](https://en.wikipedia.org/wiki/Pelog), Wikipedia.
16. D. Clarke and V. Rajput, [Rāgs Around the Clock](https://books.openbookpublishers.com/10.11647/obp.0313/ch1.xhtml), 2024.
17. [Time unit box system](https://en.wikipedia.org/wiki/Time_unit_box_system), Wikipedia.
18. [Radif corpus](https://arxiv.org/html/2507.10456v1), arXiv 2507.10456.
19. K. Poorhaydari, [Neutral intervals in Persian art music](https://journal.iftawm.org/previous/poorhaydari/).
