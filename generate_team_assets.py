import os

teams = {
    'ind': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-ind" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E3A8A"/>
      <stop offset="100%" stop-color="#0284C7"/>
    </linearGradient>
    <filter id="glow-ind" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#00F0FF" flood-opacity="0.5"/>
    </filter>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-ind)" stroke="#00F0FF" stroke-width="2.5" filter="url(#glow-ind)"/>
  <circle cx="50" cy="50" r="38" fill="none" stroke="#FF9933" stroke-width="1.5" stroke-dasharray="4 2"/>
  <circle cx="50" cy="50" r="18" fill="#FFFFFF"/>
  <circle cx="50" cy="50" r="15" fill="none" stroke="#000080" stroke-width="1.5"/>
  <line x1="50" y1="35" x2="50" y2="65" stroke="#000080" stroke-width="1.2"/>
  <line x1="35" y1="50" x2="65" y2="50" stroke="#000080" stroke-width="1.2"/>
  <line x1="39" y1="39" x2="61" y2="61" stroke="#000080" stroke-width="1.2"/>
  <line x1="39" y1="61" x2="61" y2="39" stroke="#000080" stroke-width="1.2"/>
  <text x="50" y="24" fill="#FF9933" font-size="9" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">IND</text>
  <text x="50" y="82" fill="#00FF85" font-size="8" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="0.5">INDIA</text>
</svg>''',

    'aus': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-aus" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#064E3B"/>
      <stop offset="100%" stop-color="#059669"/>
    </linearGradient>
    <filter id="glow-aus" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#F59E0B" flood-opacity="0.5"/>
    </filter>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-aus)" stroke="#F59E0B" stroke-width="2.5" filter="url(#glow-aus)"/>
  <polygon points="50,22 52,28 58,28 53,32 55,38 50,34 45,38 47,32 42,28 48,28" fill="#FBBF24"/>
  <path d="M34,58 Q48,46 56,54 T68,48" fill="none" stroke="#FBBF24" stroke-width="4" stroke-linecap="round"/>
  <circle cx="68" cy="42" r="3" fill="#FBBF24"/>
  <text x="50" y="78" fill="#FDE68A" font-size="9" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">AUS</text>
</svg>''',

    'eng': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-eng" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E3A8A"/>
      <stop offset="100%" stop-color="#3B82F6"/>
    </linearGradient>
    <filter id="glow-eng" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#EF4444" flood-opacity="0.5"/>
    </filter>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-eng)" stroke="#EF4444" stroke-width="2.5" filter="url(#glow-eng)"/>
  <path d="M34,36 Q50,24 66,36 Q66,62 50,74 Q34,62 34,36 Z" fill="#DC2626" stroke="#FFFFFF" stroke-width="2"/>
  <path d="M50,30 L50,70 M36,50 L64,50" stroke="#FFFFFF" stroke-width="4.5"/>
  <path d="M50,30 L50,70 M36,50 L64,50" stroke="#DC2626" stroke-width="2.5"/>
  <text x="50" y="22" fill="#93C5FD" font-size="8" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">ENG</text>
</svg>''',

    'sa': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-sa" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#065F46"/>
      <stop offset="100%" stop-color="#10B981"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-sa)" stroke="#FBBF24" stroke-width="2.5"/>
  <circle cx="50" cy="48" r="20" fill="#FBBF24" opacity="0.2"/>
  <path d="M42,54 C42,42 50,34 50,34 C50,34 58,42 58,54 C58,62 42,62 42,54 Z" fill="#FBBF24" stroke="#FFFFFF" stroke-width="1.5"/>
  <circle cx="50" cy="46" r="5" fill="#EF4444"/>
  <text x="50" y="78" fill="#FDE68A" font-size="9" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">RSA</text>
</svg>''',

    'pak': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-pak" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#064E3B"/>
      <stop offset="100%" stop-color="#047857"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-pak)" stroke="#34D399" stroke-width="2.5"/>
  <path d="M52,32 A16,16 0 1 0 66,60 A12,12 0 1 1 52,32 Z" fill="#FFFFFF"/>
  <polygon points="62,38 64,42 68,42 65,45 66,49 62,46 58,49 60,45 56,42 60,42" fill="#FFFFFF"/>
  <text x="50" y="80" fill="#A7F3D0" font-size="9" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">PAK</text>
