module.exports = {
  apps: [
    {
      name: 'daveai-diy',
      script: 'server.js',
      cwd: '/opt/daveai-subdomain-suite',
      env: { NODE_ENV: 'production', SERVICE_ID: 'diy', PORT: '3300' },
      max_memory_restart: '160M',
      restart_delay: 2000
    },
    {
      name: 'daveai-dev',
      script: 'server.js',
      cwd: '/opt/daveai-subdomain-suite',
      env: { NODE_ENV: 'production', SERVICE_ID: 'dev', PORT: '3398' },
      max_memory_restart: '160M',
      restart_delay: 2000
    },
    {
      name: 'daveai-staging',
      script: 'server.js',
      cwd: '/opt/daveai-subdomain-suite',
      env: { NODE_ENV: 'production', SERVICE_ID: 'staging', PORT: '3399' },
      max_memory_restart: '160M',
      restart_delay: 2000
    },
    {
      name: 'daveai-fleet',
      script: 'server.js',
      cwd: '/opt/daveai-subdomain-suite',
      env: { NODE_ENV: 'production', SERVICE_ID: 'fleet', PORT: '3400' },
      max_memory_restart: '180M',
      restart_delay: 2000
    },
    {
      name: 'daveai-ws',
      script: 'server.js',
      cwd: '/opt/daveai-subdomain-suite',
      env: { NODE_ENV: 'production', SERVICE_ID: 'ws', PORT: '3401' },
      max_memory_restart: '160M',
      restart_delay: 2000
    },
    {
      name: 'daveai-hermes3d',
      script: 'server.js',
      cwd: '/opt/daveai-subdomain-suite',
      env: { NODE_ENV: 'production', SERVICE_ID: 'hermes3d', PORT: '3600' },
      max_memory_restart: '160M',
      restart_delay: 2000
    }
  ]
};
