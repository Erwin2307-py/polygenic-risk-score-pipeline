/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  experimental: {
    serverActions: {
      bodySizeLimit: '200mb',
    },
  },
  // Allow large file uploads through API routes
  api: {
    bodyParser: {
      sizeLimit: '200mb',
    },
  },
}

module.exports = nextConfig
