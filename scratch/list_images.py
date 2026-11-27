import email
from email import policy
from urllib.parse import urlparse

with open('BDG Game', 'rb') as f:
    msg = email.message_from_binary_file(f, policy=policy.default)

parts = list(msg.iter_parts())

images = []
for p in parts:
    ct = p.get_content_type()
    loc = p.get('content-location', '')
    if 'image' in ct:
        images.append((ct, loc, len(p.get_payload(decode=True))))

print(f'Total images: {len(images)}')
for ct, loc, sz in images:
    print(f'{sz:>7} bytes | {loc}')
