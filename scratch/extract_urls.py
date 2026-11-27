import re

with open('BDG Game', 'rb') as f:
    text = f.read().decode('utf-8', errors='ignore')

urls = set(re.findall(r'https?://[a-zA-Z0-9_\-\.]+\.[a-zA-Z]{2,6}[a-zA-Z0-9_\-\/\.\?=&%#]*', text))
print(f'Total URLs: {len(urls)}')

domains = set()
for u in sorted(urls):
    m = re.match(r'https?://([^/]+)', u)
    if m:
        domains.add(m.group(1))

print('Distinct domains:', domains)
print('\nNon-bdgin9 and non-w3 URLs:')
for u in sorted(urls):
    if 'w3.org' not in u and 'bdgin9.com' not in u:
        print(' ', u)
