"""Printable PDFs and accessible HTML from an immutable certificate snapshot."""
from __future__ import annotations

import base64
from html import escape
import os
from pathlib import Path
import tempfile


LEVELS = {
    'en': {'foundational':'Braille Foundations','grade1':'Grade 1 Braille','grade2':'Grade 2 Braille',
           'math':'Mathematics Braille','science':'Science Braille'},
    'ar': {'foundational':'أساسيات برايل','grade1':'برايل — الدرجة الأولى','grade2':'برايل — الدرجة الثانية',
           'math':'برايل الرياضيات','science':'برايل العلوم'},
    'nemeth': {'math':'Nemeth Braille Code for Mathematics'},
}
#: The track shown after the level.  Nemeth certificates are issued in English,
#: the language its lessons are written in.
TRACK_NAMES = {'en': 'English', 'ar': 'العربية', 'nemeth': 'Nemeth Code 2022'}


def certificate_html(snapshot, *, preview=False):
    ar = snapshot['language'] == 'ar'
    e = lambda key: escape(str(snapshot.get(key,'')))
    level = escape(LEVELS.get(snapshot['language'], LEVELS['en']).get(snapshot['category'], LEVELS['en'].get(snapshot['category'], '')))
    score = snapshot['correct'] * 100 / snapshot['total']
    excellent = snapshot.get('classification') == 'excellent'
    classification = ('ممتاز' if ar else 'Excellent') if excellent else ('ناجح' if ar else 'Passed')
    image = snapshot.get('signature_png_base64','')
    # The bytes are a frozen issuance-time asset, so changing the installed
    # signature later cannot alter a previously issued certificate.
    signature = (f'<p align="center" style="margin:8px"><img src="data:image/png;base64,{image}" width="300" height="100" alt="{e("issuer_name")}"></p>' if image else '')
    draft = '<p style="color:#a33; font-size:14pt">'+('نموذج للمراجعة — غير صالح للإصدار' if ar else 'PREVIEW — NOT ISSUED')+'</p>' if preview else ''
    title = 'شهادة إتمام' if ar else 'Certificate of Completion'
    subtitle = 'دورة برايل بَدي' if ar else 'BRAILLEBUDDY LEARNING PROGRAMME'
    statement = 'تُمنح هذه الشهادة إلى' if ar else 'This certificate is awarded to'
    completed = 'لإتمام جميع دروس الدورة واجتياز اختبارها النهائي' if ar else 'for completing all required course lessons and passing the final assessment'
    version = 'نسخة الدورة' if ar else 'Course version'
    date = 'تاريخ الإصدار' if ar else 'Issued'
    serial = 'رقم الشهادة' if ar else 'Certificate ID'
    footer = 'شهادة إتمام دورة داخل التطبيق' if ar else 'In-app course completion'
    name_size = 30 if len(snapshot['learner_name']) < 40 else 23 if len(snapshot['learner_name']) < 70 else 18
    return f'''<!doctype html><html lang="{'ar' if ar else 'en'}" dir="{'rtl' if ar else 'ltr'}"><head>
<meta charset="utf-8"><title>{title} — {e('learner_name')}</title></head>
<body style="font-family:Arial,sans-serif; color:#152b43; background:#fff; text-align:center; margin:0;">
<table width="100%" cellspacing="0" cellpadding="20" style="border:3px solid #183e56"><tr><td align="center">
<p style="font-size:11pt; color:#277b7a{'' if ar else '; letter-spacing:2px'}">{subtitle}</p>
<h1 style="font-size:32pt; font-weight:normal; margin:14px">{title}</h1>{draft}
<p style="font-size:12pt">{statement}</p>
<h2 style="font-size:{name_size}pt; color:#176a70; margin:14px">{e('learner_name')}</h2>
<p style="font-size:12pt">{completed}</p>
<h3 style="font-size:20pt; margin:12px">{level} — {TRACK_NAMES.get(snapshot['language'], 'English')}</h3>
<p style="font-size:17pt; color:#176a70">{classification} · {score:.1f}%</p>
<p style="font-size:11pt">{date}: {e('issued_at')[:10]} · {version}: {e('course_version')}</p>
{signature}<p style="font-size:15pt; margin:4px">{e('issuer_name')}</p>
<p style="font-size:10pt">{e('issuer_title')}</p>
<p style="font-size:8pt; color:#586777">{serial}: {e('id')}<br>{footer}</p>
</td></tr></table></body></html>'''


