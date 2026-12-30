const defaultApiOrigin = 'http://localhost:8000/';
const apiUrl = (process.env.NEXT_PUBLIC_API_URL ?? process.env.VITE_API_URL ?? '').trim().replace(/\/+$/, '');
const wsUrl = (process.env.NEXT_PUBLIC_WS_URL ?? process.env.VITE_WS_URL ?? '').trim();
const proxyOrigin = (process.env.NEXT_PUBLIC_API_PROXY_ORIGIN || defaultApiOrigin).trim().replace(/\/+$/, '');

/** @type {import('next').NextConfig} */
const nextConfig = {
  poweredByHeader: false,
  env: {
    NEXT_PUBLIC_API_URL: apiUrl,
    NEXT_PUBLIC_WS_URL: wsUrl,
    NEXT_PUBLIC_API_PROXY_ORIGIN: proxyOrigin,
  },
  async headers() {
    const headers = [
      { key: 'X-Content-Type-Options', value: 'nosniff' },
      { key: 'X-Frame-Options', value: 'DENY' },
    ];
    if (process.env.NODE_ENV === 'production') {
      headers.push({ key: 'Strict-Transport-Security', value: 'max-age=31536000' });
    }
    return [{ source: '/:path*', headers }];
  },
  async rewrites() {
    // Retain same-origin REST URLs, including the legacy BPI endpoint.
    const origin = apiUrl || proxyOrigin;
    return {
      beforeFiles: [
        { source: '/api/:path*', destination: `${origin}/api/:path*` },
        { source: '/bpi/:path*', destination: `${origin}/bpi/:path*` },
      ],
      afterFiles: [],
      fallback: [],
    };
  },
};

export default nextConfig;
