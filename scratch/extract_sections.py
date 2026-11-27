import re

with open('scratch/rendered_dom.html', 'r', encoding='utf-8', errors='ignore') as f:
    dom = f.read()

# Let's find all div elements with classes and their children
# Let's extract the main sections
# 1. Navbar
navbar = re.search(r'<div[^>]*class="[^"]*navbar[^"]*"[^>]*>(.*?)</div></div></div>', dom)
if navbar:
    print('=== NAVBAR ===\n', navbar.group(0)[:500])

# 2. Game categories
cat_items = re.findall(r'<div[^>]*class="[^"]*category-item[^"]*"[^>]*>(.*?)</div>', dom)
print(f'Category items: {len(cat_items)}')

# 3. Game list / Lottery list
print('\n=== GAME LIST SECTIONS ===')
games = re.findall(r'<div[^>]*class="[^"]*gamesList__container[^"]*"[^>]*>(.*?)</div></div>', dom)
for g in games[:5]:
    print('Game section:', g[:300])

# Let's search for all data-v attributes (Vue scoped style IDs)
data_v = set(re.findall(r'data-v-([a-f0-9]+)', dom))
print(f'Vue component scopes: {len(data_v)} -> {data_v}')
