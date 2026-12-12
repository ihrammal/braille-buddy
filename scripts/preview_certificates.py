"""Create clearly marked samples, never learner-issued certificates."""
import base64
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from app.progress.certificates import certificate_html, render_pdf


def main():
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([])
    policy=json.loads((ROOT/'assets/exam_policy.json').read_text(encoding='utf-8'))
    signature=base64.b64encode((ROOT/'assets/signature-iman.png').read_bytes()).decode('ascii')
    out=ROOT/'artifacts/certificate-previews'
    out.mkdir(parents=True,exist_ok=True)
    for language,correct,classification in (('en',19,'excellent'),('ar',18,'excellent'),('en',17,'pass')):
        snapshot=dict(id='PREVIEW-NOT-ISSUED',exam_id='preview',learner_name='اسم المتعلم' if language=='ar' else 'Learner Name',
            language=language,category='grade1',course_fingerprint='preview',course_version=policy['course_version'],
            issuer_name=policy['issuer_name'],issuer_title=policy['issuer_title'],correct=correct,total=20,
            issued_at='2026-10-23',classification=classification,signature_type='image',signature_png_base64=signature)
        name=f'certificate-{language}-{classification}'
        render_pdf(snapshot,out/(name+'.pdf'),preview=True)
        (out/(name+'.html')).write_text(certificate_html(snapshot,preview=True),encoding='utf-8')
        print(out/(name+'.pdf'))


if __name__=='__main__':
    main()
