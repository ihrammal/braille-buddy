"""Build the Nemeth standard and the Nemeth lessons from Iman's signed review.

Everything here comes from *The Nemeth Braille Code for Mathematics and Science
Notation 2022* (BANA), held as ``braille references/Nemeth_2022_3.pdf``.  The
rulebook prints braille as North American ASCII braille, so each symbol below
is copied in that form from the symbol list at the start of its rule, and each
worked example is copied from a numbered example.  The script then:

* re-reads every cited example from the PDF and stops if the braille it finds
  differs from the braille written here, so a typo cannot reach a learner;
* converts ASCII braille to dot numbers with the standard table;
* writes every row as ``verified`` with a full citation, but only because Iman
  approved its item on the signed sheet archived in
  ``source_material/review_archive/iman-2026-12-13``.  The build stops if any
  item is not "ok", if the sheet and the rows disagree, or if it is unsigned;
* adds the Arabic explanation of every section (``title_ar``, ``body_ar``).

    python scripts/build_nemeth_course.py                 # write everything
    python scripts/build_nemeth_course.py --check         # fail if the output is stale
    python scripts/build_nemeth_course.py --review-sheet  # blank sheet for a new review

The quick-reference chart (``nemeth-code-quick-reference-chart.pdf``) is not
cited: it is a summary, and the rulebook is the primary source.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "braille references" / "Nemeth_2022_3.pdf"
STANDARD_DIR = ROOT / "standards" / "nemeth"
CONTENT_DIR = ROOT / "content" / "nemeth" / "math"
REVIEW_SHEET = ROOT / "review_for_iman" / "nemeth_2022_review_sheet.txt"
#: The sheet Iman signed on 13 December 2026, archived unchanged.  Every row
#: is marked verified only because its item on this sheet says "ok".
SIGNED_SHEET = ROOT / "source_material" / "review_archive" / "iman-2026-12-13" / "nemeth_2022_review_sheet.txt"
SIGNED_SHEET_RELATIVE = "source_material/review_archive/iman-2026-12-13/nemeth_2022_review_sheet.txt"
REVIEWER = "iman"
REVIEW_DATE = "2026-12-13"

SOURCE = {
    "source_id": "nemeth_code_2022",
    "source_title": "The Nemeth Braille Code for Mathematics and Science Notation",
    "source_authority": "Braille Authority of North America (BANA)",
    "source_version": "2022",
    "source_year": "2022",
    "source_location": "braille references/Nemeth_2022_3.pdf",
}

#: North American ASCII braille: character -> dots.  Both cases and the
#: duplicate characters the rulebook uses (` and @, ~ and ^, | and \) map to
#: the same cell.
ASCII = {
    " ": (), "a": (1,), "b": (1, 2), "c": (1, 4), "d": (1, 4, 5), "e": (1, 5),
    "f": (1, 2, 4), "g": (1, 2, 4, 5), "h": (1, 2, 5), "i": (2, 4), "j": (2, 4, 5),
    "k": (1, 3), "l": (1, 2, 3), "m": (1, 3, 4), "n": (1, 3, 4, 5), "o": (1, 3, 5),
    "p": (1, 2, 3, 4), "q": (1, 2, 3, 4, 5), "r": (1, 2, 3, 5), "s": (2, 3, 4),
    "t": (2, 3, 4, 5), "u": (1, 3, 6), "v": (1, 2, 3, 6), "w": (2, 4, 5, 6),
    "x": (1, 3, 4, 6), "y": (1, 3, 4, 5, 6), "z": (1, 3, 5, 6),
    "&": (1, 2, 3, 4, 6), "=": (1, 2, 3, 4, 5, 6), "(": (1, 2, 3, 5, 6),
    "!": (2, 3, 4, 6), ")": (2, 3, 4, 5, 6), "*": (1, 6), "<": (1, 2, 6),
    "%": (1, 4, 6), "?": (1, 4, 5, 6), ":": (1, 5, 6), "$": (1, 2, 4, 6),
    "]": (1, 2, 4, 5, 6), "}": (1, 2, 4, 5, 6), "\\": (1, 2, 5, 6), "|": (1, 2, 5, 6),
    "[": (2, 4, 6), "{": (2, 4, 6),
    "1": (2,), "2": (2, 3), "3": (2, 5), "4": (2, 5, 6), "5": (2, 6), "6": (2, 3, 5),
    "7": (2, 3, 5, 6), "8": (2, 3, 6), "9": (3, 5), "0": (3, 5, 6),
    "/": (3, 4), "+": (3, 4, 6), "#": (3, 4, 5, 6), ">": (3, 4, 5), "'": (3,),
    "-": (3, 6), "@": (4,), "`": (4,), "^": (4, 5), "~": (4, 5), "_": (4, 5, 6),
    '"': (5,), ".": (4, 6), ";": (5, 6), ",": (6,),
}


def cells(ascii_braille: str) -> list[list[int]]:
    return [list(ASCII[ch.lower()]) for ch in ascii_braille]


def dots_text(ascii_braille: str) -> str:
    parts = []
    for cell in cells(ascii_braille):
        parts.append("-".join(map(str, cell)) if cell else "space")
    return ", ".join(parts)


def unicode_braille(ascii_braille: str) -> str:
    out = []
    for cell in cells(ascii_braille):
        value = 0
        for dot in cell:
            value |= 1 << (dot - 1)
        out.append(chr(0x2800 + value))
    return "".join(out)


# --------------------------------------------------------------- symbol rows
# (symbol, ASCII braille, name, table, category, rule, PDF page, printed page)
R4 = ("Rule 4, Nemeth Code Switch Indicators", 54, "4-1")
R3 = ("Rule 3, Numeric Signs and Symbols", 28, "3-1")
R8 = ("Rule 8, Punctuation Signs and Symbols", 112, "8-1")
R13 = ("Rule 13, Fraction Indicators", 155, "13-1")
R14 = ("Rule 14, Superscripts and Subscripts", 170, "14-1")
R16 = ("Rule 16, Radicals", 222, "16-1")
R19 = ("Rule 19, Signs and Symbols of Grouping", 253, "19-1")
R20A = ("Rule 20, Signs and Symbols of Operation", 266, "20-1")
R20B = ("Rule 20, Signs and Symbols of Operation", 267, "20-2")
R21A = ("Rule 21, Signs and Symbols of Comparison", 277, "21-1")
R21B = ("Rule 21, Signs and Symbols of Comparison", 278, "21-2")
R23A = ("Rule 23, Miscellaneous Signs and Symbols", 306, "23-1")
R23B = ("Rule 23, Miscellaneous Signs and Symbols", 307, "23-2")
R6 = ("Rule 6.1.4, Greek Alphabet (Standard)", 88, "6-3")
R6I = ("Rule 6, Alphabetic Indicators", 86, "6-1")
R2 = ("Rule 2, Capitalization Indicators", 23, "2-1")
R6C = ("Rule 6.2.1, capital Greek letters (alphabetic indicator, then capitalization indicator)", 89, "6-4")

SYMBOLS = [
    # Indicators.  The symbol is a description: these have no print sign.
    ("opening Nemeth Code indicator", "_%", "opening Nemeth Code indicator", "indicators", "code switch", R4),
    ("Nemeth Code terminator", "_:", "Nemeth Code terminator", "indicators", "code switch", R4),
    ("single-word switch indicator", ",'", "single-word switch indicator", "indicators", "code switch", R4),
    ("number", "#", "numeric indicator", "indicators", "numeric", R3),
    ("punctuation indicator", "_", "punctuation indicator", "indicators", "punctuation", R8),
    ("capital", ",", "capitalization indicator (single)", "indicators", "capitalization", R2),
    ("Greek letter indicator", ".", "Greek standard letter indicator", "indicators", "alphabetic", R6I),
    ("simple fraction opening indicator", "?", "simple fraction, opening indicator", "indicators", "fraction", R13),
    ("simple fraction closing indicator", "#", "simple fraction, closing indicator", "indicators", "fraction", R13),
    ("horizontal fraction line", "/", "horizontal fraction line", "indicators", "fraction", R13),
    ("diagonal fraction line", "_/", "diagonal fraction line (slash)", "indicators", "fraction", R13),
    ("mixed number fraction opening indicator", "_?", "fractional part of a mixed number, opening indicator", "indicators", "fraction", R13),
    ("mixed number fraction closing indicator", "_#", "fractional part of a mixed number, closing indicator", "indicators", "fraction", R13),
    ("complex fraction opening indicator", ",?", "complex fraction, opening indicator", "indicators", "fraction", R13),
    ("complex fraction closing indicator", ",#", "complex fraction, closing indicator", "indicators", "fraction", R13),
    ("superscript indicator", "^", "superscript indicator", "indicators", "level", R14),
    ("subscript indicator", ";", "subscript indicator", "indicators", "level", R14),
    ("baseline indicator", '"', "baseline indicator", "indicators", "level", R14),
    ("index-of-radical indicator", "<", "index-of-radical indicator", "indicators", "radical", R16),
    ("radical termination indicator", "]", "radical termination indicator", "indicators", "radical", R16),
    # Digits and numeric symbols (Nemeth digits sit in the lower part of the cell).
    *[(d, d, f"Nemeth digit {d}", "numbers", "numeric", R3) for d in "1234567890"],
    (".", ".", "decimal point", "numbers", "numeric", R3),
    (",", ",", "comma (mathematical)", "numbers", "numeric", R3),
    # Operations.
    ("+", "+", "plus (or positive sign)", "math", "operation", R20B),
    ("−", "-", "minus (or negative sign)", "math", "operation", R20A),
    ("×", "@*", "multiplication cross (times)", "math", "operation", R20B),
    ("·", "*", "multiplication dot", "math", "operation", R20B),
    ("÷", "./", "divided by", "math", "operation", R20A),
    ("±", "+-", "plus or minus", "math", "operation", R20B),
    ("∓", "-+", "minus or plus", "math", "operation", R20B),
    # Comparisons.
    ("=", ".k", "equals (is equal to)", "math", "comparison", R21A),
    ("≠", "/.k", "is not equal to", "math", "comparison", R21A),
    (">", ".1", "greater than", "math", "comparison", R21A),
    ("<", '"k', "less than", "math", "comparison", R21A),
    ("≡", "_l", "identity (is congruent to)", "math", "comparison", R21A),
    ("∈", "@e", "membership (is an element of)", "math", "comparison", R21A),
    ("⊂", '_"k', "inclusion (is a subset of)", "math", "comparison", R21A),
    ("∶", '"1', "ratio (is to)", "math", "comparison", R21B),
    ("∷", ";2", "proportion (as)", "math", "comparison", R21B),
    ("∼", "@:", "tilde (is similar to)", "math", "comparison", R21B),
    ("∥", "$l", "parallel to", "math", "comparison", R21B),
    ("⊥", "$p", "perpendicular to", "math", "comparison", R21B),
    # Grouping.
    ("(", "(", "left parenthesis", "math", "grouping", R19),
    (")", ")", "right parenthesis", "math", "grouping", R19),
    ("[", "@(", "left bracket", "math", "grouping", R19),
    ("]", "@)", "right bracket", "math", "grouping", R19),
    ("{", ".(", "left brace", "math", "grouping", R19),
    ("}", ".)", "right brace", "math", "grouping", R19),
    ("|", "\\", "vertical bar (single)", "math", "grouping", R19),
    # Radical and miscellaneous signs.
    ("√", ">", "radical (square root)", "math", "radical", R16),
    ("%", "@0", "percent", "math", "miscellaneous", R23B),
    ("$", "@s", "dollar", "math", "miscellaneous", R23B),
    ("¢", "@c", "cent", "math", "miscellaneous", R23B),
    ("∞", ",=", "infinity", "math", "miscellaneous", R23A),
    ("!", "&", "factorial", "math", "miscellaneous", R23A),
    ("′", "'", "prime", "math", "miscellaneous", R23B),
    ("∴", ",*", "therefore", "math", "miscellaneous", R23B),
    # Greek letters: the Greek letter indicator, then the letter.
    *[(g, "." + b, f"Greek {n}", "letters", "greek", R6) for g, b, n in (
        ("α", "a", "alpha"), ("β", "b", "beta"), ("γ", "g", "gamma"), ("δ", "d", "delta"),
        ("ε", "e", "epsilon"), ("θ", "?", "theta"), ("λ", "l", "lambda"), ("μ", "m", "mu"),
        ("π", "p", "pi"), ("ρ", "r", "rho"), ("σ", "s", "sigma"), ("φ", "f", "phi"),
        ("ω", "w", "omega"),
    )],
    *[(g, ".," + b, f"Greek capital {n}", "letters", "greek", R6) for g, b, n in (
        ("Δ", "d", "Delta"), ("Σ", "s", "Sigma"), ("Ω", "w", "Omega"),
    )],
]
SYMBOLS = [
    (*row[:5], R6C) if row[2].startswith("Greek capital") else row for row in SYMBOLS
]

# ------------------------------------------------------------ worked examples
# (example number, PDF page, print form, ASCII braille exactly as printed)
EXAMPLES = {
    "3-13": (31, "+3", "_% +3 _:"),
    "21-26": (291, "x = y", "_% x .k y _:"),
    "3-6": (30, "3.14", "_% #3.14 _:"),
    "3-11": (30, "−1", "_% -#1 _:"),
    "3-4": (29, "1,478.00", "_% #1,478.00 _:"),
    "20-10": (269, "12 ÷ 3", "_% #12./3 _:"),
    "3-54": (38, "2 × 4", "_% #2@*4 _:"),
    "3-14": (31, "1 + x + y = 0", "_% #1+x+y .k #0 _:"),
    "20-40": (274, "x ± y", "_% x+-y _:"),
    "3-25": (32, "0 = x", "_% #0 .k x _:"),
    "21-29": (292, "x > y", "_% x .1 y _:"),
    "21-34": (292, "1 : 2 :: 3 : 6", '_% #1 "1 #2 ;2 #3 "1 #6 _:'),
    "3-24": (32, "(x = 0)", "_% (x .k #0) _:"),
    "3-65": (43, "[0, 1]", "_% @(0, 1@) _:"),
    "19-26": (259, "|x|", "_% \\x\\ _:"),
    "19-10": (255, "4 − 3[4 − 2(6 − 3)] ÷ 3", "_% #4-3`(4-2(6-3)`)./3 _:"),
    "13-1": (156, "1 over 3 (horizontal fraction line)", "_% ?1/3# _:"),
    "13-3": (156, "a + b over c (horizontal fraction line)", "_% ?a+b/c# _:"),
    "13-10": (158, "1/3 (slash, numerator and denominator on the same level)", "_% #1_/3 _:"),
    "13-20": (160, "x times 3 over 8", "_% x?3/8# _:"),
    "13-8": (158, "4 and 3 over 8 (mixed number)", "_% #4_?3/8_# _:"),
    "13-25": (161, "2/3 over 3/2 (complex fraction)", "_% ,?2_/3,/3_/2,# _:"),
    "3-50": (38, "x²", "_% x^2 _:"),
    "14-4": (172, "y³", "_% y~3 _:"),
    "14-7": (172, "x with subscript a", "_% x;a _:"),
    "14-6": (172, "x to the power −2", "_% x~-2 _:"),
    "19-9": (255, "(x² + y²)(x − y)", '_% (x~2"+y~2")(x-y) _:'),
    "16-1": (222, "√2", "_% >2] _:"),
    "16-2": (222, "√(x + y)", "_% >x+y] _:"),
    "16-6": (223, "3√a", "_% #3>a] _:"),
    "16-10": (224, "cube root of 2", "_% <3>2] _:"),
    "23-13": (312, "90° + 90° = 180°", '_% #90~.*"+90~.* .k #180~.* _:'),
    "3-64": (42, "80%–90%", "_% #80`0-90`0 _:"),
    "3-2": (29, "$1,378.07", "_% `s1,378.07 _:"),
    "6-1a": (89, "α", "_% .a _:"),
    "6-1b": (89, "Σ", "_% .,s _:"),
    "6-1c": (89, "π", "_% .p _:"),
    "6-6": (90, "αβ", "_% .a.b _:"),
}


# ----------------------------------------------------------- Arabic explanations
#: The course is taught in English with an Arabic explanation of each section
#: (Iman's decision on sheet 09, 13 December 2026).  Keyed by the English
#: section title; the braille itself is never translated.
ARABIC = {
    "When Nemeth is used": ("متى يُستخدم نيميث",
        "في النص العلمي يُكتب كل تعبير رياضي بنظام نيميث، حتى لو كان رمزًا واحدًا. أما النص الأدبي حوله فيبقى بنظام برايل الإنجليزي الموحّد (UEB). (القاعدتان 4.3 و4.4، صفحة PDF رقم 55.)"),
    "Opening and closing": ("الفتح والإغلاق",
        "مؤشر بدء نيميث هو النقاط 4-5-6 ثم 1-4-6، ويُوضع قبل التعبير الرياضي وتليه مسافة. ومؤشر إنهاء نيميث هو النقاط 4-5-6 ثم 1-5-6، ويُوضع بعد التعبير وتسبقه مسافة. (القاعدة 4.2، صفحة PDF رقم 54.)"),
    "A UEB word inside Nemeth": ("كلمة UEB داخل نيميث",
        "مؤشر التبديل لكلمة واحدة، النقطة 6 ثم النقطة 3، يسمح بكتابة كلمة واحدة بنظام UEB داخل نص نيميث دون إغلاق نيميث أولًا. (القاعدة 4.2، صفحة PDF رقم 54.)"),
    "Lower-cell digits": ("الأرقام في أسفل الخلية",
        "الرقم 1 هو النقطة 2، والرقم 2 هو النقطتان 2-3، والرقم 3 هو النقطتان 2-5، وهكذا حتى الرقم 0، وهو النقاط 3-5-6. فالأرقام في نيميث هي أشكال الحروف من a إلى j منقولةً إلى أسفل الخلية. (القاعدة 3.1.2، صفحة PDF رقم 28.)"),
    "The numeric indicator": ("مؤشر الرقم",
        "مؤشر الرقم هو النقاط 3-4-5-6، ويُوضع قبل العدد الذي يبدأ به السطر أو الذي يأتي بعد مسافة. أما العدد الذي يأتي مباشرة بعد رمز مثل علامة الجمع فلا يحتاج إليه. (القاعدة 3، صفحات PDF من 28 إلى 31.)"),
    "Decimal point and comma": ("الفاصلة العشرية وفاصلة الآلاف",
        "الفاصلة العشرية هي النقطتان 4-6، والفاصلة داخل العدد هي النقطة 6. (القاعدة 3.2، صفحتا PDF رقم 28 و29.)"),
    "The four operations": ("العمليات الأربع",
        "علامة الجمع هي النقاط 3-4-6، وعلامة الطرح هي النقطتان 3-6. وعلامة الضرب (×) هي النقطة 4 ثم النقطتان 1-6، ونقطة الضرب هي النقطتان 1-6. وعلامة القسمة هي النقطتان 4-6 ثم النقطتان 3-4. (القاعدة 20، صفحتا PDF رقم 266 و267.)"),
    "No spaces": ("بلا مسافات",
        "لا تُترك مسافة قبل علامة العملية ولا بعدها. ففي 12 ÷ 3 يأتي الرقم 3 بعد العلامة مباشرة، لذلك لا يُكتب قبله مؤشر الرقم. (المثال 20-10، صفحة PDF رقم 269.)"),
    "Equals and its relatives": ("علامة المساواة وما يشبهها",
        "علامة المساواة هي النقطتان 4-6 ثم 1-3، وعلامة «لا يساوي» تضع النقطتين 3-4 قبلها. وعلامة «أكبر من» هي النقطتان 4-6 ثم النقطة 2، وعلامة «أصغر من» هي النقطة 5 ثم النقطتان 1-3. (القاعدة 21، صفحة PDF رقم 277.)"),
    "Spacing": ("المسافات",
        "تُترك مسافة قبل علامة المقارنة وبعدها، والعدد الذي يأتي بعد هذه المسافة يُكتب قبله مؤشر الرقم. (المثالان 3-25 و21-29، صفحتا PDF رقم 32 و292.)"),
    "Parentheses, brackets, braces": ("الأقواس بأنواعها",
        "القوس الأيسر هو النقاط 1-2-3-5-6، والقوس الأيمن هو النقاط 2-3-4-5-6. والأقواس المربعة تضع النقطة 4 قبلهما، والأقواس المعقوفة تضع النقطتين 4-6 قبلهما. (القاعدة 19، صفحة PDF رقم 253.)"),
    "No numeric indicator after a left grouping sign": ("لا مؤشر رقم بعد قوس الفتح",
        "العدد الذي يأتي مباشرة بعد قوس فتح لا يُكتب قبله مؤشر الرقم. (المثالان 3-65 و19-10، صفحتا PDF رقم 43 و255.)"),
    "Opening, line, closing": ("الفتح وخط الكسر والإغلاق",
        "مؤشر فتح الكسر البسيط هو النقاط 1-4-5-6، وخط الكسر الأفقي هو النقطتان 3-4، ومؤشر إغلاق الكسر هو النقاط 3-4-5-6. (القاعدة 13، صفحة PDF رقم 155.)"),
    "Slash fractions": ("الكسر بالخط المائل",
        "إذا كُتب الكسر في الطباعة بخط مائل، يُستخدم خط الكسر المائل، النقاط 4-5-6 ثم 3-4. وإذا كان البسط والمقام على مستوى السطر نفسه لا تُستخدم مؤشرات الكسر. (القاعدة 13، صفحتا PDF رقم 157 و158.)"),
    "Mixed numbers": ("الأعداد الكسرية",
        "الجزء الكسري من العدد الكسري يبدأ بالنقاط 4-5-6 ثم 1-4-5-6، وينتهي بالنقاط 4-5-6 ثم 3-4-5-6. (القاعدة 13، صفحتا PDF رقم 155 و158.)"),
    "Complex fractions": ("الكسور المركّبة",
        "الكسر المركّب، الذي يكون بسطه أو مقامه كسرًا، يبدأ بالنقطة 6 ثم 1-4-5-6، وينتهي بالنقطة 6 ثم 3-4-5-6. وخط الكسر الرئيسي فيه هو النقطة 6 ثم 3-4. (القاعدة 13.5، صفحتا PDF رقم 155 و161.)"),
    "Level indicators": ("مؤشرات المستوى",
        "مؤشر الأس (الكتابة المرتفعة) هو النقطتان 4-5، ومؤشر الكتابة المنخفضة هو النقطتان 5-6، ومؤشر العودة إلى السطر الأساسي هو النقطة 5. (القاعدة 14، صفحة PDF رقم 170.)"),
    "Returning to the baseline": ("العودة إلى السطر الأساسي",
        "بعد الأس، يلزم مؤشر السطر الأساسي قبل أي رمز يكمل على السطر الرئيسي، كما في (x² + y²). والمسافة أيضًا تعيد الكتابة إلى السطر الأساسي. (المثال 19-9، صفحة PDF رقم 255.)"),
    "Three parts": ("ثلاثة أجزاء",
        "رمز الجذر هو النقاط 3-4-5، ويليه التعبير الذي تحت الجذر، ثم مؤشر إنهاء الجذر، النقاط 1-2-4-5-6. (القاعدة 16.1، صفحة PDF رقم 222.)"),
    "Index of a radical": ("دليل الجذر",
        "للجذر التكعيبي أو أي جذر له دليل، يأتي أولًا مؤشر دليل الجذر، النقاط 1-2-6، ثم الدليل، ثم رمز الجذر. (القاعدة 16، صفحة PDF رقم 224.)"),
    "Percent and money": ("النسبة المئوية والعملة",
        "النسبة المئوية هي النقطة 4 ثم النقاط 3-5-6. وعلامة الدولار هي النقطة 4 ثم الحرف s، وعلامة السنت هي النقطة 4 ثم الحرف c. (القاعدة 23، صفحة PDF رقم 307.)"),
    "Degrees": ("الدرجات",
        "علامة الدرجة نقطة مجوّفة مرتفعة: مؤشر الأس، ثم النقطتان 4-6 ثم 1-6. (المثال 23-13، صفحة PDF رقم 312.)"),
    "Other signs": ("رموز أخرى",
        "اللانهاية هي النقطة 6 ثم الخلية الكاملة. والمضروب (!) هو النقاط 1-2-3-4-6. وعلامة الشرطة (′) هي النقطة 3. وعلامة «إذن» (∴) هي النقطة 6 ثم النقطتان 1-6. (القاعدة 23، صفحتا PDF رقم 306 و307.)"),
    "The Greek letter indicator": ("مؤشر الحرف اليوناني",
        "تأتي النقطتان 4-6 قبل كل حرف يوناني، ثم الحرف الإنجليزي المقابل له: ألفا هي a، وبيتا هي b، وباي هي p. أما ثيتا، التي ليس لها حرف إنجليزي مقابل، فهي النقاط 1-4-5-6. (القاعدة 6.1.4، صفحة PDF رقم 88.)"),
    "Capitals and sequences": ("الحروف الكبيرة والمتتالية",
        "الحرف اليوناني الكبير يضع مؤشر الحرف الكبير بعد مؤشر الحرف اليوناني. ولكل حرف في سلسلة من الحروف اليونانية مؤشره الخاص. (المثالان 6-1 و6-6، صفحتا PDF رقم 89 و90.)"),
    "Putting it together": ("جمع ما تعلّمته",
        "كل تمرين هنا مثال كامل من كتاب قواعد نيميث 2022. اكتب كل خلية، بما في ذلك مؤشرات التبديل والمسافات."),
}


# --------------------------------------------------------------------- lessons
def _lesson(order, title, objective, introduction, symbols, explanations, examples, identify=()):
    return dict(order=order, title=title, objective=objective, introduction=introduction,
                symbols=symbols, explanations=explanations, examples=examples, identify=identify)


LESSONS = [
    _lesson(1, "Switching into Nemeth Code",
            "Recognise the opening Nemeth Code indicator and the Nemeth Code terminator, and know when they are used.",
            "In a text written in Unified English Braille, mathematics is written in Nemeth Code. Two indicators mark where Nemeth starts and where it stops.",
            ["opening Nemeth Code indicator", "Nemeth Code terminator", "single-word switch indicator"],
            [("When Nemeth is used",
              "In a technical text, every mathematical expression is written in Nemeth Code, even a single sign. Literary text around it stays in UEB. (Rule 4.3 and 4.4, PDF page 55.)"),
             ("Opening and closing",
              "The opening Nemeth Code indicator, dots 4-5-6 then 1-4-6, is followed by a space and placed before the mathematics. The Nemeth Code terminator, dots 4-5-6 then 1-5-6, is preceded by a space and placed after it. (Rule 4.2, PDF page 54.)"),
             ("A UEB word inside Nemeth",
              "The single-word switch indicator, dot 6 then dot 3, lets one UEB word appear inside a Nemeth passage without closing Nemeth first. (Rule 4.2, PDF page 54.)")],
            ["3-13", "21-26"]),
    _lesson(2, "The numeric indicator and Nemeth digits",
            "Write Nemeth digits, the numeric indicator, the decimal point and the mathematical comma.",
            "Nemeth digits use the shapes of the letters a to j moved to the lower part of the cell.",
            ["number", *"1234567890", ".", ","],
            [("Lower-cell digits",
              "Digit 1 is dot 2, digit 2 is dots 2-3, digit 3 is dots 2-5, and so on, down to digit 0, dots 3-5-6. (Rule 3.1.2, PDF page 28.)"),
             ("The numeric indicator",
              "The numeric indicator, dots 3-4-5-6, is placed before a number that begins a line or follows a space. A number directly after a sign such as plus does not take it. (Rule 3, PDF pages 28 to 31.)"),
             ("Decimal point and comma",
              "The decimal point is dots 4-6 and the mathematical comma inside a numeral is dot 6. (Rule 3.2, PDF pages 28 and 29.)")],
            ["3-6", "3-11", "3-4"], identify=["5", "8"]),
    _lesson(3, "Signs of operation",
            "Write plus, minus, times and divided by, and know that they are not spaced.",
            "Signs of operation are written without spaces on either side.",
            ["+", "−", "×", "·", "÷", "±", "∓"],
            [("The four operations",
              "Plus is dots 3-4-6. Minus is dots 3-6. The multiplication cross is dot 4 then dots 1-6, and the multiplication dot is dots 1-6. Divided by is dots 4-6 then dots 3-4. (Rule 20, PDF pages 266 and 267.)"),
             ("No spaces",
              "No space is left before or after a sign of operation. In 12 ÷ 3 the number 3 follows the sign directly, so it has no numeric indicator. (Example 20-10, PDF page 269.)")],
            ["20-10", "3-54", "3-14", "20-40"], identify=["+", "÷"]),
    _lesson(4, "Signs of comparison",
            "Write equals, not equal, greater than, less than, ratio and proportion, with a space on each side.",
            "Signs of comparison, unlike signs of operation, have a space before and after them.",
            ["=", "≠", ">", "<", "∶", "∷", "≡", "∼"],
            [("Equals and its relatives",
              "Equals is dots 4-6 then 1-3. Not equal puts dots 3-4 in front of it. Greater than is dots 4-6 then dot 2; less than is dot 5 then dots 1-3. (Rule 21, PDF page 277.)"),
             ("Spacing",
              "Leave a space before and after a comparison sign. A number after that space takes the numeric indicator. (Examples 3-25 and 21-29, PDF pages 32 and 292.)")],
            ["3-25", "21-29", "21-34"], identify=["=", "<"]),
    _lesson(5, "Grouping symbols",
            "Write parentheses, brackets, braces and vertical bars.",
            "Parentheses are single cells. Brackets and braces add a cell in front of the parenthesis.",
            ["(", ")", "[", "]", "{", "}", "|"],
            [("Parentheses, brackets, braces",
              "The left parenthesis is dots 1-2-3-5-6 and the right one is dots 2-3-4-5-6. Brackets put dot 4 in front; braces put dots 4-6 in front. (Rule 19, PDF page 253.)"),
             ("No numeric indicator after a left grouping sign",
              "A number that follows a left grouping sign directly does not take the numeric indicator. (Examples 3-65 and 19-10, PDF pages 43 and 255.)")],
            ["3-24", "3-65", "19-26", "19-10"], identify=["(", "["]),
    _lesson(6, "Simple fractions",
            "Write a simple fraction with opening and closing fraction indicators.",
            "A fraction is enclosed between an opening and a closing fraction indicator.",
            ["simple fraction opening indicator", "simple fraction closing indicator",
             "horizontal fraction line", "diagonal fraction line"],
            [("Opening, line, closing",
              "The simple fraction opening indicator is dots 1-4-5-6, the horizontal fraction line is dots 3-4, and the closing indicator is dots 3-4-5-6. (Rule 13, PDF page 155.)"),
             ("Slash fractions",
              "When print uses a slash, the diagonal fraction line, dots 4-5-6 then 3-4, is used instead. When numerator and denominator are on the same level as the rest, the fraction indicators are not used. (Rule 13, PDF pages 157 and 158.)")],
            ["13-1", "13-3", "13-10", "13-20"]),
    _lesson(7, "Mixed numbers and complex fractions",
            "Write mixed numbers and complex fractions.",
            "A mixed number and a fraction made of fractions each have their own indicators.",
            ["mixed number fraction opening indicator", "mixed number fraction closing indicator",
             "complex fraction opening indicator", "complex fraction closing indicator"],
            [("Mixed numbers",
              "The fractional part of a mixed number opens with dots 4-5-6 then 1-4-5-6 and closes with dots 4-5-6 then 3-4-5-6. (Rule 13, PDF pages 155 and 158.)"),
             ("Complex fractions",
              "A complex fraction, whose numerator or denominator is itself a fraction, opens with dot 6 then 1-4-5-6 and closes with dot 6 then 3-4-5-6. Its main fraction line is dot 6 then 3-4. (Rule 13.5, PDF pages 155 and 161.)")],
            ["13-8", "13-25"]),
    _lesson(8, "Superscripts and subscripts",
            "Write powers and subscripts using level indicators.",
            "Raised and lowered signs are shown with level indicators that move the reading level up or down.",
            ["superscript indicator", "subscript indicator", "baseline indicator"],
            [("Level indicators",
              "The superscript indicator is dots 4-5, the subscript indicator is dots 5-6, and the baseline indicator, which returns to the main line, is dot 5. (Rule 14, PDF page 170.)"),
             ("Returning to the baseline",
              "After a superscript, the baseline indicator is needed before a sign that continues on the main line, as in (x² + y²). A space also returns to the baseline. (Example 19-9, PDF page 255.)")],
            ["3-50", "14-4", "14-7", "14-6", "19-9"]),
    _lesson(9, "Radicals",
            "Write square roots and roots with an index.",
            "A radical is written as the radical sign, the expression under it, and a termination indicator.",
            ["√", "index-of-radical indicator", "radical termination indicator"],
            [("Three parts",
              "The radical symbol is dots 3-4-5. The expression under the radical follows, then the termination indicator, dots 1-2-4-5-6. (Rule 16.1, PDF page 222.)"),
             ("Index of a radical",
              "For a cube root or other index, the index-of-radical indicator, dots 1-2-6, comes first, then the index, then the radical. (Rule 16, PDF page 224.)")],
            ["16-1", "16-2", "16-6", "16-10"]),
    _lesson(10, "Percent, money and degrees",
            "Write percent, the dollar and cent signs, and degrees.",
            "Several common signs are written with dot 4 in front of a letter or digit.",
            ["%", "$", "¢", "∞", "!", "′", "∴"],
            [("Percent and money",
              "Percent is dot 4 then dots 3-5-6. The dollar sign is dot 4 then the letter s, and the cent sign is dot 4 then the letter c. (Rule 23, PDF page 307.)"),
             ("Degrees",
              "The degree sign is a superscript hollow dot: the superscript indicator, then dots 4-6 and 1-6. (Example 23-13, PDF page 312.)"),
             ("Other signs",
              "Infinity is dot 6 then the full cell. Factorial is dots 1-2-3-4-6. The prime is dot 3. Therefore is dot 6 then dots 1-6. (Rule 23, PDF pages 306 and 307.)")],
            ["23-13", "3-64", "3-2"], identify=["%"]),
    _lesson(11, "Greek letters",
            "Write the Greek letters most used in mathematics.",
            "A Greek letter is the Greek letter indicator, dots 4-6, followed by the corresponding letter.",
            ["Greek letter indicator", "α", "β", "γ", "δ", "ε", "θ", "λ", "μ", "π", "ρ", "σ", "φ", "ω", "Δ", "Σ", "Ω"],
            [("The Greek letter indicator",
              "Dots 4-6 come before each Greek letter, and the letter is the matching English letter: alpha is a, beta is b, pi is p. Theta, which has no English partner, is dots 1-4-5-6. (Rule 6.1.4, PDF page 88.)"),
             ("Capitals and sequences",
              "A capital Greek letter puts the capitalization indicator after the Greek letter indicator. Each letter in a sequence has its own indicator. (Examples 6-1 and 6-6, PDF pages 89 and 90.)")],
            ["6-1a", "6-1b", "6-1c", "6-6"], identify=["π", "θ"]),
    _lesson(12, "Review: reading whole expressions",
            "Write complete expressions that combine numbers, operations, comparisons, fractions and radicals.",
            "This lesson brings the earlier lessons together in full examples from the rulebook.",
            [],
            [("Putting it together",
              "Each exercise is a complete example from the Nemeth Code 2022 rulebook. Write every cell, including the switch indicators and spaces.")],
            ["3-14", "13-8", "16-2", "21-34", "19-10", "23-13"]),
]


# ------------------------------------------------------------------- building
def _source(rule: str, pdf_page: int, printed: str, extra: str = "") -> dict:
    where = f"PDF p.{pdf_page}; printed p.{printed}; {rule}"
    if extra:
        where += f"; {extra}"
    return {**SOURCE, "page_or_section": where, "verification_status": "verified",
            "verified_by": REVIEWER, "verification_date": REVIEW_DATE, "notes": ""}


#: The rulebook's grouping of signs, mapped to the categories the standards
#: validator accepts.
CATEGORIES = {
    "code switch": "indicators", "numeric": "numbers", "punctuation": "indicators",
    "capitalization": "indicators", "alphabetic": "indicators", "fraction": "indicators",
    "level": "exponents", "radical": "roots", "operation": "arithmetic",
    "comparison": "relations", "grouping": "grouping", "miscellaneous": "general",
    "greek": "greek", "worked example": "math",
}


def _row(row_id: str, symbol: str, ascii_braille: str, name: str, table: str, category: str, source: dict) -> dict:
    category = CATEGORIES[category]
    flat = [dot for cell in cells(ascii_braille) for dot in cell]
    return {
        "id": row_id, "symbol": symbol, "braille_unicode": unicode_braille(ascii_braille),
        "dot_numbers": flat, "cells": cells(ascii_braille), "name": name, "language": "nemeth",
        "level": "math", "category": category, "pronunciation": "", "description": "",
        "examples": [], "notes": f"ASCII braille in the rulebook: {ascii_braille}",
        "verification": "verified", "sources": [], "source": [source],
        "source_citation": f"{SOURCE['source_authority']}, {SOURCE['source_title']} {SOURCE['source_year']} - {source['page_or_section']}",
        "variant": "", "contraction_type": None, "condition": "any", "group_indicator": False,
    }


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "sign"


def signed_decisions() -> list[tuple[str, str]]:
    """Read the signed sheet: (row name, decision) for each numbered item.

    The build stops unless every item is approved ("ok") and the sheet carries
    Iman's name and the date, so no row can be marked verified by accident.
    """
    text = SIGNED_SHEET.read_text(encoding="utf-8-sig")
    items = re.split(r"\n\s*(\d+)\. ", "\n" + text.split("===", 1)[1])
    decisions = []
    for number, block in zip(items[1::2], items[2::2]):
        name = block.splitlines()[0].strip()
        after = block.split("Decision / القرار:", 1)[1].split("\n\n", 1)[0]
        decision = re.sub(r"[_\s]+", " ", after).strip().split("Reviewer")[0].strip()
        decisions.append((name, decision))
    signature = text.rsplit("Reviewer", 1)[1]
    if "Iman Rammal" not in signature or "13/12/2026" not in signature:
        raise SystemExit("The archived Nemeth review sheet is not signed and dated.")
    return decisions


def apply_review(tables: dict[str, list[dict]]) -> None:
    """Attach each row's approved item on the signed sheet, in sheet order."""
    rows = [row for table in ("indicators", "numbers", "math", "letters") for row in tables[table]]
    decisions = signed_decisions()
    if len(decisions) != len(rows):
        raise SystemExit(f"The signed sheet has {len(decisions)} items; the course has {len(rows)} rows.")
    for number, (row, (name, decision)) in enumerate(zip(rows, decisions), start=1):
        if name != row["name"]:
            raise SystemExit(f"Sheet item {number} is {name!r}, but the row is {row['name']!r}.")
        if not re.fullmatch(r"(ok)+", decision.lower().replace(" ", "")):
            raise SystemExit(f"Sheet item {number} ({name}) is not approved: {decision!r}")
        row["source"][0]["notes"] = (f"Item {number} approved (ok) by Iman Rammal on the signed sheet "
                                     f"{SIGNED_SHEET_RELATIVE}, 13 December 2026.")


