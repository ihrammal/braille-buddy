# Research and options — 30 October 2026

This is research and a proposed direction, not approval to add teaching data,
change the MIT licence, activate payments or implement trial restrictions.
Existing lessons, exam approvals and release acceptance requirements are unchanged.

## Nemeth references

1. BANA's current Nemeth landing page:
   https://www.brailleauthority.org/nemeth-code
   It supplies the 2022 code in PDF and BRF, with April 2025 updates noted.
   It supersedes the 1972 edition and earlier BANA updates/provisional guidance.
2. PDF currently linked from that page:
   https://www.brailleauthority.org/sites/default/files/2025-01/Nemeth_2022_3.pdf
   The copyright page permits duplication but prohibits alteration or sale of
   the material. Treat it as a reference, not content to resell in a paid bundle.
   Write original instructional prose and exercises; separately check permission
   before reusing protected examples, illustrations or translated passages.
   The book says it is primarily a technical reference, not a beginner's course.
3. TSBVI's teaching-resource overview:
   https://www.tsbvi.edu/tx-senseabilities/issues/tx-senseabilities-fall-2025-issue/nemeth-code
   Search-indexed publisher text describes the 2025 NFB transcribing manual,
   Project INSPIRE and a Nemeth curriculum/symbol library. Direct retrieval of
   this page returned 403, so its outbound resource links were not verified.
   It also identifies older teaching resources that need checking against the
   updated code. Do not use the old APH tutorial as the current normative source.
4. TSBVI's 2026 Project INSPIRE overview:
   https://www.tsbvi.edu/tx-senseabilities/issues/tx-senseabilities-spring-2026/project-inspire
   Describes free courses spanning early arithmetic through secondary STEM,
   including fractions, spatial work, geometry and tactile graphics.

Proposed sequence: code identity and prerequisites; UEB/Nemeth switching;
numbers; operations and relations; fractions; powers/indices and roots;
equations; spatial layout and tactile diagrams. Keep Nemeth distinct from both
existing Arabic mathematics and UEB mathematics. Arabic explanations can support
the named Nemeth course without relabeling its symbols as Arabic Braille 2002.
Mappings and complete contextual answers need their own source/edition records
and human review before teaching and assessment are enabled.

## Computer Braille references

1. BANA historical Computer Braille Code page:
   https://www.brailleauthority.org/cbc/cbc.html
   Explicitly states that US CBC is no longer official and was replaced by UEB
   in January 2016. It is a historical reference, not a universal eight-dot table.
2. BANA position on CBC and Braille ASCII, May 2020:
   https://www.brailleauthority.org/cbc/positionpaper/Position%20Paper%20on%20CBC%20and%20Braille%20ASCII%20Approved%20May%202020%20File%20for%20Posting%209-22-20.pdf
   Useful for explaining why eight-dot/ASCII display choices and literary UEB
   must be distinguished.
3. Liblouis manual:
   https://liblouis.io/documentation/liblouis/Overview.html
   Lists six- and eight-dot English computer tables, including en-us-comp8.ctb.
   Treat tables as implementation references, not universal pedagogical authority.
4. Arabic eight-dot table provenance:
   https://liblouis.io/liblouis/2018/12/03/release-3.8.0.html
   Records the introduction of ar-ar-comp8.utb, contributed by Ikrami Ahmad.
   https://liblouis.io/liblouis/2020/06/02/liblouis-release-3.14.0.html
   Records later Arabic eight-dot improvements. The current table file itself
   still needs a pinned-release inspection before any mappings are adopted;
   its GitHub file URL returned a rate-limit response during this research.
5. Current NVDA user guide:
   https://download.nvaccess.org/documentation/userGuide.html
   Use it for actual input/output table selection and device behaviour. Select
   the intended Arabic/English table, software version and device before lessons.

Proposed scope: eight-dot cell orientation, named table selection, case and
digits, punctuation, email/URL/file paths, editing and mixed Arabic/English
examples. Validate examples against the selected table and actual Braille
Emotion/NVDA setup. Do not assume screen-reader command chords and text input
cells have the same meaning.

## Paid distribution: findings from this project

- Root LICENSE is MIT, copyright 2026 Iman Rammal. MIT permits sale and also
  grants recipients modification and redistribution rights. Charging is
  compatible with MIT; exclusive restrictions on MIT-covered copies are a
  separate issue. Do not treat a trial check as a legal removal of those rights.
  Future licensing changes depend on control of all relevant rights and cannot
  be assumed to remove rights already granted for distributed copies.
  https://opensource.org/license/mit
  https://opensource.org/faq
- The desktop uses PySide6/Qt under the existing LGPL route. Payment alone does
  not automatically require buying commercial Qt; module-specific obligations
  must be met, including library replacement/relinking rights and notices.
  https://www.qt.io/development/open-source-lgpl-obligations
  https://www.qt.io/faq/qt-open-source-licensing
- The website's certificates.py uses PyMuPDF at runtime. Its AGPL/commercial
  choice must be resolved for the intended deployment: comply with the AGPL,
  obtain a commercial licence, or replace that PDF implementation. Charging
  does not itself prohibit open-source use; source/distribution/network terms
  and the actual integration matter. The desktop certificate exporter uses Qt.
  https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright
- Free-to-read references are not blanket permission to resell books or course
  material. The new lessons should be original and rights-cleared.
- The website is still a local review server; live payment, durable paid-course
  entitlements and production deployment are not implemented. Device and
  clean-install acceptance still precede a paid app launch. Local business,
  merchant, consumer/refund and tax requirements need confirmation before sales;
  this research does not establish Qatar business authorisation.

## Recommendation, for discussion

Start with paid structured courses on the website and a useful free basic app.
Include an offline practice entitlement with a course purchase where practical.
Charge for original teaching, progression, feedback and learner support.
Consider a separate offline Pro licence and school licences after a pilot.
This suits the existing trainer workflows and preserves a clear reason to pay.
It still requires production accounts/payments and a dependency-licensing pass.

If a paid app is chosen, a proposed trial is 30 days from first activation,
without mandatory card details. Show accessible expiry notices, allow reasonable
offline use, and preserve progress, record viewing and exports after expiry.
Do not interrupt an active lesson or erase learner data. Prefer an easy-to-explain
one-time personal licence with a stated updates/support period, plus optional
institutional terms, before adopting a mandatory recurring subscription.
Trial duration, pricing and revenue expectations are proposals, not market facts.

No application licence, source mapping, price, trial timer or payment code was
changed by this research.
