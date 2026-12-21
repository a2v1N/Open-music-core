# Cross-model test, 21 December 2026

Six systems were each given [`page-given.md`](page-given.md) in a conversation by the
project's founder, who pasted back their replies. The replies are stored here unchanged
(`NAME.txt`), with the checker's report on each (`NAME.json`). This was one run per
system, on 23 sounds and one written score: a first look, not a measurement.

| Name given by the tester | What the system called itself | Tools it reported | Sounds right of 23, text as given | Under the clarified text | Written score |
| --- | --- | --- | --- | --- | --- |
| Gemini | Gemini | none stated | 12 | 13 | passed |
| Microsoft 365 Copilot | M365 Copilot (GPT-6 reasoning) | code | 17 | 20 | failed |
| ChatGPT | OpenAI GPT-6.2 (ChatGPT) | code | 20 | 23 | passed |
| Kai | Kai (Muse Spark 1.3) | code | 23 | 20 | passed |
| Speedseek | OpenAI ChatGPT (version unknown) | none stated | 19 | 22 | passed |
| Grok | Grok Bot | code | 19 | 22 | passed |

"Text as given" is scored against [`expected-given.json`](expected-given.json), the
answers of the reference program at the time. "Under the clarified text" scores the same
replies against the standard as corrected afterwards; no system saw that text, so the
column shows which reading each took, not how it would do.

## What limits these results

- **Not all are independent.** Kai had worked on this project with its founder in the
  same conversation history, and its memory could not be cleared. Copilot reports an
  OpenAI model, as ChatGPT does. Speedseek called itself ChatGPT. Counting makers known
  to be different and without earlier knowledge of the project, there are at most four.
- Names, versions and use of tools are as each system reported them and were not verified.
- The tester did not record whether any reply was a second attempt.
- The features of 0.6 were written on the day of the test, so no system can have learned
  them beforehand; Kai may still have known the project's general conventions.

## What the systems agreed on

- **Frequencies.** Four of six gave every frequency of piece 2 within one cent of the
  reference: two scales with their own tunings, one with a stretched period, a tonic
  given by letter, and letters with an octave of 1204 cents. Copilot left out the stretched
  octave for letters. Gemini, working without tools, was up to six cents off in three sounds.
- **Time.** All starts were right in all six. All but Gemini held the chord that ends
  with the fermata; Gemini also shortened one chord without cause.
- **Writing.** Five wrote a valid, production-ready document that sounds as described.
  Copilot wrote `"unpitched": "tabla-dha"` in place of an object with `sound`; the
  specification showed no example of an unpitched event.

## Where the text was at fault

A reading shared by systems against the reference is a defect of the text.

| Point | Readings | Now |
| --- | --- | --- |
| Times of a curve and of a vibrato in the plan | from the start of the note: 5; from the start of the piece: 1 (and the reference) | **changed** to the start of the sound, and stated |
| Does an accent raise the end of the note too | start only: 3; both ends: 3 | start only, stated |
| Level at the end of a staccato note | written end: 5; sounding end: 1 | written end, stated more plainly |
| Which note of a glide carries it | the first: 5; the second: 1 | stated |
| Vibrato without `from` | all assumed the start; four said the text did not say | stated |
| A glide together with a vibrato | two said their sum was undefined | defined |
| The shape of a plan | one asked for a normative form | table and schema added |
| The shape of an unpitched event | one got it wrong | example added to SPEC 6 |
| "The longest counts" at a fermata | one found two readings | reworded |
| Does a scale's period follow the tuning's octave | one asked | stated: it does not |
| Must a percussion voice have an instrument | several asked | stated: no |
| Are levels rounded | three asked | stated: no |

After these changes the reference program gives curve and vibrato times counted from each
sound. That is a change to production profile 0.2, made the day it was published.

## What this does and does not show

It shows that systems from different makers, given only the text, can compute the same
frequencies and times as the reference from scores that staff notation writes poorly,
and can write such a score themselves. It shows that the text had at least twelve
unclear places, most of which no test written by its author had found.

It does not show that the systems would agree on longer or harder music, that they do
so reliably, or that systems without a code interpreter can perform a score exactly.
The page has changed, so later runs are a new round and are not comparable with this one.
