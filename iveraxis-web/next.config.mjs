// the browser only talks to Next; Next forwards /api to the Python backend, so cookies stay same-origin
const backend = process.env.BACKEND_URL || 'http://127.0.0.1:8000';
export default {
  output: process.env.DOCKER_BUILD ? 'standalone' : undefined, // only the Docker image needs this
  async rewrites() { return [{ source: '/api/:path*', destination: `${backend}/api/:path*` }]; },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Frame-Options', value: 'SAMEORIGIN' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
        ],
      },
    ];
  },
};
