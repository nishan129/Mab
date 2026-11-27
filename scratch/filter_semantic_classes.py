import os
import glob
import re

css_files = glob.glob('scratch/bdg_unpacked/*.css')

semantic_classes = {}

for cf in css_files:
    base = os.path.basename(cf)
    with open(cf, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()
    # find all class names
    classes = re.findall(r'\.([a-zA-Z][a-zA-Z0-9_\-]*)', text)
    filtered = set()
    for c in classes:
        # ignore pure rems, vant builtins, swiper builtins
        if re.match(r'^\d', c) or 'rem' in c.lower() or c.startswith('van-') or c.startswith('swiper-'):
            continue
        filtered.add(c)
    if filtered:
        semantic_classes[base] = sorted(filtered)

for base, scls in sorted(semantic_classes.items()):
    print(f'=== {base} ({len(scls)} classes) ===')
    print(' ', scls[:30])
    if len(scls) > 30:
        print(' ', scls[30:60])
