# Accuracy

Measured by `scripts/evaluate.py` on this laptop. The targets are those of SPEC.md, section 8. The test comic is Pepper&Carrot episode 14 by David Revoy (CC BY 4.0), compared with answers that were read by eye.

## Reading the test comic, before any correction

| | Panels in order (≥ 95 %) | Letters in balloons (English ≥ 95 %) | Lines not found (0) | Balloons taken for speech | Things that are no lettering | Seconds for 6 pages |
|---|---|---|---|---|---|---|
| English | 16 of 16 (100.0%), met | 721 of 721 (100.0%), met | 0, met | 32 of 32 | 0 | 13 |
| Japanese | 16 of 16 (100.0%), met | 366 of 366 (100.0%) | 0, met | 32 of 32 | 0 | 10 |
| Korean | 16 of 16 (100.0%), met | 282 of 306 (92.2%) | 0, met | 32 of 32 | 0 | 8 |

Lines with fewer than nine letters in ten right:

- Korean: written “이런... 제길! 용잇가루가 다 떨어졌네.”, read “이런 제길! 용잇가루가 다 떨어겠”
- Korean: written “카옌! 백리향! 어디 가서 용 이빨 좀 가져올래?”, read “카엔! 백리향! 어더 가서 용 이빨 좀 가져올래?”
- Korean: written “그래... 나도...”, read “그3H.. 도.”
- Korean: written “후추야, 잠시!”, read “,!”
- Korean: written “그래.”, read “그3H.”
- Korean: written “너무 어렵네...”, read “너무 어렵”
- Korean: written “어때요? 놀랍죠, 그쵸?”, read “어때? 놀랍죠, 그?”
- Korean: written “... 근데 후추야, 용 이빨은...”, read “근데 후추야, 용이은”

## Reading order on drawn pages

| Layout | Panels in order |
|---|---|
| ltr grid | 72 of 72 (100.0%), met |
| rtl grid | 72 of 72 (100.0%), met |
| strip | 72 of 72 (100.0%), met |
| borderless | 48 of 48 (100.0%), met |
| spread | 60 of 60 (100.0%), met |
| black gutter | 72 of 72 (100.0%), met |
| tall beside two | 36 of 36 (100.0%), met |
| full page | 12 of 12 (100.0%), met |

## Finished films

| Film | Length | Shots, lines | Language heard | Words heard differently | Voice and subtitle apart (≤ 100 ms) | Length against plan (≤ 2 %) | Black or frozen parts (0) | Lines missing (0) | Right speaker before corrections (≥ 90 %) |
|---|---|---|---|---|---|---|---|---|---|
| ember-post | 1:54 | 14, 13 | en | 3.7% | 20 ms | 0.00% | 0 + 0 | 0 | no answers to compare with |
| solo-leveling-0 | 1:33 | 28, 38 | en | 3.3% | 29 ms | 0.00% | 0 + 0 | 0 | no answers to compare with |
| the-dragon-s-tooth | 1:27 | 24, 32 | en | 2.8% | 17 ms | 0.00% | 0 + 0 | 0 | 32 of 32 (100%, handoff) |
| the-dragon-s-tooth-from-japanese | 1:27 | 24, 32 | en | 3.5% | 30 ms | 0.00% | 0 + 0 | 0 | not measured: the answer was written with the truth at hand |

Checks that did not pass:

- none

## What these numbers do not say

- Letters that were read although they are not there are not counted, only those that are missing or wrong.
- The setting for Korean lettering was chosen on the same six pages. On another comic expect less. Without it 275 of 306 letters were right.
- Six pages of one comic and drawn pages are few. A comic with another drawing style can be read worse.
- The speakers were given by Claude Code through files, and the answers to compare with were read by Claude Code too. So that number says little about a stranger's comic. No hosted reader was tried, because that would send pages to another company.
- The voices were checked by a program that listens (Whisper). Whether they sound right only a person can judge.
- A film whose shots are scenes of their own has no comic drawing to compare with, so the art check says nothing about it.
