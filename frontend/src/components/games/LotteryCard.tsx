import React from 'react';
import { Link } from 'react-router-dom';

interface LotteryCardProps {
  name: string;
  image: string | null;
  to?: string;
  onClick?: () => void;
}

/** Full-bleed poster card: artwork fills the tile, gold title sits on a warm fade. */
export const LotteryCard: React.FC<LotteryCardProps> = ({ name, image, to, onClick }) => {
  const [failed, setFailed] = React.useState(false);
  const cls =
    'group relative block w-full overflow-hidden rounded-xl bg-[var(--casino-surface)] text-left ring-1 ring-white/10 shadow-lg shadow-black/40 transition duration-200 hover:-translate-y-0.5 hover:ring-[#f6c25b]/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#f6c25b] active:scale-[.97]';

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
      <span className="absolute inset-x-1 bottom-2 truncate text-center text-[13px] font-extrabold tracking-wide text-[#f6c25b] [text-shadow:0_1px_3px_rgba(0,0,0,.8)] sm:text-sm">
        {name}
      </span>
    </>
  );

  return to ? (
    <Link to={to} className={cls}>{body}</Link>
  ) : (
    <button type="button" onClick={onClick} className={cls}>{body}</button>
  );
};