"""Apply explicit signed decisions only when reviewed content still matches."""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
from prepare_exam_review import plans


def apply(root=ROOT, *, write=False, sheet='05-الشهادة-والاختبارات.txt',
          reviewer=None, review_date=None, confirmation_note=None):
    raw = (root/'review_for_iman'/sheet).read_bytes()
    text = raw.decode('utf-8-sig')
    metadata = {}
    items = []
    current = metadata
    for line in text.splitlines():
        key, sep, value = line.partition(':')
        if not sep:
            continue
        if key.strip() == 'المعرف':
            current = {}
            items.append(current)
        current[key.strip()] = value.strip()
    approved = [item for item in items if item.get('القرار') == 'موافق']
    if not approved:
        return []
    confirmed_in_chat = bool((not metadata.get('اسم المراجعة') and reviewer)
                             or (not metadata.get('تاريخ المراجعة') and review_date))
    if confirmed_in_chat and not str(confirmation_note or '').strip():
        raise ValueError('An explicit confirmation note is required for chat-supplied review attribution.')
    effective_reviewer = metadata.get('اسم المراجعة') or reviewer
    effective_date = metadata.get('تاريخ المراجعة') or review_date
    if not effective_reviewer or not effective_date:
        raise ValueError('Reviewer name and date are required for approval.')
    if confirmed_in_chat:
        date.fromisoformat(effective_date)
    live = {row['id']:row for row in plans(root)}
    policy_path = root/'assets/exam_policy.json'
    policy = json.loads(policy_path.read_text(encoding='utf-8'))
    applied = []
    for item in approved:
        item_id = item['المعرف']
        if item_id == 'certificate-design-20261023':
            digest = hashlib.sha256((root/'assets/signature-iman.png').read_bytes()).hexdigest()
            if item.get('البصمة') != digest:
                raise ValueError('Signature changed after review.')
            policy['signature_review_approved'] = True
            policy['signature_review_sha256'] = digest
        else:
            row = live.get(item_id)
            if not row or 'fingerprint' not in row or item.get('البصمة') != row['fingerprint']:
                raise ValueError('Course changed or unavailable after review: '+item_id)
            policy.setdefault('approved_courses',{})[f"{row['language']}/{row['category']}"] = row['fingerprint']
        applied.append(item_id)
    policy['reviewer'] = effective_reviewer
    policy['review_date'] = effective_date
    evidence = dict(sheet=sheet, sha256=hashlib.sha256(raw).hexdigest(),
        reviewer=effective_reviewer, date=effective_date,
        date_basis='Chat confirmation date; sheet date left blank' if confirmed_in_chat else 'Signed sheet',
        method='REVIEW_SHEET_PLUS_CHAT_CONFIRMATION' if confirmed_in_chat else 'SIGNED_REVIEW_SHEET',
        approved_items=applied, note=confirmation_note or '')
    records = policy.setdefault('review_evidence',[])
    if evidence not in records:
        records.append(evidence)
    if write:
        policy_path.write_text(json.dumps(policy,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return applied


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true',help='Write validated explicit approvals; default is dry run.')
    parser.add_argument('--sheet',default='05-الشهادة-والاختبارات.txt')
    parser.add_argument('--reviewer',help='Explicit chat-confirmed reviewer, only when absent from the sheet.')
    parser.add_argument('--review-date',help='ISO date of explicit chat confirmation, only when absent from the sheet.')
    parser.add_argument('--confirmation-note',help='Required provenance when chat supplies missing attribution.')
    args = parser.parse_args()
    print(json.dumps(dict(applied=apply(write=args.apply,sheet=args.sheet,reviewer=args.reviewer,
        review_date=args.review_date,confirmation_note=args.confirmation_note),written=args.apply),ensure_ascii=False))
