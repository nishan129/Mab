import Link from 'next/link';

export default function NotFound() {
  return <section className="cx-wrap flex min-h-[55vh] flex-col items-start justify-center gap-4 py-10">
    <h1 className="text-2xl font-bold">Page not found</h1>
    <p>This address may have changed. You can return to the lobby or find a game.</p>
    <div className="flex flex-wrap gap-3">
      <Link className="cx-btn cx-primary" href="/">Home</Link>
      <Link className="cx-btn" href="/games">Game Lobby</Link>
      <Link className="cx-btn" href="/cricket">Cricket Arena</Link>
    </div>
  </section>;
}
