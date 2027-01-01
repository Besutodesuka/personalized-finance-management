import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  output: 'standalone',
  // The browser only talks to this server, so one address works on localhost and over Tailscale.
  rewrites: async () => [
    { source: '/api/:path*', destination: `${process.env.BACKEND_URL ?? 'http://127.0.0.1:8000'}/api/:path*` },
  ],
  redirects: async () => [
    { source: '/:old(wallets|categories|budget)', destination: '/wallet', permanent: false },
    { source: '/chat', destination: '/?chat=open', permanent: false },
  ],
  // The default of 30 s cuts off slow AI chat replies.
  experimental: { proxyTimeout: 600_000 },
}

export default nextConfig
