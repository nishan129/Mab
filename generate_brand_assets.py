import os

brand_logo_svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 48" fill="none">
  <defs>
    <linearGradient id="cx-grad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#00F0FF"/>
      <stop offset="50%" stop-color="#8B5CF6"/>
      <stop offset="100%" stop-color="#00FF85"/>
    </linearGradient>
    <filter id="cx-glow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="0" stdDeviation="4" flood-color="#00F0FF" flood-opacity="0.6"/>
    </filter>
  </defs>
  <!-- Icon Badge -->
  <rect x="4" y="4" width="40" height="40" rx="12" fill="#0E1626" stroke="url(#cx-grad)" stroke-width="2" filter="url(#cx-glow)"/>
  <path d="M16 24 L22 14 L28 24 L22 34 Z" fill="url(#cx-grad)"/>
  <circle cx="22" cy="24" r="3" fill="#FFFFFF"/>
  <path d="M30 16 L34 24 L30 32" stroke="#00FF85" stroke-width="2.5" stroke-linecap="round"/>
  
  <!-- Brand Text -->
  <text x="52" y="27" fill="#FFFFFF" font-size="22" font-weight="900" font-family="system-ui, -apple-system, sans-serif" letter-spacing="1">CRIC<tspan fill="url(#cx-grad)">X</tspan></text>
  <text x="53" y="38" fill="#00FF85" font-size="7" font-weight="800" font-family="system-ui, -apple-system, sans-serif" letter-spacing="2">GEN-Z ARENA</text>
</svg>'''

with open('frontend/public/images/brand_logo.svg', 'w', encoding='utf-8') as f:
    f.write(brand_logo_svg)

print('Wrote: frontend/public/images/brand_logo.svg')
