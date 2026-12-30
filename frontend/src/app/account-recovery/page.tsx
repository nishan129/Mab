import Link from 'next/link';

export const metadata = { title: 'Account recovery' };

export default function AccountRecovery() {
  return <section className="mx-auto max-w-lg space-y-5 px-4 py-12">
    <h1 className="text-2xl font-bold">Account recovery</h1>
    <p>Email account support with your registered mobile number and your user ID, if you know it. Support can explain the identity checks and recovery options.</p>
    <p>Never send your password or one-time verification code in an email.</p>
    <a className="cx-btn cx-primary" href="mailto:compliance@7e.game.plus?subject=Account%20recovery">Email account support</a>
    <p><Link className="underline" href="/login">Back to sign in</Link></p>
  </section>;
}