def symbol_rows() -> dict[str, list[dict]]:
    tables: dict[str, list[dict]] = {"indicators": [], "numbers": [], "math": [], "letters": []}
    for index, (symbol, braille, name, table, category, (rule, page, printed)) in enumerate(SYMBOLS):
        row_id = f"nemeth-{table}-{index:03d}-{_slug(name)}"
        tables[table].append(_row(row_id, symbol, braille, name, table, category, _source(rule, page, printed)))
    for number, (page, print_form, braille) in EXAMPLES.items():
        rule_number = number.split("-")[0]
        tables["math"].append(_row(
            f"nemeth-example-{number}", print_form, braille, f"Example {number}: {print_form}",
            "math", "worked example", _source(f"Rule {rule_number}", page, "", f"Example {number.rstrip('abc')}")))
    apply_review(tables)
    return tables


def _row_for(tables: dict, symbol: str) -> dict:
    for rows in tables.values():
        for row in rows:
            if row["symbol"] == symbol and not row["id"].startswith("nemeth-example-"):
                return row
    raise KeyError(symbol)


def _spoken(symbol: str, row: dict) -> str:
    return row["name"] if symbol == row["name"] or len(symbol) > 3 else f"{symbol} ({row['name']})"


def lessons(tables: dict) -> list[dict]:
    built = []
    for spec in LESSONS:
        lesson_id = f"nm-math-{spec['order']:02d}"
        exercises = []
        for symbol in spec["symbols"]:
            row = _row_for(tables, symbol)
            label = _spoken(symbol, row)
            exercises.append({
                "id": f"{lesson_id}-w{len(exercises) + 1}", "type": "write", "symbol": symbol,
                "solution": row["cells"], "reference_entry_id": row["id"],
                "question": f"Write the {label}.",
                "audio_text": row["name"],
                "explanation": f"The {row['name']} is written {dots_text(_ascii_of(row))}. Source: {row['source'][0]['page_or_section']}.",
            })
        for symbol in spec["identify"]:
            row = _row_for(tables, symbol)
            distractors = [s for s in spec["symbols"] if s != symbol and len(s) <= 2][:3]
            if len(distractors) < 2:
                raise ValueError(f"{lesson_id}: not enough wrong choices for {symbol!r}")
            exercises.append({
                "id": f"{lesson_id}-i{len(exercises) + 1}", "type": "identify", "symbol": symbol,
                "choices": [symbol, *distractors],
                "question": f"Which sign is written {dots_text(_ascii_of(row))}?",
            })
        for number in spec["examples"]:
            page, print_form, braille = EXAMPLES[number]
            row_id = f"nemeth-example-{number}"
            exercises.append({
                "id": f"{lesson_id}-x{len(exercises) + 1}", "type": "write", "symbol": print_form,
                "solution": cells(braille), "reference_entry_id": row_id,
                "question": f"Write in Nemeth Code, with the switch indicators: {print_form}",
                "audio_text": print_form,
                "explanation": f"Rulebook Example {number.rstrip('abc')}, PDF page {page}: {dots_text(braille)}. Keep the spaces.",
            })
        built.append({
            "id": lesson_id, "language": "nemeth", "category": "math", "level": "math",
            "order": spec["order"], "standard": "nemeth", "title": spec["title"],
            "objective": spec["objective"], "introduction": spec["introduction"],
            "difficulty": 3 if spec["order"] < 6 else 4, "estimated_minutes": 15,
            "symbols": list(dict.fromkeys([*spec["symbols"], *[EXAMPLES[n][1] for n in spec["examples"]]])),
            "sections": [{"kind": "explanation", "title": title, "body": body,
                          "title_ar": ARABIC[title][0], "body_ar": ARABIC[title][1]}
                         for title, body in spec["explanations"]],
            "exercises": exercises,
        })
    return built


