import re
import os

with open('scratch/bdg_unpacked/index.html', 'r', encoding='utf-8', errors='ignore') as f:
    html = f.read()

print('HTML length:', len(html))

title = re.search(r'<title>(.*?)</title>', html, re.I)
print('Title:', title.group(1) if title else None)

scripts = re.findall(r'<script\b([^>]*)>(.*?)</script>', html, re.DOTALL | re.I)
print(f'Total script tags: {len(scripts)}')
for i, (attrs, body) in enumerate(scripts):
    src_match = re.search(r'src=["\']([^"\']+)["\']', attrs)
    src = src_match.group(1) if src_match else None
    print(f'Script {i}: src={src}, body_len={len(body)}')
    if not src and len(body) > 0:
        print('  Snippet:', repr(body[:150]))

preloads = re.findall(r'<link\b[^>]*href=["\']([^"\']+)["\'][^>]*>', html, re.I)
print(f'Total links: {len(preloads)}')
for p in preloads:
    print('Link:', p)
