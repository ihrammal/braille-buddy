"""Replace obsolete draft answers using existing exact approved references."""
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from app.standards.review_decisions import ReviewLog


def build(root=ROOT):
    log=ReviewLog.load(root/'source_material/review/review_records.json')
    for category,filename,lesson_id,title,ids in (
        ('math','02_relations.json','ar-math-02','علاقات المقارنة والأقواس',
         [f'math-technical-001-{n:03}' for n in range(14,21)]),
        ('science','01_units.json','ar-sci-01','وحدات القياس من المرجع المعتمد',
         [f'arabic-word-reference-science-{n:03}' for n in (2,3,5,9,12,16)]),
    ):
        # Resolve the established lesson by ID, preserving its path/progress key.
        paths=list((root/f'content/ar/{category}').glob('*.json'))
        path=next(p for p in paths if json.loads(p.read_text(encoding='utf-8'))['id']==lesson_id)
        rows={r['id']:r for r in json.loads((root/f'standards/arabic_2002/{category}.json').read_text(encoding='utf-8'))['symbols']}
        sections=[]; exercises=[]
        for n,entry_id in enumerate(ids,1):
            row=rows[entry_id];record=log.latest(entry_id)
            reviewed = None
            if record:
                value=record.reviewed_value
                reviewed=(json.JSONDecoder().raw_decode(value.removeprefix('cells '))[0]
                          if value.startswith('cells ') else json.loads(value))
            if not record or record.decision!='APPROVE' or reviewed!=row['cells']:
                raise ValueError('Missing exact approval: '+entry_id)
            dots=' ثم '.join('-'.join(map(str,c)) for c in row['cells'])
            sections.append(dict(kind='explanation',title=row['name'],body=f"{row['name']}: {dots}. اقرأ الخلايا من اليسار إلى اليمين. المصدر: {record.source_location.replace('PDF','الملف')}"))
            exercises.append(dict(id=f'{lesson_id}-reviewed-{n}',type='write',symbol=row['symbol'],solution=row['cells'],
                reference_entry_id=entry_id,question=f"اكتب جميع خلايا الرمز: {row['name']}.",
                audio_text=f"اكتب جميع خلايا الرمز: {row['name']}.",explanation=f"{row['name']}: {dots}."))
        old=json.loads(path.read_text(encoding='utf-8'))
        old.update(title=title,objective='تمييز الرموز المعتمدة وكتابة خلاياها كاملة.',
            introduction='نتعلم الرموز كما وردت في المرجع المعتمد. يقتصر التدريب هنا على الرمز المعروض، ولا نفترض قواعد لتركيب تعبيرات جديدة.',
            curriculum_class='draft_mapping_dependent',release_class='development',
            symbols=[rows[i]['symbol'] for i in ids],sections=sections,examples=[],exercises=exercises,
            prerequisites=['ar-math-01' if category=='math' else 'ar-g1-06'])
        old.pop('required_mappings',None)
        path.write_text(json.dumps(old,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    build()
    print('Updated two introductory lessons from exact approved source entries.')
