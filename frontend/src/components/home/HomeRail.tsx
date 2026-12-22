import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ChevronLeft, ChevronRight, type LucideIcon } from 'lucide-react';

interface RailProps {
  title: string;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
  expandable?: boolean;
}

export function HomeRail({ title, icon: Icon, children, className = '', expandable }: RailProps) {
  const track = useRef<HTMLDivElement>(null);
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

  function scroll(direction: number) {
    const row = track.current!;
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
