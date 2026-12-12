"""Practise every already-taught science symbol using its verified UEB row."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.standards.registry import StandardRegistry


def main():
    standard = StandardRegistry(ROOT/'standards').standard_for('en')
    for path in sorted((ROOT/'content/en/science').glob('*.json')):
        data = json.loads(path.read_text(encoding='utf-8'))
        for number, symbol in enumerate(data['symbols'], 1):
            entry = standard.find(symbol, table='science')
            if entry is None or entry.verification != 'verified':
                raise ValueError('Missing verified science reference: '+symbol)
            exercise_id = f"{data['id']}-reference-{number}"
            if any(e['id'] == exercise_id for e in data['exercises']):
                continue
            data['exercises'].append(dict(id=exercise_id,type='write',symbol=symbol,
                question=f'Write the complete Braille transcription of {symbol}.',
                solution=entry.cells,reference_entry_id=entry.entry_id))
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Added complete-reference practice for the 25 science symbols already taught.')


if __name__ == '__main__':
    main()