def _ascii_of(row: dict) -> str:
    return row["notes"].split(": ", 1)[1]


def check_examples_against_pdf() -> list[str]:
    """Re-read every cited example and report any braille that differs."""
    import pymupdf

    document = pymupdf.open(PDF)
    problems = []
    for number, (page, _print, braille) in EXAMPLES.items():
        text = document[page - 1].get_text().replace("·", " ")
        lines = [" ".join(line.split()) for line in text.splitlines()]
        wanted = " ".join(braille.split())
        if not any(line == wanted for line in lines):
            problems.append(f"Example {number} on PDF page {page}: {braille!r} not found")
    greek_letters = [line.strip() for line in document[88 - 1].get_text().splitlines()]
    for symbol, braille, name, _table, category, (rule, page, _printed) in SYMBOLS:
        page_text = document[page - 1].get_text()
        if category == "greek":  # noqa: SIM102
            # The table on PDF page 88 gives the letter; the Greek letter
            # indicator (dots 4-6) is listed on PDF page 86, and the capital
            # form is stated in 6.2.1 on PDF page 89.
            letter = braille.lstrip(".,")
            capital_rule = "alphabetic indicator precedes the" in " ".join(page_text.split())
            if letter not in greek_letters or (braille.startswith(".,") and not capital_rule):
                problems.append(f"{name}: letter {letter!r} not confirmed on PDF page {page}")
            continue
        if braille.replace("@", "`") not in page_text and braille.replace("`", "@") not in page_text \
                and braille.replace("^", "~") not in page_text:
            problems.append(f"{name}: {braille!r} not on PDF page {page} ({rule})")
    return problems


