'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { ComponentProps, ReactNode } from 'react';

type ActiveState = { isActive: boolean };
type ActiveLinkProps = Omit<ComponentProps<typeof Link>, 'href' | 'children' | 'className'> & {
  href: string;
  end?: boolean;
  className?: string | ((state: ActiveState) => string);
  children: ReactNode | ((state: ActiveState) => ReactNode);
};

export function ActiveLink({ href, end, className, children, ...props }: ActiveLinkProps) {
  const pathname = usePathname().toLowerCase();
  const target = href.toLowerCase();
  const isActive = pathname === target || (!end && target !== '/' && pathname.startsWith(`${target}/`));
  const state = { isActive };
  return <Link {...props} href={href} aria-current={isActive ? 'page' : undefined}
    className={typeof className === 'function' ? className(state) : className}>
    {typeof children === 'function' ? children(state) : children}
  </Link>;
}
