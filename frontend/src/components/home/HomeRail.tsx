import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ChevronLeft, ChevronRight, type LucideIcon } from 'lucide-react';

interface RailProps {
  title: string;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
  expandable?: boolean;
  autoScroll?: boolean;
}

const AUTO_SCROLL_INTERVAL_MS = 3500;

export function HomeRail({ title, icon: Icon, children, className = '', expandable, autoScroll }: RailProps) {
  const track = useRef<HTMLDivElement>(null);
  const lastInteraction = useRef(0);
  const [expanded, setExpanded] = useState(false);
  const [edges, setEdges] = useState({ left: false, right: false });
  useEffect(() => {
    const row = track.current!;
    const measure = () => {
      const left = row.scrollLeft > 1;
      const right = row.scrollLeft + row.clientWidth < row.scrollWidth - 1;
      setEdges(old => old.left === left && old.right === right ? old : { left, right });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(row);
    for (const item of row.children) observer.observe(item);
    row.addEventListener('scroll', measure, { passive: true });
    measure();
    return () => {
      observer.disconnect();
      row.removeEventListener('scroll', measure);
    };
  }, [children, expanded]);

  useEffect(() => {
    if (!autoScroll || expanded) return;
    const row = track.current!;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const markInteraction = () => { lastInteraction.current = Date.now(); };
    const interactionEvents = ['pointerdown', 'touchend', 'wheel'] as const;
    interactionEvents.forEach(event => row.addEventListener(event, markInteraction, { passive: true }));

    const timer = window.setInterval(() => {
      if (document.hidden || reducedMotion.matches || Date.now() - lastInteraction.current < AUTO_SCROLL_INTERVAL_MS) return;
      const maxScroll = row.scrollWidth - row.clientWidth;
      if (maxScroll <= 1) return;
      const next = row.scrollLeft >= maxScroll - 1 ? 0 : Math.min(maxScroll, row.scrollLeft + row.clientWidth * 0.86);
      row.scrollTo({ left: next, behavior: 'smooth' });
    }, AUTO_SCROLL_INTERVAL_MS);

    return () => {
      window.clearInterval(timer);
      interactionEvents.forEach(event => row.removeEventListener(event, markInteraction));
    };
  }, [autoScroll, expanded]);

  function scroll(direction: number) {
    const row = track.current!;
    lastInteraction.current = Date.now();
    row.scrollBy({ left: direction * row.clientWidth * 0.86 });
  }

  return <section className={'home-rail ' + className} aria-label={title}>
    <header className="home-title">
      <h2><Icon aria-hidden size={22}/>{title}</h2>
      <div>
        {expandable && <button className="home-all" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Show less' : 'All'}
        </button>}
        {!expanded && (edges.left || edges.right) && <>
          <button aria-label={'Previous ' + title} disabled={!edges.left} onClick={() => scroll(-1)}><ChevronLeft size={18}/></button>
          <button aria-label={'Next ' + title} disabled={!edges.right} onClick={() => scroll(1)}><ChevronRight size={18}/></button>
        </>}
      </div>
    </header>
    <div className="home-track" ref={track} data-expanded={expanded} tabIndex={!expanded && (edges.left || edges.right) ? 0 : undefined}
      role="group" aria-label={title + ' cards'}>
      {children}
    </div>
  </section>;
}