def review_sheet(tables: dict) -> str:
    lines = [
        "BRAILLEBUDDY - NEMETH CODE 2022 REVIEW SHEET",
        "مراجعة رموز نيميث 2022",
        "",
        "Source: The Nemeth Braille Code for Mathematics and Science Notation 2022 (BANA),",
        "braille references/Nemeth_2022_3.pdf. Page numbers are PDF pages.",
        "",
        "For each row write OK, or the correction. Nothing is shown to learners as",
        "verified until this sheet is signed. Sign and date at the end.",
        "لكل سطر اكتبي: موافق، أو التصحيح. لا يُعتمد أي رمز قبل توقيع هذه الورقة.",
        "",
    ]
    number = 0
    for table in ("indicators", "numbers", "math", "letters"):
        lines.append(f"=== {table.upper()} ===")
        for row in tables[table]:
            number += 1
            lines.append(f"{number:3d}. {row['name']}")
            if row["symbol"] != row["name"]:
                lines.append(f"     Print: {row['symbol']}")
            lines.append(f"     Braille: {row['braille_unicode']}   dots: {dots_text(_ascii_of(row))}")
            lines.append(f"     Source: {row['source'][0]['page_or_section']}")
            lines.append("     Decision / القرار: ____________________")
            lines.append("")
    lines += ["Reviewer / المراجِعة: ______________________   Date / التاريخ: ____________", ""]
    return "\n".join(lines)


