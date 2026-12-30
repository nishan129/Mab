'use client';

import { useLayoutEffect, useRef, type ReactNode } from 'react';

export function Modal({ children, label, labelledBy, describedBy, onDismiss }: {
  children: ReactNode;
  label?: string;
  labelledBy?: string;
  describedBy?: string;
  onDismiss: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  return <dialog
    ref={dialogRef}
    aria-label={label}
    aria-labelledby={labelledBy}
    aria-describedby={describedBy}
    className="cx-modal fixed inset-0 m-0 h-dvh max-h-none w-screen max-w-none overflow-hidden bg-transparent p-0 text-inherit backdrop:bg-transparent"
    onCancel={event => {
      event.preventDefault();
      onDismiss();
    }}
  >{children}</dialog>;
}
