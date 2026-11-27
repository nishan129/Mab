with open('scratch/svg_symbols.txt', 'r', encoding='utf-8') as f:
    symbols = [line.strip() for line in f if line.strip()]

print(f'Total symbols: {len(symbols)}')

# Search patterns in symbols
keywords = ['game', 'wallet', 'pay', 'recharge', 'withdraw', 'vip', 'lottery', 'wingo', 'k3', '5d', 'trx', 'trx_wingo', 'racing', 'fishing', 'casino', 'slots', 'sports', 'poker', 'card', 'mini', 'promo', 'bonus', 'commission', 'agent', 'invit', 'user', 'account', 'auth', 'login', 'register', 'bank', 'usdt', 'upi', 'history', 'record', 'order']

for kw in keywords:
    matched = [s for s in symbols if kw in s.lower()]
    if matched:
        print(f'=== Keyword "{kw}" ({len(matched)}) ===')
        print(matched[:15])
