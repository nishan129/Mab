import React, { memo } from 'react';

interface SegmentedProps<T extends string> {
  items: ReadonlyArray<readonly [T, string]>;
  value: T;
  onChange: (value: T) => void;
  label: string;
}

/** Sliding-pill tab control. The pill moves with a GPU transform driven by CSS vars. */
function SegmentedBase<T extends string>({ items, value, onChange, label }: SegmentedProps<T>) {
  const index = Math.max(0, items.findIndex(([key]) => key === value));
  return (
    <div
      role="tablist"
      aria-label={label}
      className="lt-seg"
      style={{ '--n': items.length, '--i': index } as React.CSSProperties}
    >
      {items.map(([key, text]) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={key === value}
          onClick={() => onChange(key)}
          className="lt-pressable"
        >
          {text}
        </button>
      ))}
    </div>
  );
}

export const Segmented = memo(SegmentedBase) as typeof SegmentedBase;

export const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="lt-empty">{children}</p>
);

export const Skeleton = memo(function Skeleton() {
  return (
    <div className="lt-skel" aria-hidden="true">
      {[0, 1, 2, 3].map((i) => <i key={i} />)}
    </div>
  );
});
