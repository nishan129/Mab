import React from 'react';

type CountdownOverlayProps = {
  remaining: number;
  active: boolean;
};

export const CountdownOverlay: React.FC<CountdownOverlayProps> = ({ remaining, active }) => {
  if (!active || remaining < 1 || remaining > 5) return null;

  return <div className="pointer-events-none fixed inset-0 z-[100] grid place-items-center" role="status" aria-live="assertive" aria-atomic="true">
    <span className="text-[clamp(10rem,32vw,24rem)] font-extrabold leading-none text-white">{remaining}</span>
  </div>;
};
