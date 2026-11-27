import os
import glob
import re

css_files = glob.glob('scratch/bdg_unpacked/*.css')

for cf in sorted(css_files):
    size = os.path.getsize(cf)
    base = os.path.basename(cf)
    with open(cf, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()
    # Find all top-level selectors
    selectors = [s.strip() for s in re.findall(r'([^{]+)\{', text)]
    classes = set()
    for s in selectors:
        for m in re.findall(r'\.([a-zA-Z0-9_-]+)', s):
            classes.add(m)
    print(f'=== {base} (size: {size} bytes, classes: {len(classes)}) ===')
    # print up to 10 meaningful classes
    meaningful = [c for c in classes if not c.startswith('van-') and not c.startswith('swiper')]
    print('  Meaningful classes:', sorted(meaningful)[:15])
