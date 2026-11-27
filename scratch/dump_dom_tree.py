import re
import xml.dom.minidom

with open('scratch/rendered_dom.html', 'r', encoding='utf-8', errors='ignore') as f:
    dom = f.read()

# Let's clean up comments and dump a structured text representation
# Replace tags with indentation
indent = 0
out_lines = []

# Simple tokenizing of tags and text
tokens = re.findall(r'(<!--.*?-->|<[^>]+>|[^<]+)', dom)

for t in tokens:
    t = t.strip()
    if not t:
        continue
    if t.startswith('<!--'):
        out_lines.append('  ' * indent + t)
    elif t.startswith('</'):
        indent = max(0, indent - 1)
        # out_lines.append('  ' * indent + t)
    elif t.startswith('<') and t.endswith('/>'):
        out_lines.append('  ' * indent + t)
    elif t.startswith('<'):
        # Opening tag
        tag_match = re.match(r'<([a-zA-Z0-9]+)(\s+[^>]*)?>', t)
        if tag_match:
            tag_name = tag_match.group(1)
            attrs = tag_match.group(2) or ''
            # extract class and id
            cls = re.search(r'class="([^"]+)"', attrs)
            c_str = f'.{cls.group(1)}' if cls else ''
            src = re.search(r'src="([^"]+)"', attrs)
            s_str = f' src="{src.group(1)}"' if src else ''
            out_lines.append('  ' * indent + f'<{tag_name}{c_str}{s_str}>')
            if tag_name not in ['img', 'input', 'hr', 'br', 'use']:
                indent += 1
    else:
        out_lines.append('  ' * indent + f'"{t}"')

with open('scratch/dom_tree.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(out_lines))

print(f'Wrote dom_tree.txt, lines: {len(out_lines)}')
