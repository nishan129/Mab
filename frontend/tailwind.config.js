/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          dark: "var(--casino-bg)",
          card: "var(--casino-surface)",
          cardHover: "var(--casino-raised)",
          accent: "var(--casino-gold)",
          gold: "var(--casino-gold-light)",
          green: "#10b981",
          red: "#ef4444",
          purple: "#8b5cf6",
          blue: "#3b82f6",
        }
      },
      animation: {
        'pulse-glow': 'pulseGlow 2s infinite',
        'ticker': 'tickerScroll 25s linear infinite',
      },
      keyframes: {
        pulseGlow: {
          '0%, 100%': { opacity: 1, filter: 'drop-shadow(0 0 10px rgba(245, 158, 11, 0.6))' },
          '50%': { opacity: 0.8, filter: 'drop-shadow(0 0 4px rgba(245, 158, 11, 0.2))' },
        },
        tickerScroll: {
          '0%': { transform: 'translateX(100%)' },
          '100%': { transform: 'translateX(-100%)' },
        }
      }
    },
  },
  plugins: [],
}
