import { Children, isValidElement, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ChevronLeft, ChevronRight, type LucideIcon } from 'lucide-react';

interface RailProps {
  title: string;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
  expandable?: boolean;
  autoScroll?: boolean;
}

const FEED_SPEED = 40; // Pixels per second.
const RESUME_DELAY_MS = 1800;

function cycleWidth(row: HTMLDivElement) {
  const first = row.children[0] as HTMLElement | undefined;
  const second = row.children[1] as HTMLElement | undefined;
  return first && second && second.offsetWidth > 0 ? second.offsetLeft - first.offsetLeft : 0;
}

function loopPosition(position: number, width: number) {
  return width + ((position % width) + width) % width;
}

function visibleWins(row: HTMLDivElement) {
  const left = row.getBoundingClientRect().left;
  const right = left + row.clientWidth;
  const visible: { id: string; offset: number }[] = [];
  for (const group of row.children) {
    const groupBounds = group.getBoundingClientRect();
    if (groupBounds.right <= left || groupBounds.left >= right) continue;
    for (const card of group.querySelectorAll<HTMLElement>('[data-win-id]')) {
      const bounds = card.getBoundingClientRect();
      if (card.dataset.winId && bounds.right > left && bounds.left < right) {
        visible.push({ id: card.dataset.winId, offset: bounds.left - left });
      }
    }
  }
  return visible;
}

export function HomeRail({ title, icon: Icon, children, className = '', expandable, autoScroll }: RailProps) {
  const track = useRef<HTMLDivElement>(null);
  const lastInteraction = useRef(0);
  const visible = useRef<ReturnType<typeof visibleWins>>([]);
  const [expanded, setExpanded] = useState(false);
  const [edges, setEdges] = useState({ left: false, right: false });
  const [feedOrder, setFeedOrder] = useState<string[]>([]);
  const live = autoScroll && !expanded;
  const { retained, arrivals, cycle } = useMemo(() => {
    const feedItems = new Map<string, ReactNode>();
    if (live) {
      for (const child of Children.toArray(children)) {
        if (isValidElement<{ 'data-win-id'?: string }>(child) && child.props['data-win-id']) {
          feedItems.set(child.props['data-win-id'], child);
        }
      }
    }
    const retained = feedOrder.filter(id => feedItems.has(id));
    const arrivals = [...feedItems.keys()].filter(id => !feedOrder.includes(id));
    return { retained, arrivals, cycle: [...retained, ...arrivals].map(id => feedItems.get(id)) };
  }, [live, children, feedOrder]);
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

  // Keep the currently visible result in place when a live snapshot arrives.
  useLayoutEffect(() => {
    if (!live) { visible.current = []; return; }
    const row = track.current!;
    const width = cycleWidth(row);
    if (width <= 0) return;
    const previous = visible.current;
    const tail = [...previous].reverse().find(card => retained.includes(card.id))?.id;
    // Place fresh results immediately after the last visible result so they
    // enter the feed on its next pass through the right edge.
    if (arrivals.length || retained.length !== feedOrder.length) {
      const insertionIndex = tail ? retained.indexOf(tail) + 1 : retained.length;
      setFeedOrder([...retained.slice(0, insertionIndex), ...arrivals, ...retained.slice(insertionIndex)]);
    }
    const cards = [...row.children[1].querySelectorAll<HTMLElement>('[data-win-id]')];
    let position = row.scrollLeft;
    for (const anchor of previous) {
      const matching = cards.find(card => card.dataset.winId === anchor.id);
      if (matching) {
        position += matching.getBoundingClientRect().left - row.getBoundingClientRect().left - anchor.offset;
        break;
      }
    }
    row.scrollLeft = loopPosition(position, width);
    visible.current = visibleWins(row);
  }, [live, retained, arrivals, feedOrder.length]);

  useEffect(() => {
    if (!live) return;
    const row = track.current!;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const markInteraction = () => { lastInteraction.current = Date.now(); };
    let pointerActive = false;
    const onPointerDown = () => { pointerActive = true; };
    const onPointerEnd = () => {
      if (pointerActive) markInteraction();
      pointerActive = false;
    };
    row.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('pointerup', onPointerEnd);
    window.addEventListener('pointercancel', onPointerEnd);
    const interactionEvents = ['pointerdown', 'touchend', 'wheel', 'keydown'] as const;
    interactionEvents.forEach(event => row.addEventListener(event, markInteraction, { passive: true }));

    let frame: number;
    let lastTime = 0;
    let remainder = 0;
    const animate = (time: number) => {
      const elapsed = lastTime ? Math.min(time - lastTime, 100) : 0;
      lastTime = time;
      if (!document.hidden && !reducedMotion.matches && !pointerActive && Date.now() - lastInteraction.current >= RESUME_DELAY_MS) {
        const width = cycleWidth(row);
        if (width > 0) {
          remainder += elapsed * FEED_SPEED / 1000;
          const pixels = Math.floor(remainder);
          remainder -= pixels;
          const position = loopPosition(row.scrollLeft + pixels, width);
          if (position !== row.scrollLeft) row.scrollLeft = position;
        }
      }
      visible.current = visibleWins(row);
      frame = window.requestAnimationFrame(animate);
    };
    frame = window.requestAnimationFrame(animate);

    return () => {
      window.cancelAnimationFrame(frame);
      row.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('pointerup', onPointerEnd);
      window.removeEventListener('pointercancel', onPointerEnd);
      interactionEvents.forEach(event => row.removeEventListener(event, markInteraction));
    };
  }, [live]);

  function scroll(direction: number) {
    const row = track.current!;
    lastInteraction.current = Date.now();
    const smooth = live && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    row.scrollBy({ left: direction * row.clientWidth * 0.86, ...(smooth ? { behavior: 'smooth' } : {}) });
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
    <div className="home-track" ref={track} data-expanded={expanded} data-live-feed={live || undefined} tabIndex={!expanded && (edges.left || edges.right) ? 0 : undefined}
      role="group" aria-label={title + ' cards'}>
      {live ? <>
        <div className="home-feed-cycle">{cycle}</div>
        <div className="home-feed-cycle" aria-hidden="true">{cycle}</div>
        <div className="home-feed-cycle" aria-hidden="true">{cycle}</div>
      </> : children}
    </div>
  </section>;
}
