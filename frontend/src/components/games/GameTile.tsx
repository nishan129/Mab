import { useRef, useState, useEffect } from 'react';
import Link from 'next/link';
import { Flame, Gamepad2, Heart, LockKeyhole, Play, Timer, Wrench, X } from 'lucide-react';
import { gamePath, type LobbyCard } from './lobbyCatalog';

function unavailableLabel(card: LobbyCard, catalogState: 'loading' | 'error' | 'ready') {
  if (catalogState === 'loading') return 'Checking availability';
  if (catalogState === 'error') return 'Availability unknown';
  return card.entries.length > 0 && card.entries.every(game => game.maintenance) ? 'Maintenance' : 'Unavailable';
}

export function RoundPicker({ card, close }: { card: LobbyCard; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className="cx-picker" aria-label={card.name + ' rounds'}
    onCancel={close} onClick={event => { if (event.target === ref.current) close(); }}>
    <div>
      <header><Timer/> <h2>{card.name}</h2><button aria-label="Close" onClick={close}><X/></button></header>
      <p>Choose a round duration</p>
      {card.entries.map(game => {
        const to = gamePath(game);
        return to ? <Link href={to} key={game.gameId}>
          {game.gameName}<Play size={16} fill="currentColor"/>
        </Link> : <div key={game.gameId}>{game.gameName} · {game.maintenance ? 'Maintenance' : 'Unavailable'}</div>;
      })}
    </div>
  </dialog>;
}

export function GameTile({ card, categoryName, saved, toggle, choose, catalogState, expanded, showDetails }: {
  card: LobbyCard; categoryName: string; saved: boolean; toggle: () => void; choose: () => void;
  catalogState: 'loading' | 'error' | 'ready'; expanded: boolean; showDetails: boolean;
}) {
  const [brokenImage, setBrokenImage] = useState<string>();
  const game = catalogState === 'ready' ? card.entries.find(gamePath) : undefined;
  const path = game && gamePath(game);
  const free = game?.playMode === 'FREE_PLAY';
  const lottery = card.category === 'LOTTERY';
  const hot = card.entries.some(entry => entry.isHot);
  const badge = free ? 'FREE PLAY' : hot ? 'HOT' : game?.isNew ? 'NEW' : '';
  const details = showDetails && game && !free ? game.provider + ' · ' + game.rtp + '% RTP · ₹' + game.minBet + ' – ₹' + game.maxBet : undefined;
  const provider = card.entries[0]?.provider;
  const subtitle = showDetails
    ? free && !expanded ? 'Free play · No stakes' : categoryName
    : provider?.toUpperCase() === 'INTERNAL' ? undefined : provider ?? 'Preview';
  const contents = <>
    <span className="cx-art">
      {card.image && card.image !== brokenImage ? <img alt="" src={card.image} onError={() => setBrokenImage(card.image)}
        loading="lazy" decoding="async" width="512" height="512"/> : <Gamepad2 size={60}/>}
      {showDetails && path && badge && <span className={'cx-badge ' + (hot ? 'is-hot' : '')}>
        {hot && <Flame size={12} fill="currentColor"/>}{badge}
      </span>}
      {showDetails && !path && <span className="cx-maint"><Wrench size={14} aria-hidden="true"/>{unavailableLabel(card, catalogState)}</span>}
    </span>
    <span className="cx-caption">
      <span><strong>{card.name}</strong>{subtitle && <small>{subtitle}</small>}</span>
      <span className="cx-play">{path ? <Play size={15} fill="currentColor"/> : <LockKeyhole size={15}/>}</span>
    </span>
    {expanded && showDetails && game && <span className="cx-limits">
      {free ? 'Free play · No stakes' : <><span>₹{game.minBet} – ₹{game.maxBet}</span><span>{game.rtp}% RTP</span></>}
    </span>}
  </>;
  return <article className="cx-tile" data-game={card.key} data-disabled={!path}>
    {!path ? <div className="cx-cover">{contents}</div> :
      lottery && card.entries.length > 1 ?
        <button className="cx-cover" onClick={choose} title={details} aria-haspopup="dialog">{contents}</button> :
        <Link className="cx-cover" href={path} title={details}>{contents}</Link>}
    {path && <button className="cx-heart" aria-label={'Favorite ' + card.name} aria-pressed={saved} onClick={toggle}>
      <Heart size={17} fill={saved ? 'currentColor' : 'none'} />
    </button>}
  </article>;
}