</svg>''',

    'nz': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-nz" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#18181B"/>
      <stop offset="100%" stop-color="#27272A"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-nz)" stroke="#E4E4E7" stroke-width="2.5"/>
  <path d="M36,66 Q50,44 64,32 M42,58 Q54,42 60,45 M48,48 Q58,38 64,41 M53,40 Q62,32 68,35" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round" fill="none"/>
  <polygon points="50,22 51,24 53,24 51,26 52,28 50,27 48,28 49,26 47,24 49,24" fill="#EF4444"/>
  <text x="50" y="80" fill="#FFFFFF" font-size="9" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">NZ</text>
</svg>''',

    'mi': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-mi" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#004BA0"/>
      <stop offset="100%" stop-color="#0284C7"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-mi)" stroke="#F59E0B" stroke-width="2.5"/>
  <circle cx="50" cy="46" r="18" fill="none" stroke="#F59E0B" stroke-width="2.5" stroke-dasharray="5 3"/>
  <polygon points="50,32 54,42 64,46 54,50 50,60 46,50 36,46 46,42" fill="#FBBF24"/>
  <text x="50" y="78" fill="#93C5FD" font-size="8" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="0.5">MUMBAI</text>
</svg>''',

    'csk': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-csk" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#F59E0B"/>
      <stop offset="100%" stop-color="#D97706"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-csk)" stroke="#1E3A8A" stroke-width="2.5"/>
  <path d="M36,42 Q42,32 54,32 Q66,32 62,44 Q60,52 50,56 L46,62 L42,54 Z" fill="#1E3A8A"/>
  <circle cx="54" cy="40" r="2.5" fill="#FBBF24"/>
  <text x="50" y="78" fill="#FFFFFF" font-size="8" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="0.5">CHENNAI</text>
</svg>''',

    'rcb': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-rcb" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#DC2626"/>
      <stop offset="100%" stop-color="#991B1B"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-rcb)" stroke="#D4AF37" stroke-width="2.5"/>
  <circle cx="50" cy="46" r="18" fill="#18181B" stroke="#D4AF37" stroke-width="1.5"/>
  <path d="M42,48 Q46,38 50,36 Q54,38 58,48 Q55,54 50,56 Q45,54 42,48 Z" fill="#D4AF37"/>
  <text x="50" y="78" fill="#FDE047" font-size="9" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="1">RCB</text>
</svg>''',

    'kkr': '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="g-kkr" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#7E22CE"/>
      <stop offset="100%" stop-color="#581C87"/>
    </linearGradient>
  </defs>
  <circle cx="50" cy="50" r="46" fill="url(#g-kkr)" stroke="#EAB308" stroke-width="2.5"/>
  <path d="M40,38 Q50,28 60,38 L60,50 Q50,60 40,50 Z" fill="#EAB308" stroke="#FFFFFF" stroke-width="1.5"/>
  <line x1="50" y1="32" x2="50" y2="54" stroke="#581C87" stroke-width="2.5"/>
  <text x="50" y="78" fill="#FDE047" font-size="8" font-weight="900" font-family="system-ui, sans-serif" text-anchor="middle" letter-spacing="0.5">KOLKATA</text>
</svg>'''
}

os.makedirs('frontend/public/images/teams', exist_ok=True)
for team, svg in teams.items():
    filename = f'frontend/public/images/teams/{team}.svg'
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(svg)
    print(f'Wrote: {filename}')
print('Team SVG generation finished!')
