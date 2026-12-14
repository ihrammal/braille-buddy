# Accessibility

BrailleBuddy is designed to be used without a mouse and with a screen
reader, by a learner reading print Braille, a learner reading contracted
Braille, and a sighted helper sitting beside them. This document records what
the application does, what has been verified, and what has not.

## Status summary

| Area | State |
| --- | --- |
| Keyboard operation of every screen | Implemented, covered by tests |
| Accessible names and descriptions | Implemented, covered by tests |
| Visible status + dedicated Qt announcement event | Implemented, tested |
| RTL/LTR layout switching | Implemented, covered by tests |
| Text resize, high contrast, reduced motion | Implemented |
| Screen-reader validation with NVDA or JAWS | **Not yet done** |
| Verification with a braille display | **Not yet done** |

The last row matters. Everything below is what the code and the test suite can
show. It is not a substitute for a session with the actual assistive technology
the learner uses.

## Keyboard

Nothing needs a pointing device. The Screens list is a `QListWidget`: arrows
choose a screen and `Enter` opens it, with focus on the screen's first control.
`Escape` on any screen returns to the Screens list. `Tab` and `Shift+Tab` move
between controls in reading order; `Tab` always leaves a table. Settings is a
separate window with tabs and OK, Cancel and Apply; nothing is saved before OK
or Apply, and `Escape` cancels.

| Keys | Action |
| --- | --- |
| `Up` / `Down`, then `Enter`, in the Screens list | Choose a screen, then open it |
| `Escape` on a screen | Back to the Screens list |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Next / previous screen, from anywhere |
| `Alt+1` … `Alt+7` | Home, Lessons, Practice, Exams, Progress, Reference, Help |
| `Ctrl+L` | Continue with the next lesson |
| `Ctrl+PgDown` / `Ctrl+PgUp` | Next / previous lesson step |
| `Ctrl+H` / `Ctrl+R` | Hint / read the exercise aloud |
| `Ctrl+Shift+R` | Repeat the last message |
| `F1` | Open Help |
| `Ctrl+Shift+K` | Show the shortcut table in Help |
| `Alt+S` | Open the Settings window (`Ctrl+Tab` moves between its tabs) |
| `Ctrl+F12` | License and purchase |
| `Ctrl+Q` | Exit |
| `F10` or `Alt` | Focus the menu bar, then the arrow keys move through it |
| `Tab` / `Shift+Tab` | Next / previous control; lesson text and questions are Tab stops |
| `Enter` | Activate the focused button, open the selected lesson, check an answer |

The menu bar has four menus: Application, Go to, Lessons and Help. Every
shortcut above is also a menu item with its keys shown beside it.

Every shortcut is a convenience, never the only route. The same action is in the
menu bar, which is reachable with `Alt` alone. The shortcut list in Help is read
from `content/help/<language>.json` rather than hard-coded, so it cannot drift
from the interface.

## Braille input

The default six-key map is the common braille keyboard layout, where each finger
rests on a letter key and a chord of two, three or four keys is one cell:

| Dot | Key |
| --- | --- |
| 1 | `F` |
| 2 | `D` |
| 3 | `S` |
| 4 | `J` |
| 5 | `K` |
| 6 | `L` |

Four input modes are offered in Settings (`keyboard`, `six_key`, `numeric_row`,
`perkins`) and every key can be rebound, because the right keys depend on the
learner's hands and on the keyboard they already use. The separator between one
cell and the next is a space, Enter, or both, also per the learner's choice.

A learner may also answer with the print character the cell represents, where the
exercise allows it.

## Screen reader support

- **Names.** Every control has an accessible name. Labels that repeat the
  surrounding text are marked unlabelled deliberately rather than read twice.
- **Live region.** `app/accessibility/announcer.py` owns a visible status region and sends a polite
  `QAccessibleAnnouncementEvent` without moving focus.
  Every answer result, every screen change and every settings change is announced
  there, so a learner who is not watching the exercise still hears the outcome.
- **Focus moves into the screen.** By default, opening a screen puts focus on
  its first control (on Home, the Continue button), and the screen's name is
  announced. This is `focus_on_screen_change` in Settings.
- **Errors are spoken, not only shown.** A wrong answer names the cell that
  differs and what was expected.
