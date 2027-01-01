"""The 14 stills become comic pages with their lines, so that the film goes through the same steps as any comic."""
import json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
board, out = Path(sys.argv[1]), Path(r'C:\Users\ASUS\AnimeCreator\projects\ember-post\storyboard')
out.mkdir(exist_ok=True)
FONT = ImageFont.truetype(r'C:\Windows\Fonts\comicbd.ttf', 46)
# number: (kind, text with line breaks, middle of the lettering on the 1600 x 900 picture)
SAY = {1: ('box', 'The winter I was seventeen,\nthe sun forgot our valley.', (470, 110)), 2: ('balloon', "Late, late,\nI'm so late!", (1230, 330)), 3: ('balloon', 'Why is this\none warm?', (1330, 180)),
       4: ('balloon', "To whoever keeps\nthe mountain.\nThat's not an address.", (320, 660)), 5: ('box', 'Nobody had carried mail\nup there for forty years.', (1150, 760)), 6: ('balloon', 'Not today!', (1260, 330)),
       7: ('balloon', "You're forty years\nlate, girl.", (300, 640)), 8: ('balloon', "That fire isn't mine.\nIt belongs to the one\noutside.", (1250, 130)), 9: ('balloon', 'That hill just\nlooked at me.', (300, 720)),
       10: ('balloon', "Stand still.\nIt's only cold.", (300, 260)), 11: ('balloon', 'Special delivery.\nPlease sign here.', (330, 330)), 13: ('box', 'The mountain had not been dark.\nIt had been waiting.', (800, 140)), 14: ('balloon', 'Delivered.', (1180, 620))}
for path in sorted(board.glob('*.png')):
    n = int(path.stem.split('_')[0])
    art = Image.open(path).convert('RGB'); d = ImageDraw.Draw(art)
    if n in SAY:
        kind, text, (x, y) = SAY[n]
        a, b, c, e = d.multiline_textbbox((x, y), text, font=FONT, anchor='mm', align='center', spacing=10)
        if kind == 'box':
            d.rectangle((a - 34, b - 26, c + 34, e + 26), fill='#fbf3dc', outline='#181418', width=5)
        else:
            w, h = (c - a) * 0.72 + 30, (e - b) * 0.80 + 34
            d.ellipse((x - w, y - h, x + w, y + h), fill='#ffffff', outline='#181418', width=5)
        d.multiline_text((x, y), text, font=FONT, fill='#181418', anchor='mm', align='center', spacing=10)
    page = Image.new('RGB', (1760, 1060), 'white')
    ImageDraw.Draw(page).rectangle((74, 74, 1685, 985), fill='#181418')
    page.paste(art, (80, 80)); page.save(out / f'page-{n:02}.png')
Path(r'C:\Users\ASUS\AnimeCreator\projects\ember-post\project.json').write_text(json.dumps({'source': str(out)}), encoding='utf-8')
