import { Boxes, Users } from 'lucide-react';
import { Brand } from '../layout/SiteFrame';

// Add the official HTTPS profile URLs here to enable the corresponding buttons.
const communityLinks = {
  Telegram: '',
  Facebook: '',
  Instagram: '',
  WhatsApp: '',
  YouTube: '',
  Twitter: '',
};

const symbols = {
  Telegram: <path d="M2 11 21 3q1-.4.8 1L18.5 20q-.3 1.3-1.6.5L11 16l-3 2.5.4-4.6 9-8-11 7.2L2 12q-1-.4 0-1Z"/>,
  Facebook: <path d="M14.5 22v-9h3l.5-3.6h-3.5V7q0-2 2-2H18V2.1L15 2q-4.7 0-4.7 5v2.4H7V13h3.3v9Z"/>,
  Instagram: <><g fill="none" stroke="currentColor" strokeWidth="2.2">
    <rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4.2"/>
  </g><circle cx="17.4" cy="6.8" r="1.3"/></>,
  WhatsApp: <><path fill="none" stroke="currentColor" strokeWidth="2" d="M4.2 16.5a9 9 0 1 1 3.3 3.3L3 21Z"/>
    <path d="M8 7q1-.4 1.4.6l1 2q.2.5-.7 1.3 1 2.5 3.7 3.4l1.1-1.2q.3-.3.9 0l2 1q.5.3.1 1.4-1.1 2.7-5.7.4Q9 14.5 7.4 11.4 6 8.8 8 7"/></>,
  YouTube: <path fillRule="evenodd" d="M2 7q.3-2 3-2.2a90 90 0 0 1 14 0q2.7.2 3 2.2a33 33 0 0 1 0 10q-.3 2-3 2.2a90 90 0 0 1-14 0Q2.3 19 2 17a33 33 0 0 1 0-10Zm8 1.5v7l6-3.5Z"/>,
  Twitter: <path d="M22 5a9 9 0 0 1-2.4.7 4 4 0 0 0 1.8-2.2q-1.3.8-2.7 1A4.2 4.2 0 0 0 11.6 8l.1.9A12 12 0 0 1 3 4.5a4.2 4.2 0 0 0 1.3 5.6q-1 0-1.9-.5A4.2 4.2 0 0 0 5.8 14q-.9.3-1.9.1 1 2.9 4 2.9-3 2.3-6.3 1.7 3 2 6.6 2 12 0 12-12v-.6Q21.4 7.1 22 5"/> ,
};

export function HomeCommunity() {
  const names = Object.keys(communityLinks) as (keyof typeof communityLinks)[];
  const allPending = names.every(name => !communityLinks[name]);
  return <>
    <section className="cx-ui home-section">
      <header className="home-title"><h2><Boxes size={22}/>Game Providers</h2></header>
      <div className="home-providers">
        <div><Brand/></div>
        <div><b className="home-jili">JILI</b><small>Preview</small></div>
        <div><b className="home-pg">PG <i>SOFT</i></b><small>Preview</small></div>
        <div><b className="home-evo">Evolution</b><small>Preview</small></div>
      </div>
    </section>
    <section className="cx-ui home-section">
      <header className="home-title"><h2><Users size={22}/>Community</h2>{allPending && <span>Coming soon</span>}</header>
      <div className="home-social">
        {names.map(name => {
          const url = communityLinks[name];
          const content = <><svg aria-hidden viewBox="0 0 24 24" fill="currentColor">{symbols[name]}</svg>{name}</>;
          return url
            ? <a key={name} data-social={name} href={url} target="_blank" rel="noopener noreferrer">{content}</a>
            : <button key={name} data-social={name} disabled>{content}{!allPending && <small>Coming soon</small>}</button>;
        })}
      </div>
    </section>
  </>;
}
