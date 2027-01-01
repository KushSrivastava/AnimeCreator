import json
from pathlib import Path
P = Path(r'C:\Users\ASUS\AnimeCreator\projects\ember-post')
read = json.loads((P / 'read.json').read_text(encoding='utf-8'))
panels = [p['id'] for p in sorted(read['panels'], key=lambda p: p['order'])]
text = {t['panel']: t['id'] for t in read['texts']}
N = 'narrator'
# speaker, line, feeling, mood, bed, place, time, function, action
S = [(N, 'The winter I was seventeen, the sun forgot our valley.', 'sad', 'sad', 'wind', 'valley', 'night', 'Where we are, and what is wrong.', 'The view comes down from a dark summit to small lit windows.'),
     ('ida', "Late, late, I'm so late!", 'surprised', 'funny', 'wind', 'valley', 'day', 'Who she is.', 'Ida runs, slides, and catches herself on a post.'),
     ('ida', 'Why is this one warm?', 'surprised', 'eerie', 'room', 'post house', 'day', 'The strange thing.', 'She reaches for the parcel, pulls her hand back, and touches it again.'),
     ('ida', "To whoever keeps the mountain. That's not an address.", 'teasing', 'eerie', 'room', 'post house', 'day', 'The task.', 'She reads the label and looks up at the mountain.'),
     (N, 'Nobody had carried mail up there for forty years.', 'neutral', 'tense', 'wind', 'pass', 'night', 'How far and how lonely it is.', 'She climbs, very small under the cliffs.'),
     ('ida', 'Not today!', 'shout', 'action', 'wind', 'pass', 'night', 'The price.', 'The ledge breaks; she holds on with one hand and pulls herself up.'),
     ('oskar', "You're forty years late, girl.", 'teasing', 'funny', 'wind', 'summit house', 'night', 'The keeper.', 'The door opens and lamp light falls on the snow.'),
     ('oskar', "That fire isn't mine. It belongs to the one outside.", 'sad', 'sad', 'room', 'summit house inside', 'night', 'The turn: it is not for him.', 'He sits down and points outside.'),
     ('ida', 'That hill just looked at me.', 'whisper', 'eerie', 'wind', 'summit', 'night', 'The one outside.', 'One of the hills opens an eye.'),
     ('oskar', "Stand still. It's only cold.", 'whisper', 'action', 'wind', 'summit', 'night', 'How large it is.', 'It rises out of the snow and roars.'),
     ('ida', 'Special delivery. Please sign here.', 'afraid', 'tense', 'wind', 'summit', 'night', 'Courage, and her job.', 'She walks up to it and holds the parcel out.'),
     None,
     (N, 'The mountain had not been dark. It had been waiting.', 'neutral', 'happy', 'rain', 'summit', 'dawn', 'What it meant.', 'It flies, the snow turns to rain, and the sky becomes orange.'),
     ('ida', 'Delivered.', 'happy', 'happy', 'forest', 'summit', 'dawn', 'Done.', 'She ticks her book, looks up and smiles.')]
silent = dict(mood='happy', bed='fire', place='summit', time='night', function='The turning point.', action='It breathes the ember in, and its coals light up one after another.')
people = [dict(id='narrator', name='Ida, many years later', look='only heard', role='tells the story', age='adult', gender='female'),
          dict(id='ida', name='Ida Marrow', look='copper hair, teal cap, mustard coat, plum scarf, brown satchel', role='mail carrier', age='young', gender='female', speech_style='quick and dry'),
          dict(id='oskar', name='Oskar Venn', look='white beard, moss-green coat', role='keeper of the summit house', age='old', gender='male', speech_style='few words')]
def part(numbers, so_far):
    texts, notes = [], []
    for n in numbers:
        id, s = panels[n], S[n]
        if s:
            texts.append(dict(id=text[id], kind='narration' if s[0] == N else 'speech', speaker=s[0], english=s[1], emotion=s[2]))
            notes.append(dict(id=id, mood=s[3], bed=s[4], place=s[5], time=s[6], function=s[7], action=s[8], camera='hold', key=n in (9,)))
        else:
            notes.append(dict(id=id, camera='hold', key=True, **silent))
    return dict(cast=people, glossary=[], texts=texts, panels=notes, so_far=so_far)
(P / 'ask/story-1.answer.json').write_text(json.dumps(part(range(8), 'Ida brings a warm parcel to the summit.'), indent=1), encoding='utf-8')
(P / 'ask/story-2.answer.json').write_text(json.dumps(part(range(8, 14), 'The Hearthback has its fire again.'), indent=1), encoding='utf-8')
j = json.loads((P / 'project.json').read_text(encoding='utf-8'))
j.update(narrator='bf_emma', voices={'ida': 'af_bella', 'oskar': 'bm_lewis'})
(P / 'project.json').write_text(json.dumps(j, indent=1), encoding='utf-8')
