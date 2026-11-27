import re
from html.parser import HTMLParser

with open('scratch/rendered_dom.html', 'r', encoding='utf-8', errors='ignore') as f:
    dom = f.read()

# Find all class names used in the DOM
classes = set(re.findall(r'class="([^"]+)"', dom))
split_classes = set()
for c in classes:
    for sc in c.split():
        split_classes.add(sc)

print(f'Total distinct classes in DOM: {len(split_classes)}')

# Let's inspect sections: headers, banners, categories, games, bottom bar, popups
for term in ['header', 'banner', 'category', 'nav', 'tab', 'game', 'rank', 'dialog', 'popup', 'wallet', 'user', 'kefu', 'profit']:
    matches = [c for c in split_classes if term in c.lower()]
    print(f'Matches for "{term}": {matches}')
