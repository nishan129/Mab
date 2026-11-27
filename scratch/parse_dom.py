with open('scratch/rendered_dom.html', 'r', encoding='utf-8', errors='ignore') as f:
    dom = f.read()

import re

# Look for text strings inside the DOM
texts = re.findall(r'>([^<]+)<', dom)
clean_texts = [t.strip() for t in texts if t.strip() and not t.strip().startswith('var ') and not t.strip().startswith('function')]
print(f'Total visible text nodes in rendered DOM: {len(clean_texts)}')

with open('scratch/dom_texts.txt', 'w', encoding='utf-8') as out:
    for t in clean_texts:
        out.write(t + '\n')

print('First 100 text nodes:')
for t in clean_texts[:100]:
    print(' ', t)
