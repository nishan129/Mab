import { useRef, useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Flame, Gamepad2, Heart, LockKeyhole, Play, Timer, Wrench, X } from 'lucide-react';
import { gamePath, type LobbyCard } from './lobbyCatalog';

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
        return to ? <Link to={to} key={game.gameId}>
          {game.gameName}<Play size={16} fill="currentColor"/>
        </Link> : <div key={game.gameId}>{game.gameName} · MAINTENANCE</div>;
      })}
    </div>
  </dialog>;
}

export function GameTile({ card, categoryName, saved, toggle, choose, pending, expanded }: {
  card: LobbyCard; categoryName: string; saved: boolean; toggle: () => void; choose: () => void; pending: boolean; expanded: boolean;
}) {
  const [brokenImage, setBrokenImage] = useState<string>();
  const game = card.entries.find(gamePath);
  const path = game && gamePath(game);
  const free = game?.playMode === 'FREE_PLAY';
  const lottery = card.category === 'LOTTERY';
  const hot = card.entries.some(entry => entry.isHot);
  const badge = free ? 'FREE PLAY' : hot ? 'HOT' : game?.isNew ? 'NEW' : '';
  const details = game && !free ? game.provider + ' · ' + game.rtp + '% RTP · ₹' + game.minBet + ' – ₹' + game.maxBet : undefined;
  const contents = <>
    <span className="cx-art">
      {card.image && card.image !== brokenImage ? <img alt="" src={card.image} onError={() => setBrokenImage(card.image)}
        loading="lazy" decoding="async" width="512" height="512"/> : <Gamepad2 size={60}/>}
      {path && badge && <span className={'cx-badge ' + (hot ? 'is-hot' : '')}>
        {hot && <Flame size={12} fill="currentColor"/>}{badge}
      </span>}
      {!path && <span className="cx-maint"><Wrench size={14}/>{pending ? 'CHECKING' : 'MAINTENANCE'}</span>}
    </span>
    <span className="cx-caption">
      <span><strong>{card.name}</strong><small>{free && !expanded ? 'Free play · No stakes' : categoryName}</small></span>
      <span className="cx-play">{path ? <Play size={15} fill="currentColor"/> : <LockKeyhole size={15}/>}</span>
    </span>
    {expanded && game && <span className="cx-limits">
      {free ? 'Free play · No stakes' : <><span>₹{game.minBet} – ₹{game.maxBet}</span><span>{game.rtp}% RTP</span></>}
    </span>}
  </>;
  return <article className="cx-tile" data-disabled={!path}>
    {!path ? <button className="cx-cover" disabled>{contents}</button> :
      lottery && card.entries.length > 1 ?
        <button className="cx-cover" onClick={choose} title={details} aria-haspopup="dialog">{contents}</button> :
        <Link className="cx-cover" to={path} title={details}>{contents}</Link>}
    {path && <button className="cx-heart" aria-label={'Favorite ' + card.name} aria-pressed={saved} onClick={toggle}>
      <Heart size={17} fill={saved ? 'currentColor' : 'none'} />
    </button>}
  </article>;
}
