import type { Metadata } from 'next';

const deploymentHost = process.env.VERCEL_PROJECT_PRODUCTION_URL;
const configuredOrigin = process.env.NEXT_PUBLIC_SITE_URL || (deploymentHost ? `https://${deploymentHost}` : undefined);
export const siteOrigin = configuredOrigin ? new URL(configuredOrigin).origin : undefined;

export const publicPaths = ['/', '/games', '/cricket', '/lottery', '/vip', '/responsible-gambling'];

export function canonicalMetadata(path: string): Metadata {
  return siteOrigin ? { alternates: { canonical: new URL(path, siteOrigin) } } : {};
}
