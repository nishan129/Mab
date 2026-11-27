import re

with open('scratch/bdg_unpacked/index.html', 'r', encoding='utf-8', errors='ignore') as f:
    html = f.read()

symbols = re.findall(r'<symbol\s+id=[\'"]([^\'"]+)[\'"]', html)
print(f'Total SVG symbols: {len(symbols)}')
with open('scratch/svg_symbols.txt', 'w', encoding='utf-8') as out:
    for s in symbols:
        out.write(s + '\n')

print('First 60 symbols:', symbols[:60])
print('Last 30 symbols:', symbols[-30:])

# Now let's extract the rendered DOM in line 20
lines = html.splitlines()
dom = lines[20]
with open('scratch/rendered_dom.html', 'w', encoding='utf-8') as out:
    out.write(dom)
print(f'Wrote rendered_dom.html, size: {len(dom)} chars')
