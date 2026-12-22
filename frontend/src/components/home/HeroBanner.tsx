import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Zap, Gift, Trophy, Play, Wrench } from 'lucide-react';
import heroImg from '../../assets/hero.png';

import type { GameItem } from '../../types';
import { gamePath } from '../games/lobbyCatalog';

const cricketSlide = {
    title: 'Live Cricket Arena: Toss & Match Winner',
    tagline: 'Predict real-time 50:50 Coin Toss wagers and Match Winner odds with instant UPI settlements.',
    badge: 'LIVE CRICKET ARENA',
    ctaText: 'Enter Cricket Arena',
    ctaLink: '/cricket',
    bgGradient: 'from-[#0b1b36] via-[#0e1628] to-[#070b14]',
    glowColor: '#D9AC52',
    icon: Trophy,
};

const slides = ['Aviator', 'Welcome offer', cricketSlide.title];

export function HeroBanner({ games, loading, failed }: { games: GameItem[]; loading: boolean; failed: boolean }) {
  const [current, setCurrent] = useState(0);
  const aviator = games.find(game => game.gameId.toLowerCase() === 'aviator');
  const path = aviator && gamePath(aviator);
  const next = (direction: number) => setCurrent((current + direction + slides.length) % slides.length);
  const controls = <>
    <div className="cx-slides">
      <button onClick={() => next(-1)} aria-label="Previous slide"><ChevronLeft/></button>
      <button onClick={() => next(1)} aria-label="Next slide"><ChevronRight/></button>
    </div>
    <div className="cx-dots">
      {slides.map((title, index) => <button key={title} aria-current={index === current}
        aria-label={'Show ' + title} onClick={() => setCurrent(index)} />)}
    </div>
  </>;

  if (current === 0) return <section className="cx-hero" aria-label="Featured game">
    <img src="/images/lobby/hero.webp" width="1920" height="640" fetchPriority="high" alt=""/>
    <div className="cx-hero-copy">
      <span><Zap size={15} fill="currentColor"/> Featured game</span>
      <h1>Aviator</h1>
      <p>Cash out before the plane flies away.</p>
      {path ? <Link to={path} className="cx-btn cx-primary"><Play size={17} fill="currentColor"/>Play Now</Link>
        : loading || failed ? <Link to="/games" className="cx-btn cx-primary">Explore Games</Link>
        : <button className="cx-btn" disabled><Wrench size={16}/>MAINTENANCE</button>}
    </div>
    {controls}
  </section>;

  if (current === 1) return <section className="cx-hero cx-offer" aria-label="Welcome offer">
    <img src="/images/lobby/welcome.webp" width="1920" height="640" alt=""/>
    <div className="cx-hero-copy">
      <span><Gift size={16}/>Welcome offer</span>
      <h1>100% Match</h1>
      <p>First deposit bonus with a ₹1,000 welcome package.</p>
      <Link to="/deposit" className="cx-btn cx-primary">Claim Bonus <ChevronRight size={18}/></Link>
    </div>
    {controls}
  </section>;

  const slide = cricketSlide;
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
            <IconComponent className="w-3.5 h-3.5 text-[#D9AC52]" />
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
              className="inline-flex items-center gap-2 px-5 sm:px-6 py-2.5 rounded-2xl bg-gradient-to-r from-[#D9AC52] via-[#D9AC52] to-[#bf913a] hover:opacity-95 text-black font-black text-xs sm:text-sm shadow-xl shadow-[#D9AC52]/20 transform active:scale-95 transition-all"
            >
              <span>{slide.ctaText}</span>
              <ChevronRight className="w-4 h-4 stroke-[3]" />
            </Link>
          </div>
        </div>
        <div className="h-10" />
        {controls}
      </div>
    </div>
  );
}
