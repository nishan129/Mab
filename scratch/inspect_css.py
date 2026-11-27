import os
import glob
import re

css_files = glob.glob('scratch/bdg_unpacked/*.css')
print(f'Found {len(css_files)} CSS files')

all_classes = set()
urls_in_css = set()

for cf in css_files:
    with open(cf, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    # find classes
    classes = re.findall(r'\.([a-zA-Z0-9_-]+)', content)
    all_classes.update(classes)
    # find urls
    urls = re.findall(r'url\((["\']?[^)"\']+["\']?)\)', content)
    urls_in_css.update(urls)

print(f'Total distinct CSS classes: {len(all_classes)}')
print(f'Total background URLs: {len(urls_in_css)}')

# Look for specific components in classes
for prefix in ['home', 'login', 'register', 'wallet', 'recharge', 'withdraw', 'vip', 'game', 'lottery', 'wingo', 'k3', '5d', 'trx', 'activity', 'promo', 'customer', 'service', 'setting', 'notify', 'record', 'bet']:
    matched = [c for c in all_classes if prefix in c.lower()]
    print(f'CSS classes matching "{prefix}": {len(matched)}')
    if matched:
        print('  Sample:', matched[:10])

with open('scratch/all_css_classes.txt', 'w', encoding='utf-8') as out:
    for c in sorted(all_classes):
        out.write(c + '\n')

with open('scratch/css_urls.txt', 'w', encoding='utf-8') as out:
    for u in sorted(urls_in_css):
        out.write(u + '\n')
