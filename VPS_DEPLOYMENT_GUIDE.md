# Bolt.diy VPS Deployment Guide

Complete guide for deploying Bolt.diy to your DaveAI VPS (bolt.daveai.tech) while maintaining a local development version.

## Architecture Overview

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Local Dev     │     │   Cloudflare     │     │   DaveAI VPS    │
│   (Docker)      │────▶│   (*.daveai.tech)│────▶│  (bolt.daveai)  │
│  localhost:5173 │     │   SSL + Proxy      │     │   Port 5173     │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                              │
                              ▼
                    ┌──────────────────┐
                    │  Your Computer   │
                    │  Access via HTTPS│
                    └──────────────────┘
```

## Quick Start

### 1. Local Development Setup (Already Done)

Your local Docker setup is ready. Just add API keys to `.env` and run:

```powershell
# Local development
.\Launch-BoltDIY.ps1
```

Access at: http://localhost:5173

### 2. VPS Deployment

#### Prerequisites on VPS

The deployment script will auto-install these if missing:
- Docker & Docker Compose
- Nginx
- Git

#### Step 1: Configure Environment

Edit `.env` file and add your API keys:

```env
# DeepSeek API Key
DEEPSEEK_API_KEY=your_deepseek_api_key_here

# MiniMax API Key
OPENAI_LIKE_API_KEY=your-actual-minimax-key
```

#### Step 2: Deploy to VPS

From your local machine, run:

```powershell
# First deployment (interactive)
.\Deploy-To-VPS.ps1 -FirstDeploy

# Subsequent updates
.\Deploy-To-VPS.ps1
```

Or manually via SSH:

```bash
# SSH to VPS
ssh root@187.77.30.206

# Navigate to app directory
cd /root/bolt.diy

# Run deployment
chmod +x deployment/deploy-to-vps.sh
./deployment/deploy-to-vps.sh
```

### 3. Cloudflare DNS Setup

In Cloudflare Dashboard:

1. **Add DNS Record:**
   - Type: A
   - Name: bolt
   - Content: 187.77.30.206
   - Proxy Status: Proxied (orange cloud)
   - TTL: Auto

2. **SSL/TLS Settings:**
   - Mode: Full (strict)
   - Always Use HTTPS: ON
   - Automatic HTTPS Rewrites: ON

3. **Origin Certificates:**
   - Go to SSL/TLS > Origin Server
   - Create Certificate
   - Copy certificate to `/etc/nginx/ssl/daveai.tech/cloudflare-origin.pem`
   - Copy private key to `/etc/nginx/ssl/daveai.tech/cloudflare-origin.key`

## File Structure

```
G:\Github\Bolt.DIY\
├── .env                              # Local API keys
├── .env.vps.example                  # VPS environment template
├── docker-compose.minimax-deepseek.yaml  # Local Docker config
├── docker-compose.vps.yaml           # VPS Docker config
├── Launch-BoltDIY.ps1                # Local launcher
├── Deploy-To-VPS.ps1                 # VPS deployment script
├── deployment\
│   ├── deploy-to-vps.sh              # VPS deployment script
│   ├── nginx-bolt.daveai.tech.conf  # Nginx configuration
│   └── ...
└── VPS_DEPLOYMENT_GUIDE.md           # This guide
```

## Environment Configuration

### Local (.env)
```env
DEEPSEEK_API_KEY=your_key
OPENAI_LIKE_API_KEY=your_minimax_key
OPENAI_LIKE_API_BASE_URL=https://api.minimaxi.chat/v1
OPENAI_LIKE_API_MODELS=MiniMax-M2.7-highspeed:64000
NODE_ENV=production
PORT=5173
```

### VPS (.env.vps)
Same as local plus:
```env
VITE_PUBLIC_APP_URL=https://bolt.daveai.tech
POSTGRES_USER=boltdiy
POSTGRES_PASSWORD=secure_password
POSTGRES_DB=boltdiy
```

## Data Persistence

### Local Development
- Projects stored in bind-mounted volumes
- Data persists in `./projects` directory

### VPS Production
- Projects stored in Docker named volumes:
  - `bolt-diy-projects` - User projects
  - `bolt-diy-data` - Application data
  - `bolt-diy-postgres` - Database
- Volumes persist across container restarts
- To backup: `docker volume backup`

## VPS Management Commands

```bash
# View logs
ssh root@187.77.30.206 'cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml logs -f'

# Restart
ssh root@187.77.30.206 'cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml restart'

# Stop
ssh root@187.77.30.206 'cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml down'

# Update to latest
ssh root@187.77.30.206 'cd /root/bolt.diy && git pull && docker-compose -f docker-compose.vps.yaml up -d --build'

# Shell access
ssh root@187.77.30.206
cd /root/bolt.diy
docker-compose -f docker-compose.vps.yaml exec bolt-diy sh
```

## Troubleshooting

### VPS Issues

**Container won't start:**
```bash
# Check logs
docker-compose -f docker-compose.vps.yaml logs

# Check if ports are available
netstat -tlnp | grep 5173
```

**SSL Certificate Issues:**
```bash
# Test SSL configuration
openssl s_client -connect bolt.daveai.tech:443

# Check certificate files
ls -la /etc/nginx/ssl/daveai.tech/
```

**Nginx errors:**
```bash
# Test nginx config
nginx -t

# Check nginx error logs
tail -f /var/log/nginx/bolt.daveai.tech-error.log
```

### Cloudflare Issues

**DNS not resolving:**
```bash
# Check DNS propagation
dig bolt.daveai.tech
nslookup bolt.daveai.tech
```

**SSL/TLS errors:**
- Verify Cloudflare SSL mode is "Full (strict)"
- Check origin certificates are correctly installed
- Verify certificate is not expired

### Local Issues

**Port already in use:**
```powershell
# Find process using port 5173
Get-Process -Id (Get-NetTCPConnection -LocalPort 5173).OwningProcess

# Kill process
Stop-Process -Id <PID>
```

## Security Considerations

1. **API Keys**: Never commit `.env` or `.env.vps` files to git
2. **SSL**: Always use HTTPS in production (Cloudflare handles this)
3. **Firewall**: VPS should only expose ports 80, 443, and 22 (SSH)
4. **Updates**: Regularly update Docker images and system packages

## Backup Strategy

### Backup VPS Data
```bash
# Backup Docker volumes
ssh root@187.77.30.206 '
  cd /root/bolt.diy
  docker run --rm -v bolt-diy-projects:/data -v $(pwd):/backup alpine tar czf /backup/projects-backup.tar.gz -C /data .
'

# Download backup
scp root@187.77.30.206:/root/bolt.diy/projects-backup.tar.gz .
```

### Restore Data
```bash
# Upload and restore
scp projects-backup.tar.gz root@187.77.30.206:/root/bolt.diy/
ssh root@187.77.30.206 '
  cd /root/bolt.diy
  docker run --rm -v bolt-diy-projects:/data -v $(pwd):/backup alpine sh -c "cd /data && tar xzf /backup/projects-backup.tar.gz"
'
```

## Updating Bolt.diy

### Local Update
```powershell
git pull
.\Launch-BoltDIY.ps1
```

### VPS Update
```powershell
# From local machine
.\Deploy-To-VPS.ps1

# Or via SSH
ssh root@187.77.30.206 'cd /root/bolt.diy && git pull && docker-compose -f docker-compose.vps.yaml up -d --build'
```

## Support

- **Bolt.diy GitHub**: https://github.com/stackblitz-labs/bolt.diy
- **VPS**: DaveAI VPS (187.77.30.206)
- **Domain**: bolt.daveai.tech (via Cloudflare)
