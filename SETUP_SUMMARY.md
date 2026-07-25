# Bolt.diy Setup Summary - Local + VPS

## Overview
Complete Bolt.diy setup with:
- **Local Development**: Docker on Windows (localhost:5173)
- **VPS Production**: Deployed to DaveAI VPS (bolt.daveai.tech)
- **Providers**: MiniMax HighSpeed 2.7 + DeepSeek V4

## Files Created

### Configuration Files
| File | Purpose |
|------|---------|
| `.env` | Local API keys (MiniMax + DeepSeek) |
| `.env.vps.example` | VPS environment template |
| `docker-compose.minimax-deepseek.yaml` | Local Docker config |
| `docker-compose.vps.yaml` | VPS Docker config with persistence |

### Launch Scripts
| File | Purpose |
|------|---------|
| `Launch-BoltDIY.ps1` | Launch local Docker container |
| `Launch-BoltDIY.bat` | Batch file launcher (local) |
| `Deploy-To-VPS.ps1` | Deploy to VPS script |
| `Create-DesktopShortcut.ps1` | Create desktop shortcuts |
| `Setup-Complete.ps1` | Complete setup wizard |

### Deployment Files (`deployment/`)
| File | Purpose |
|------|---------|
| `deploy-to-vps.sh` | VPS deployment bash script |
| `nginx-bolt.daveai.tech.conf` | Nginx reverse proxy config |
| `CLOUDFLARE_SETUP.md` | Cloudflare DNS + SSL guide |

### Documentation
| File | Purpose |
|------|---------|
| `DOCKER_SETUP_README.md` | Local Docker setup guide |
| `VPS_DEPLOYMENT_GUIDE.md` | VPS deployment documentation |
| `SETUP_SUMMARY.md` | This file |

## Quick Start

### 1. Add API Keys

Edit `G:\Github\Bolt.DIY\.env`:
```env
DEEPSEEK_API_KEY=your_actual_deepseek_key
OPENAI_LIKE_API_KEY=your_actual_minimax_key
```

Get keys from:
- DeepSeek: https://platform.deepseek.com/api_keys
- MiniMax: https://www.minimaxi.com/user-center/basic-information/interface-key

### 2. Local Development

```powershell
# Launch locally
.\Launch-BoltDIY.ps1
```

Or double-click **"Bolt.diy (Local)"** on Desktop

Access: http://localhost:5173

### 3. VPS Deployment

#### Prerequisites
1. **Cloudflare DNS**:
   - A record: `bolt` → `187.77.30.206` (Proxied)
   - SSL Mode: Full (strict)

2. **VPS SSL Certificates**:
   ```bash
   # On VPS
   mkdir -p /etc/nginx/ssl/daveai.tech
   # Upload Cloudflare Origin certificates
   ```

#### Deploy
```powershell
# From local machine
.\Deploy-To-VPS.ps1 -FirstDeploy
```

Or double-click **"Bolt.diy Deploy to VPS"** on Desktop

Access: https://bolt.daveai.tech

## Architecture

### Local Development
```
Windows (Docker Desktop)
  ↓
Docker Container (bolt-diy)
  ↓
http://localhost:5173
```

### VPS Production
```
Internet
  ↓
Cloudflare (*.daveai.tech)
  ↓ (SSL)
Nginx (443)
  ↓
Docker Container (bolt-diy-vps)
  ↓
Persistent Volumes (projects, data, postgres)
```

## Data Persistence

### Local
- Projects: Bind-mounted to container
- Ephemeral (reset on container rebuild)

### VPS
- **bolt-diy-projects**: User projects
- **bolt-diy-data**: Application data
- **bolt-diy-postgres**: Database
- Persists across restarts and updates

## Management Commands

### Local
```powershell
# Launch
.\Launch-BoltDIY.ps1

# Stop
docker-compose -f docker-compose.minimax-deepseek.yaml down

# View logs
docker-compose -f docker-compose.minimax-deepseek.yaml logs -f
```

### VPS
```bash
# SSH to VPS
ssh root@187.77.30.206

# View logs
docker-compose -f docker-compose.vps.yaml logs -f

# Restart
docker-compose -f docker-compose.vps.yaml restart

# Update
git pull && docker-compose -f docker-compose.vps.yaml up -d --build
```

## Troubleshooting

### Local Issues
- **Docker not running**: Start Docker Desktop
- **Port 5173 in use**: Change port in docker-compose file
- **Build fails**: Clear Docker cache with `docker system prune -a`

### VPS Issues
- **SSL errors**: Check Cloudflare origin certificates
- **DNS not resolving**: Verify Cloudflare A record
- **Container won't start**: Check logs with `docker-compose logs`

## Security

- API keys stored in `.env` (not committed to git)
- VPS uses Cloudflare SSL (Full strict)
- Origin certificates for VPS ↔ Cloudflare
- PostgreSQL password in `.env.vps`

## Next Steps

1. ✅ Add API keys to `.env`
2. ✅ Test local development: `.\u200bLaunch-BoltDIY.ps1`
3. ⬜ Setup Cloudflare DNS for bolt.daveai.tech
4. ⬜ Upload SSL certificates to VPS
5. ⬜ Deploy to VPS: `.​​Deploy-To-VPS.ps1 -FirstDeploy`
6. ⬜ Access production: https://bolt.daveai.tech

## Support

- **Local**: Check `DOCKER_SETUP_README.md`
- **VPS**: Check `VPS_DEPLOYMENT_GUIDE.md`
- **Cloudflare**: Check `deployment/CLOUDFLARE_SETUP.md`
- **Bolt.diy**: https://github.com/stackblitz-labs/bolt.diy

---

**Setup completed at**: $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")
**Project**: G:\Github\Bolt.DIY
**VPS**: 187.77.30.206 (DaveAI VPS)
**Domain**: bolt.daveai.tech
