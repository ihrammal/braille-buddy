# Plan: Nemeth lessons and the Arabic review

Written 29 November 2026, after Iman's screen-reader review.

## Done in this round (screen-reader fixes)

- **Screen list was stuck on Home.** Down arrow opened Lessons, and Lessons
  sent the learner straight back to Home when no lesson was open. Lessons now
  stays, says "No lesson is open", and offers Start next lesson / Choose a
  lesson.
- **Lesson text was never read.** Lesson paragraphs and exercise questions were
  plain labels that Tab skipped. They are now Tab stops, focus moves to the new
  text at every step, and the answer box's description repeats the question.
- **Lessons could end at the introduction.** Reading steps showed only Finish,
  which ended the lesson before any exercise. Reading steps now show Next; only
  the last step shows Finish.
- **Enter did nothing on buttons.** Enter now presses the focused button.
- **Menu bar had two menus.** It now has Application, Go to, Lessons and Help.
  Lessons has Continue (Ctrl+L), Level, Open a lesson, the two language tracks,
  and Previous step, Next step, Hint, Listen.
- **Ctrl+Tab / Ctrl+Shift+Tab** move between screens from anywhere.
- **Help and the shortcut table** list every shortcut in the program (the test
  suite checks the table against the real menu shortcuts, in both languages),
  plus new topics: The menu bar, Working through a lesson.
- **Home** shows level names ("Grade 1: uncontracted") instead of ids
  ("grade1"), and the count line now reads "3 of 10 complete".

## Arabic interface review: done, and what is left

Fixed in `locales/ar.json` and `content/help/ar.json`:

- One name for the script: برايل. "Braille" in Latin letters inside Arabic
  sentences is gone (BrailleBuddy stays as the product name).
- Counts. Arabic nouns change form with the number, so "{count} دروس" is wrong
  for most numbers. Counts now use "عدد الدروس: {count}" and similar wording
  that is correct for any number.
- Tanween written in the standard way (درسًا, not درساً) throughout.
- Passive verbs vowelled so they don't read as active (يُحفَظ، أُلغي، لم يُعثَر).
- Same thing, same word: قائمة المراجعة everywhere, شريط القوائم for the menu
  bar, عنصر التحكّم for a control, المستوى الافتراضي for the level box.

Still needs Iman (native-speaker judgment, not mechanical fixes):

1. Read the whole interface in Arabic with NVDA and note any sentence that
   sounds unnatural. Mark each one in the list `artifacts/arabic-ui-review.txt`
   (to be generated on request: every Arabic string beside its English).
2. Decide on terms: تدريب حر or تدرّب, مدخل or عنصر for reference entries,
   متروك or مهمل for deprecated symbols.
3. Lesson content in Arabic is NOT changed here: editing lessons revokes the
   exam approvals (fingerprints in `assets/exam_policy.json`). Any change to
   Arabic lesson text needs a new review sheet first.

## Nemeth lessons: plan

Sources now in `braille references/`:

- `Nemeth_2022_3.pdf`: *The Nemeth Braille Code for Mathematics and Science
  Notation 2022* (BANA), 498 pages, 26 rules plus appendices. The text layer is
  readable, and braille is printed as ASCII braille, so each symbol can be
  copied from its rule with a page citation.
- `nemeth-code-quick-reference-chart.pdf`: a 2-page summary. It is used only to
  check the order of topics, never as the citation: the rulebook is the primary
  source.

Both are now in `sources/document_inventory.json`.

### Status (30 November 2026)

All steps are done (step 5 on 13 December 2026).

- **Standard data:** `standards/nemeth/`, 120 rows (82 signs and indicators,
  38 worked examples), every row `provisional` with its rule and PDF page.
- **Track:** learning language `nemeth`, level `math`, 12 lessons in
  `content/nemeth/math/`. Home has a "Learn Nemeth Code for mathematics"
  button, and the Lessons menu has the same item.
- **Exercises:** write each sign exactly, choose the sign for given dots, and
  write 38 complete rulebook examples cell for cell, including the switch
  indicators and spaces. No expression is translated by the program: every
  answer is copied from the rulebook, so the program's UEB number and spacing
  rules can never be applied to Nemeth by mistake.
- **Check against the source:** `scripts/build_nemeth_course.py` rebuilds all
  of this, re-reads every cited example and symbol from the PDF and stops if
  anything differs. `--check` fails the tests if the files go stale.
- **Review (done 13 December 2026):** Iman marked all 120 rows ok and signed
  the sheet, and approved sheet 09: the course is in English with Arabic
  explanations, with its own quizzes, final exam and certificate under the same
  standards. Both signed files are archived with hashes in
  `source_material/review_archive/iman-2026-12-13`. The build script reads the
  signed sheet and stops unless every item is ok.
- **Arabic explanations:** every lesson section has `title_ar` and `body_ar`,
  shown after the English text when the interface is Arabic.
- **Exam:** approved; the course fingerprint is in `assets/exam_policy.json`.
- **Certificate:** issued in English, level "Nemeth Braille Code for
  Mathematics — Nemeth Code 2022", same layout and signature as the others.
- **Help:** new topic "Nemeth Code for mathematics" in both languages.

### Steps (original plan)

1. **Standard data.** Add a `nemeth-2022` standard with one row per symbol
   (indicators, digits, operations, comparisons, grouping, fractions, levels,
   radicals, Greek letters). Each row gets a SourceRecord: rule number,
   section and PDF page. Rows start as `provisional` and are only marked
   `verified` after Iman ticks them on a review sheet, the same as the UEB and
   Arabic data.
2. **Track.** Add a `math-nemeth` level under English (it uses the existing
   track machinery, exams and certificates, so certificates look the same as
   English and Arabic).
3. **Lessons, about 12, in rulebook order:**
   1. Opening and closing Nemeth inside UEB text (Nemeth indicators, Rule 1)
   2. Numeric indicator, digits, decimal point, mathematical comma
   3. Operation signs: plus, minus, times, divided by
   4. Comparison signs and spacing: equals, less than, greater than
   5. Grouping: parentheses, brackets, braces
   6. Simple fractions
   7. Mixed numbers and complex fractions
   8. Superscripts and subscripts (level indicators)
   9. Radicals (square root and index)
   10. Money, percent, degrees and other signs of measure
   11. Greek letters used in mathematics
   12. Review: reading and writing short expressions
4. **Review sheet** for Iman, symbol by symbol with the rule page, in the same
   format as the earlier review packs. Nothing is shown to learners as official
   until she signs it.
5. **Final exam** for the level, generated from the verified rows, then
   approved by Iman so its fingerprint goes into `assets/exam_policy.json`.
6. **Help and Reference.** Add a Nemeth help topic, and add Nemeth to the
   Braille reference filter.

### What makes this a separate piece of work

It adds a new standard, about 12 lesson files, a review pack and an exam, and
needs Iman's sign-off between steps 4 and 5. Steps 1 to 4 can be done in one
session; step 5 waits for her signed sheet.