def export_certificate(service, certificate_id, destination):
    """Export an existing issued record, never a caller-supplied score/name."""
    snapshot = service.certificate(certificate_id)
    path = Path(destination)
    if path.suffix.lower() == '.html':
        _atomic_html(path, certificate_html(snapshot))
    elif path.suffix.lower() == '.pdf':
        render_pdf(snapshot, path)
    else:
        raise ValueError('Choose PDF or HTML')


def _atomic_html(path, text):
    fd, temporary = tempfile.mkstemp(prefix='.certificate-', suffix='.html', dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            out.write(text)
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def render_pdf(snapshot, destination, *, preview=False):
    from PySide6.QtCore import QMarginsF, QRectF, QUrl, QByteArray
    from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen, QTextDocument
    # Qt's offscreen plugin may not discover Windows fonts automatically. Load
    # the installed system font for embedding; do not redistribute font files.
    if 'Arial' not in QFontDatabase.families():
        font_root=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
        for filename in ('arial.ttf','arialbd.ttf'):
            font_path=font_root/filename
            if font_path.is_file():
                QFontDatabase.addApplicationFont(str(font_path))
    if not QFontDatabase.families():
        raise OSError('No readable font is available for certificate export')
    path = Path(destination)
    fd, temporary = tempfile.mkstemp(prefix='.certificate-',suffix='.pdf',dir=path.parent)
    os.close(fd)
    try:
        writer = QPdfWriter(temporary)
        writer.setTitle(('شهادة إتمام — ' if snapshot['language']=='ar' else 'Certificate of Completion — ')+snapshot['learner_name'])
        writer.setCreator('BrailleBuddy')
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageOrientation(QPageLayout.Orientation.Landscape)
        writer.setPageMargins(QMarginsF(14,14,14,14))
        writer.setResolution(144)
        document = QTextDocument()
        document.documentLayout().setPaintDevice(writer)
        document.setDefaultFont(QFont('Arial',12))
        document.setDocumentMargin(0)
        image = snapshot.get('signature_png_base64','')
        if image:
            url = QUrl('certificate-signature')
            document.addResource(QTextDocument.ResourceType.ImageResource, url,
                QImage.fromData(QByteArray(base64.b64decode(image))))
        html = certificate_html(snapshot,preview=preview)
        html = html.replace('border:3px solid #183e56','border:0')
        if image:
            html = html.replace('data:image/png;base64,'+image,'certificate-signature')
        document.setHtml(html)
        padding=24
        document.setTextWidth(writer.width()-2*padding)
        painter = QPainter(writer)
        if not painter.isActive():
            raise OSError('Could not create certificate PDF')
        try:
            painter.setPen(QPen(QColor('#183e56'),2))
            painter.drawRect(QRectF(1,1,writer.width()-2,writer.height()-2))
            painter.setPen(QPen(QColor('#b9ccce'),1))
            painter.drawRect(QRectF(9,9,writer.width()-18,writer.height()-18))
            scale = min(1.0, (writer.height()-2*padding)/document.size().height())
            painter.scale(scale,scale)
            painter.translate((writer.width()/scale-document.size().width())/2,
                              (writer.height()/scale-document.size().height())/2)
            document.drawContents(painter,QRectF(0,0,document.size().width(),document.size().height()))
        finally:
            painter.end()
        del writer
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
