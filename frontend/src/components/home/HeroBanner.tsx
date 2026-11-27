import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight, Zap, Gift, Trophy, Sparkles } from 'lucide-react';
import heroImg from '../../assets/hero.png';

interface Slide {
  id: number;
  title: string;
  tagline: string;
  badge: string;
  ctaText: string;
  ctaLink: string;
  bgGradient: string;
  glowColor: string;
  icon: any;
}

const SLIDES: Slide[] = [
  {
    id: 1,
    title: 'Live Cricket Arena: Toss & Match Winner',
    tagline: 'Predict real-time 50:50 Coin Toss wagers and Match Winner odds with instant UPI settlements.',
    badge: 'LIVE CRICKET ARENA',
    ctaText: 'Enter Cricket Arena',
    ctaLink: '/cricket',
    bgGradient: 'from-[#0b1b36] via-[#0e1628] to-[#070b14]',
    glowColor: '#f5c451',
    icon: Trophy,
  },
  {
    id: 2,
    title: '100% First Deposit Match Bonus',
    tagline: 'Instant zero-fee recharge + ₹1,000 extra welcome package on your first deposit.',
    badge: 'LIMITED TIME WELCOME OFFER',
    ctaText: 'Claim Welcome Bonus',
    ctaLink: '/deposit',
    bgGradient: 'from-[#0a2624] via-[#0c1a24] to-[#070b14]',
    glowColor: '#e9b949',
    icon: Gift,
  },
  {
    id: 3,
    title: 'Crash Aviator 100x Multipliers',
    tagline: 'Cash out before the jet flies away! Certified provably fair RNG gaming.',
    badge: 'TOP TRENDING CRASH GAME',
    ctaText: 'Launch Game',
    ctaLink: '/games',
    bgGradient: 'from-[#1c1236] via-[#121629] to-[#070b14]',
    glowColor: '#f5c451',
    icon: Zap,
  },
];

export const HeroBanner: React.FC = () => {
  const [currentSlide, setCurrentSlide] = useState(0);

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentSlide((prev) => (prev + 1) % SLIDES.length);
    }, 6000);
    return () => clearInterval(timer);
  }, []);

  const slide = SLIDES[currentSlide];
  const IconComponent = slide.icon;

  return (
    <div className="relative rounded-3xl overflow-hidden border border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-2xl">
      <div className={`relative min-h-[200px] sm:min-h-[250px] md:min-h-[280px] flex flex-col justify-between p-5 sm:p-8 md:p-10 bg-gradient-to-r ${slide.bgGradient} transition-all duration-700`}>
        
        {/* Subtle Neon Atmosphere Glow */}
        <div 
          className="absolute -right-12 -top-12 w-64 h-64 rounded-full opacity-25 blur-3xl pointer-events-none transition-all duration-700"
          style={{ backgroundColor: slide.glowColor }}
        />

        {/* Background Visual Graphic on Desktop */}
        <div className="absolute right-0 top-0 bottom-0 w-2/5 opacity-15 pointer-events-none hidden md:block overflow-hidden">
          <img src={heroImg} alt="Hero Art" className="object-cover w-full h-full mix-blend-screen" />
        </div>

        {/* Content */}
        <div className="relative z-10 max-w-xl space-y-2.5 sm:space-y-3">
          
          {/* Badge */}
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[var(--casino-surface)]/80 border border-[var(--casino-border)] text-xs font-black tracking-wider uppercase backdrop-blur-md">
            <IconComponent className="w-3.5 h-3.5 text-[#f5c451]" />
            <span className="text-gray-200">{slide.badge}</span>
          </div>

          {/* Heading */}
          <h2 className="text-xl sm:text-2xl md:text-3xl lg:text-4xl font-black text-white tracking-tight leading-tight">
            {slide.title}
          </h2>

          {/* Tagline */}
          <p className="text-gray-300 text-xs sm:text-sm font-medium leading-relaxed max-w-lg line-clamp-2 sm:line-clamp-none">
            {slide.tagline}
          </p>

          {/* Action CTA */}
          <div className="pt-2">
            <Link
              to={slide.ctaLink}
              className="inline-flex items-center gap-2 px-5 sm:px-6 py-2.5 rounded-2xl bg-gradient-to-r from-[#f5c451] via-[#f5c451] to-[#e9b949] hover:opacity-95 text-black font-black text-xs sm:text-sm shadow-xl shadow-[#f5c451]/20 transform active:scale-95 transition-all"
            >
              <span>{slide.ctaText}</span>
              <ChevronRight className="w-4 h-4 stroke-[3]" />
            </Link>
          </div>
        </div>

        {/* Dot Indicators */}
        <div className="relative z-10 flex items-center gap-1.5 pt-4">
          {SLIDES.map((s, idx) => (
            <button
              key={s.id}
              onClick={() => setCurrentSlide(idx)}
              className={`h-1.5 rounded-full transition-all ${
                currentSlide === idx
                  ? 'w-6 bg-[#f5c451]'
                  : 'w-2 bg-gray-600 hover:bg-gray-400'
              }`}
              aria-label={`Go to slide ${idx + 1}`}
            />
          ))}
        </div>

      </div>
    </div>
  );
};
