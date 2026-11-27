import re

with open('BDG Game', 'rb') as f:
    raw = f.read()

print(f'BDG Game raw size: {len(raw)} bytes')
text = raw.decode('utf-8', errors='ignore')

def search_patterns(patterns, title):
    print(f'\n=================== {title} ===================')
    for pat in patterns:
        matches = list(set(re.findall(pat, text, re.IGNORECASE)))
        print(f'Pattern: {pat} -> Found {len(matches)}')
        for m in sorted(matches)[:20]:
            print(f'  {m}')

# 1. API routes & endpoints
search_patterns([
    r'https?://[a-zA-Z0-9_\-\.]+\.[a-zA-Z]{2,6}[a-zA-Z0-9_\-\/\.\?=&%#]*',
    r'wss?://[a-zA-Z0-9_\-\.]+(?::[0-9]+)?[a-zA-Z0-9_\-\/\.\?=&%#]*',
    r'["\'](/api/[a-zA-Z0-9_\-\/]+)["\']',
    r'["\'](/bpi/[a-zA-Z0-9_\-\/]+)["\']'
], 'API & URLs')

# 2. Storage keys and headers
search_patterns([
    r'["\']([a-zA-Z0-9_\-]*token[a-zA-Z0-9_\-]*)["\']',
    r'["\']([a-zA-Z0-9_\-]*auth[a-zA-Z0-9_\-]*)["\']'
], 'Storage & Auth')

# 3. Environment & config variables
search_patterns([
    r'VITE_[a-zA-Z0-9_]+',
    r'BASE_[a-zA-Z0-9_]+'
], 'Env & Config')
