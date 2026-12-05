import React from 'react';
import { Link } from 'react-router-dom';

interface LotteryCardProps {
  name: string;
  image: string | null;
  to?: string;
  onClick?: () => void;
  selected?: boolean;
}

/** Full-bleed poster card: artwork fills the tile, gold title sits on a warm fade. */
export const LotteryCard: React.FC<LotteryCardProps> = ({ name, image, to, onClick, selected = false }) => {
  const [failed, setFailed] = React.useState(false);
  const cls =
    `group relative block w-full overflow-hidden rounded-xl bg-[var(--casino-surface)] text-left ring-1 shadow-lg shadow-black/40 transition duration-200 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#D9AC52] active:scale-[.97] ${selected ? 'ring-2 ring-[#D9AC52] shadow-[0_0_22px_rgba(217,172,82,.25)]' : 'ring-white/10 hover:ring-[#D9AC52]/60'}`;

  const body = (
    <>
      <div className="aspect-[1/1.05] w-full">
        {image && !failed ? (
          <img
            src={image} alt={name} loading="lazy" decoding="async" draggable={false}
            onError={() => setFailed(true)}
            className="h-full w-full select-none object-cover object-top transition-transform duration-500 ease-out group-hover:scale-105"
          />
        ) : (
          <div className="grid h-full w-full place-items-center text-4xl" aria-hidden>🎟️</div>
        )}
      </div>
      <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-2/5 bg-gradient-to-t from-[#4a2a05] via-[#3a2306]/85 to-transparent" />
      <span className="absolute inset-x-1 bottom-2 truncate text-center text-[13px] font-extrabold tracking-wide text-[#D9AC52] [text-shadow:0_1px_3px_rgba(0,0,0,.8)] sm:text-sm">
        {name}
      </span>
    </>
  );

  return to ? (
    <Link to={to} className={cls}>{body}</Link>
  ) : (
    <button type="button" aria-pressed={selected} onClick={onClick} className={cls}>{body}</button>
  );
};