def outputs() -> dict[Path, str]:
    tables = symbol_rows()
    files: dict[Path, str] = {}

    def dump(value) -> str:
        return json.dumps(value, ensure_ascii=False, indent=2) + "\n"

    files[STANDARD_DIR / "standard.json"] = dump({
        "id": "nemeth", "name": "Nemeth Braille Code for Mathematics and Science Notation",
        "language": "nemeth", "version": "BANA 2022",
        "description": "Nemeth Code, the braille code for mathematics used with UEB in North America.",
        "notes": "Rows copied from the 2022 rulebook with page citations; all verified by Iman Rammal on 13 December 2026. Built by scripts/build_nemeth_course.py.",
        "sources": ["The Nemeth Braille Code for Mathematics and Science Notation 2022 (BANA)"],
        "languages": {"nemeth": {"standard": "nemeth", "default": False, "native_name": "Nemeth"}},
        "tables": {name: f"{name}.json" for name in tables},
    })
    files[STANDARD_DIR / "metadata.json"] = dump({
        "standard": "nemeth", "name": "Nemeth Braille Code for Mathematics and Science Notation",
        "language": "nemeth", "edition": "The Nemeth Braille Code for Mathematics and Science Notation 2022",
        "authority": "Braille Authority of North America (BANA)", "dataset_version": "1.0.0",
        "last_verified": REVIEW_DATE, "is_sample": False, "verification": "verified", "languages": ["nemeth"],
        "sources": [], "notes": f"Every row cites its rule and PDF page. All rows were approved on the signed sheet {SIGNED_SHEET_RELATIVE}.",
    })
    for name, rows in tables.items():
        files[STANDARD_DIR / f"{name}.json"] = dump({
            "table": name, "language": "nemeth", "level": "math", "category": name,
            "verification": "verified", "notes": "Nemeth Code 2022; see each row's source.",
            "sources": [], "symbols": rows,
        })
    for lesson in lessons(tables):
        slug = _slug(lesson["title"])[:40]
        files[CONTENT_DIR / f"{lesson['order']:02d}_{slug}.json"] = dump(lesson)
    # The review sheet is no longer written: the signed copy is archived and
    # is the evidence.  A blank one can still be made with --review-sheet.
    return files


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the files on disk are stale")
    parser.add_argument("--review-sheet", action="store_true",
                        help="write a blank review sheet to review_for_iman for a new review")
    args = parser.parse_args(argv)
    if args.review_sheet:
        REVIEW_SHEET.parent.mkdir(parents=True, exist_ok=True)
        REVIEW_SHEET.write_text(review_sheet(symbol_rows()), encoding="utf-8")
        print(f"wrote {REVIEW_SHEET.relative_to(ROOT)}")
        return 0
    if not args.check:
        problems = check_examples_against_pdf()
        if problems:
            print("The rulebook does not match the braille in this script:")
            print("\n".join(f"  - {p}" for p in problems))
            return 1
    stale = []
    for path, text in outputs().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if args.check:
        if stale:
            print("stale:", *[str(p.relative_to(ROOT)) for p in stale], sep="\n  ")
            return 1
        print("the Nemeth course files are current")
        return 0
    print(f"wrote {len(outputs())} files; every example matched the rulebook")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
