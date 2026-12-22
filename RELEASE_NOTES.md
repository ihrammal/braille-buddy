# BrailleBuddy 1.0.2 — maintenance and update improvements, 22 December 2026

- Automatic updates now stay on stable releases (no pre-releases), support
  4-part bug-fix version numbers, and download the installer in-app with
  SHA-256 verification before launching it.
- Fixed missing `BrailleBuddyError` imports, missing `_LOG` in exercises, and
  stale `__all__` exports.

## العربية — الإصدار 1.0.2

- تقتصر التحديثات التلقائية الآن على الإصدارات المستقرة، وتدعم أرقام إصدارات
  إصلاح الأخطاء المكوّنة من أربعة أجزاء، وتنزّل برنامج التثبيت داخل التطبيق مع
  التحقق من بصمة SHA-256 قبل تشغيله.
- إصلاح استيرادات مفقودة (`BrailleBuddyError` و`_LOG`) وقوائم `__all__` غير
  المحدّثة.

---

# BrailleBuddy 1.0.1 — first public release, 13 December 2026

- Home screen in three steps: learning language, then a Categories list that
  says how much of each category is done, then the Lessons list of that
  category only. Enter moves to the lessons; Backspace or Escape goes back.
  Each lesson says its status in its name.
- Settings: every control is named for screen readers (check boxes no longer
  read only "On"), numbers use spin boxes, theme values are translated, the
  lesson category is a real list, and settings that had no effect are hidden.
- Help: a contents list beside the topic text, new topics "Finding a category
  and a lesson" and "About and contact", and shortcuts grouped under headings.
- Help menu: Accessibility guide, Report a problem by email, License and
  activation (Ctrl+F12) and About, which now has working links.
- Saved choices (language, category) are read back correctly after a restart.

- Nemeth Code 2022 track for mathematics: 12 lessons, 120 rows copied from the
  BANA rulebook with page citations, all verified by the instructor on 13 December
  2026. The lessons are in English; with the Arabic interface each explanation is
  followed by an Arabic explanation. The course has its own final exam and
  certificate under the same rules as the other courses (80% to pass, all
  lessons finished first).
- Screen-reader fixes: lesson text and questions are now Tab stops and read on
  each step, Enter presses the focused button, reading steps show Next instead of
  Finish, the Lessons screen no longer jumps back to Home, Ctrl+Tab and
  Ctrl+Shift+Tab move between screens.
- Menu bar reorganised into Application, Go to, Lessons and Help; Help and the
  shortcut table list every shortcut in both languages.
- Arabic interface wording reviewed: one name for برايل, number-safe counts,
  standard tanween, vowelled passives and consistent terms.

# Version 1.0.1 — development preview, 14 October 2026

- Complete Windows installer with English and Arabic setup, bundled runtime,
  lessons, standards, help, shortcuts and uninstall support.
- Background update check on startup, after the welcome message, with English
  and Arabic prompts. Offline use continues without an error dialog.
- Includes the reviewed Arabic letters and diacritics and verified UEB alphabet.
- Welcome and goodbye dialogs, language switching, Arabic right-to-left layout,
  keyboard navigation, accessible control names and presentation settings retained.
- Curriculum remains a development preview. Unreviewed material stays gated.
  Tested with NVDA and a Braille Emotion display (13 and 14 December 2026).
  JAWS has not been tested.

## العربية — الإصدار 1.0.1

- برنامج تثبيت كامل لويندوز بواجهتي تثبيت عربية وإنجليزية، يشمل جميع الملفات
  اللازمة لتشغيل التطبيق دون تثبيت بايثون.
- فحص التحديثات في الخلفية عند بدء التشغيل بعد رسالة الترحيب، مع إشعار مترجم.
  يستمر البرنامج في العمل عند عدم الاتصال بالإنترنت.
- يشمل الحروف العربية وعلامات التشكيل التي راجعها إيمان والحروف الإنجليزية الموثّقة.
- يحتفظ بالتنقل بلوحة المفاتيح، والأسماء الميسّرة للأدوات، واتجاه الواجهة العربية
  من اليمين إلى اليسار، ورسائل الترحيب والوداع.
- هذه نسخة تطويرية تجريبية. تبقى المواد غير المراجعة محجوبة، وقد اختُبر البرنامج
  مع NVDA وجهاز عرض برايل Braille Emotion في 13 و14 ديسمبر 2026، ولم يُختبر مع JAWS.

# Reviewed alphabet update — 13 October 2026

- Added three Arabic lessons for additional letters, short vowels and other diacritics.
- Enabled all four English alphabet groups under verified mapping policy.
- Updated curriculum roadmaps and ensured every reviewed Arabic symbol has a learning exercise.
- Fixed standalone diacritic grading and announced mark names in writing prompts.
- Navigation skips blocked lessons to reach the next available lesson.

- All 26 English alphabet mappings verified against UEB Rules 2024 after Iman's approval.
- All 45 approved Arabic letters and diacritics installed for development lessons.
- Six Arabic Grade 1 lessons now usable; old dot explanations and reversed numbering corrected.
- Unreviewed Arabic numbers, punctuation, contractions, maths and science remain gated.
- Arabic publication metadata remains incomplete; its reviewed mappings retain provisional labels.

# BrailleBuddy 1.0.0 - development preview

## English
- Arabic and English interface, keyboard navigation and visible status.
- Welcome dialog with interface-language selection and optional goodbye dialog.
- Saved preferences for welcome/goodbye and screen-reader status announcements.
- Fixed dedicated Qt announcement events and Arabic accessible labels.
- Active lessons are protected when closing the window.
- Foundational lessons, progress tracking and a limited verified UEB a-e lesson.

This is a development preview. Arabic 2002 and technical math/science mappings
still require source review and are blocked from official instruction. It is not
a complete or certified Braille course. Manual screen-reader testing is pending.

## العربية
- واجهة عربية وإنجليزية، وتنقّل بلوحة المفاتيح، ورسائل حالة مرئية.
- رسالة ترحيب لاختيار لغة الواجهة، ورسالة وداع اختيارية.
- حفظ تفضيلات الرسائل والإعلان عن تحديثات الحالة لقارئات الشاشة.
- إصلاح أحداث الإعلان في Qt وترجمة الأسماء التي تقرؤها قارئات الشاشة.
- حماية الدرس الجاري عند إغلاق النافذة.
- دروس تأسيسية، وتتبع للتقدّم، ودرس محدود للحروف الإنجليزية a-e الموثّقة.

هذه نسخة تطويرية تجريبية. ما زالت رموز برايل العربي 2002 ورموز الرياضيات
والعلوم بحاجة إلى مراجعة المصادر، وليست متاحة للتعليم الرسمي. ليست هذه
دورة برايل مكتملة أو معتمدة، وما زال الاختبار الفعلي مع قارئات الشاشة مطلوبًا.
