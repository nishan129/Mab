import type { Metadata } from 'next';
import Link from 'next/link';
import { privacyUrl, rngReportUrl, termsUrl } from '../../services/siteDocuments';

export const metadata: Metadata = { title: 'Site policies and game fairness' };

export default function SitePoliciesPage() {
  return <div className="cx-wrap space-y-6 py-8">
    <h1 className="text-2xl font-bold">Site policies and game fairness</h1>
    <section id="terms" aria-labelledby="terms-title" className="scroll-mt-24 space-y-2">
      <h2 id="terms-title" className="text-lg font-bold">Terms of Service</h2>
      {termsUrl ? <a className="underline" href={termsUrl}>Read the published Terms of Service</a> :
        <p>The Terms of Service have not been published on this site. Contact support for a copy before depositing or playing for money.</p>}
      <p><Link className="underline" href="/responsible-gambling">Responsible gaming, account limits, and self-exclusion</Link></p>
    </section>
    <section id="privacy" aria-labelledby="privacy-title" className="scroll-mt-24 space-y-2">
      <h2 id="privacy-title" className="text-lg font-bold">Privacy Policy</h2>
      {privacyUrl ? <a className="underline" href={privacyUrl}>Read the published Privacy Policy</a> :
        <p>The Privacy Policy has not been published on this site. Contact support for a copy or for questions about your account data.</p>}
    </section>
    <section id="game-fairness" aria-labelledby="fairness-title" className="scroll-mt-24 space-y-2">
      <h2 id="fairness-title" className="text-lg font-bold">Game fairness</h2>
      {rngReportUrl ? <a className="underline" href={rngReportUrl}>Read the published RNG report</a> :
        <p>No independent RNG certification report is published here.</p>}
      <p><Link className="underline" href="/mini-roulette">Mini Roulette</Link> provides a round receipt under “View fairness receipt.” The receipt is specific to the round.</p>
    </section>
    <a className="cx-btn" href="mailto:compliance@7e.game.plus">Contact compliance support</a>
  </div>;
}
