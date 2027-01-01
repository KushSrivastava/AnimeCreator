"""The timing of the film: which scene, how long, when each line and each sound comes. It writes edits/shots.json."""
import json
from pathlib import Path
import yaml
P = Path(__file__).resolve().parent
plan = yaml.safe_load((P / 'shots.yaml').read_text(encoding='utf-8'))['shots']
# number: file, seconds, when the line begins, transition, sounds (kind, second, gain)
T = {1: ('valley', 7, 2.4, 'cut', [('wind', 0.1, -7), ('bell', 5.6, -13)]),
     2: ('valley', 6, 0.8, 'cut', [*[('footstep', round(0.12 + 0.31 * i, 2), -5) for i in range(8)], ('whoosh', 2.75, -5), ('knock', 3.95, -3)]),
     3: ('indoors', 7, 3.0, 'fade', [('chime', 1.75, -12), ('whoosh', 2.2, -13), ('sparkle', 4.5, -12)]),
     4: ('indoors', 6, 0.4, 'cut', [('paper', 0.15, -4), ('sub_drop', 4.4, -14)]),
     5: ('valley', 8, 2.6, 'fade', [('wind', 0.1, -4), ('wind', 4.2, -5), *[('footstep', round(0.5 + 0.72 * i, 2), -13) for i in range(9)]]),
     6: ('mountain', 7, 5.0, 'cut', [('footstep', 0.35, -7), ('footstep', 0.95, -7), ('crash', 1.55, -2), ('rumble', 1.7, -6), ('whoosh', 2.0, -5), ('impact', 2.62, -4), ('heartbeat', 3.3, -6), ('heartbeat', 4.1, -6)]),
     7: ('mountain', 7, 3.0, 'fade', [('knock', 0.45, -2), ('knock', 0.72, -2), ('knock', 0.98, -2), ('door', 1.45, -3), ('wind', 0.1, -9)]),
     8: ('indoors', 9, 3.3, 'cut', [('footstep', 1.3, -10), ('knock', 2.9, -14), ('wind', 5.4, -11)]),
     9: ('summit', 8, 5.3, 'fade', [('wind', 0.1, -8), ('rumble', 1.4, -13), ('sub_drop', 3.42, -8), ('rumble', 4.1, -9), ('heartbeat', 6.9, -7)]),
     10: ('summit', 8, 5.65, 'cut', [('rumble', 0.4, -3), ('crash', 1.0, -8), ('impact', 2.2, -4), ('roar', 2.85, 0), ('wind', 3.0, -5)]),
     11: ('summit', 9, 6.1, 'cut', [*[('footstep', round(0.5 + 0.7 * i, 2), -9) for i in range(6)], ('rumble', 1.0, -15), ('heartbeat', 3.6, -7), ('heartbeat', 4.5, -7), ('chime', 5.6, -10)]),
     12: ('summit', 8, None, 'cut', [('riser', 0.9, -8), ('whoosh', 1.6, -6), ('sparkle', 2.2, -6), ('fire', 3.6, -4), *[('chime', round(3.75 + 0.42 * i, 2), -11) for i in range(7)]]),
     13: ('summit', 10, 5.1, 'cut', [('whoosh', 1.0, -2), ('whoosh', 2.4, -4), ('whoosh', 3.3, -6), ('roar', 2.9, -11), ('sparkle', 4.3, -9)]),
     14: ('summit', 9, 5.4, 'fade', [('paper', 0.5, -7), ('paper', 1.5, -10), ('rooster', 3.4, -16), ('bell', 7.0, -13)])}
shots = {}
for number, shot in enumerate(plan, 1):
    scene, seconds, at, how, sounds = T[number]
    shots[shot['id']] = {'template': f'scenes/{scene}.py', 'tier': 'B', 'seconds': float(seconds), 'params': {'scene': str(number)}, 'transition': how,
                         'lines': [{'id': shot['lines'][0]['id'], 'at': at}] if at is not None else [], 'sounds': [dict(kind=k, at=float(a), gain=float(g)) for k, a, g in sounds]}
(P / 'edits').mkdir(exist_ok=True)
(P / 'edits/shots.json').write_text(json.dumps({'shots': shots}, indent=1), encoding='utf-8')