- **Confirmation before losing work.** Leaving a lesson in progress asks first.
  This is `confirm_leave_lesson` and it can be turned off.

## Layout and reading direction

The interface language and the learning language are separate settings. Choosing
Arabic for the interface flips the whole window to right-to-left: the navigation
list moves to the right, menus and labels reorder, and the layout direction is
set on the window so new widgets inherit it.

Switching language is applied in one place. The menu bar does not retranslate
itself, so the window redoes the menu titles, the navigation list and every
screen explicitly, rather than leaving English labels inside an Arabic window.

Text that is set as a literal direction, such as a Braille Unicode pattern in
the Reference table, is left to render in its own direction rather than being
mirrored by the surrounding RTL layout.

## Presentation

| Setting | Range | Default |
| --- | --- | --- |
| `font_size` | 9–28 pt | 12 |
| `braille_font_size` | 10–40 | set by font size |
| `theme` | system, light, dark, high_contrast | system |
| `high_contrast` | on / off | off |
| `reduced_motion` | on / off | on |
| `show_dot_numbers` | on / off | off |

Reduced motion is on by default, because a learner reading a Braille cell does
not benefit from an animated transition and some people find motion actively
uncomfortable.

High contrast changes the palette and the focus highlight. It never relies on
colour alone: every verification state in the Reference screen is also written
in words, and the Braille cell always shows raised and unraised dots, not just a
colour difference.

The `system` theme follows the Windows high-contrast setting, so a learner who
has already configured the operating system does not have to configure the
application again.

## Braille cell rendering

A cell is drawn as two columns of three positions, numbered 1–3 on the left and
4–6 on the right, with a raised dot filled and an unraised dot empty. Numbers can
be shown alongside the positions, which helps a sighted helper and a learner
checking an answer. An empty cell is a space and is drawn as such rather than as
a missing cell.

## What has been verified with assistive technology

- **NVDA with a Braille Emotion display**: Iman tested BrailleBuddy 1.0.1 on
  13 and 14 December 2026. The screen reader reads everything, the layout is
  orderly, the language is clear and Help opens properly.

## What has not been verified

Be explicit about this rather than claiming compliance:

- No session has been run with **JAWS** or **Narrator**.
- The application presents cells in its own window; it does not drive a
  Braille display directly. The display shows what NVDA sends to it.
- **Right-to-left rendering of Braille patterns** inside Arabic text has not been
  checked with a sighted Arabic reader.
- The status-announcement setting enables or disables dedicated Qt announcement
  events. Visible messages and accessible names remain available. It is covered
  by tests; JAWS behaviour has not been checked.

## Manual test script

Run this on a real Windows machine with the assistive technology the learner
actually uses. Each step should be passable with the keyboard alone.

1. Start the application. Confirm the window title, and that the Screens list
   and the menu bar are announced with different names.
2. `Tab` through every control on the Home screen. Confirm each announces a name
   and a role, and that the focus highlight is visible against the background.
3. Activate Continue and each of the four More entries on Home by keyboard. Confirm each goes to the
   screen its name says.
4. Start a lesson. Answer one exercise correctly and one incorrectly. Confirm both
   outcomes are spoken, and that the wrong answer names what was expected.
5. Navigate away mid-lesson. Confirm the confirmation is announced and can be
   answered by keyboard.
6. Press `F1` from the middle of a lesson. Confirm Help opens and the topic list
   is announced.
7. Open the Help shortcut table. Confirm every listed shortcut works.
8. Switch the interface language to Arabic. Confirm the layout flips, that no
   English label remains in a menu, and that the same keys still work.
9. Resize text to its maximum and switch to high contrast. Confirm no text is
   clipped and that focus remains visible.
10. Export progress, restart the application, import it back. Confirm the
    announcement names what was restored.
11. Press `Ctrl+Q`. Confirm the goodbye dialog is readable, Cancel returns to the window,
    and Exit closes it. Disable goodbye messages and check direct exit.

Record what was heard, not just that a step was completed. If a screen reader
announces something unexpected, the wording in `content/help/` or the
announcement in the screen is what needs to change.

Welcome and goodbye dialogs use translated labels and keyboard-operable buttons.
The welcome dialog allows interface-language selection. Standard Qt buttons
use the bundled Arabic translation; navigation and status names retranslate too.
