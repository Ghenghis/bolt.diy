# EMERGENCY FIX - Bolt.diy VPS Deployment

## Current Problem
- **DNS Record Missing**: No "bolt" subdomain in Cloudflare
- **SSL Certificates**: Not uploaded to VPS
- **Deployment**: Never actually executed

## IMMEDIATE ACTIONS REQUIRED

### 1. CREATE CLOUDFLARE DNS RECORD (Do This First!)

From your Cloudflare screenshot, I can see you have many subdomains but **NO "bolt" record**.

**Add this DNS record:**

```
Type: A
Name: bolt
IPv4 Address: 187.77.30.206
Proxy Status: Proxied (orange cloud)
TTL: Auto
```

**Screenshot shows your current records - add a new one:**
- Click "Add Record"
- Fill in the values above
- Click Save

### 2. CONFIGURE CLOUDFLARE SSL

**SSL/TLS > Overview:**
- Set encryption mode to **Full (strict)**

**SSL/TLS > Edge Certificates:**
- Enable "Always Use HTTPS"
- Enable "Automatic HTTPS Rewrites"

### 3. GET CLOUDFLARE ORIGIN CERTIFICATES

**SSL/TLS > Origin Server:**
1. Click "Create Certificate"
2. Select:
   - Let Cloudflare generate private key and CSR: **RSA**
   - Hostnames:
     - `bolt.daveai.tech`
     - `*.bolt.daveai.tech`
   - Certificate Validity: **15 years**
3. Click Create
4. Download both files:
   - `cloudflare-origin.pem` (certificate)
   - `cloudflare-origin.key` (private key)

### 4. UPLOAD CERTIFICATES TO VPS

Open PowerShell and run:

```powershell
# Create SSL directory on VPS
ssh root@187.77.30.206 "mkdir -p /etc/nginx/ssl/daveai.tech"

# Upload certificates (update paths to where you downloaded them)
scp C:\Users\Admin\Downloads\cloudflare-origin.pem root@187.77.30.206:/etc/nginx/ssl/daveai.tech/
scp C:\Users\Admin\Downloads\cloudflare-origin.key root@187.77.30.206:/etc/nginx/ssl/daveai.tech/

# Set permissions
ssh root@187.77.30.206 "chmod 600 /etc/nginx/ssl/daveai.tech/cloudflare-origin.key"
```

### 5. DEPLOY BOLT.DIY TO VPS

**Option A - Run the fix script (interactive):**
```powershell
cd G:\Github\Bolt.DIY
.\FIX-DEPLOYMENT.ps1
```

**Option B - Manual deployment commands:**

```powershell
# 1. Create archive and upload
$env:TEMP
$dir = "G:\Github\Bolt.DIY"
cd $dir
tar -czf $env:TEMP\bolt-deploy.tar.gz --exclude='node_modules' --exclude='.git' --exclude='build' --exclude='dist' .

# Upload to VPS
scp $env:TEMP\bolt-deploy.tar.gz root@187.77.30.206:/root/bolt.diy/

# 2. Extract on VPS
ssh root@187.77.30.206 "cd /root/bolt.diy && tar -xzf bolt-deploy.tar.gz && rm bolt-deploy.tar.gz"

# 3. Copy .env
scp G:\Github\Bolt.DIY\.env root@187.77.30.206:/root/bolt.diy/.env.vps

# 4. Run deployment
ssh root@187.77.30.206 "cd /root/bolt.diy && chmod +x deployment/deploy-to-vps.sh && ./deployment/deploy-to-vps.sh"
```

### 6. VERIFY DEPLOYMENT

```powershell
# Check container status
ssh root@187.77.30.206 "docker ps | grep bolt"

# View logs
ssh root@187.77.30.206 "cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml logs -f"

# Test locally on VPS
ssh root@187.77.30.206 "curl -s http://localhost:5173 | head"
```

### 7. TEST FROM BROWSER

Once DNS propagates (5-10 minutes):
- Open: https://bolt.daveai.tech

## QUICK CHECKLIST

- [ ] Cloudflare DNS A record: bolt → 187.77.30.206 (Proxied)
- [ ] Cloudflare SSL mode: Full (strict)
- [ ] Origin certificates created and downloaded
- [ ] Certificates uploaded to /etc/nginx/ssl/daveai.tech/
- [ ] Bolt.diy files uploaded to /root/bolt.diy/
- [ ] .env.vps file created with API keys
- [ ] Deployment script executed
- [ ] Container running (docker ps shows bolt-diy-vps)
- [ ] Website accessible at https://bolt.daveai.tech

## VERIFY EACH STEP

### Check DNS:
```powershell
nslookup bolt.daveai.tech
# Should return: 187.77.30.206 (or Cloudflare proxy IPs)
```

### Check SSL on VPS:
```bash
# SSH to VPS and check certificates
ls -la /etc/nginx/ssl/daveai.tech/
openssl x509 -in /etc/nginx/ssl/daveai.tech/cloudflare-origin.pem -text -noout | head
```

### Check Nginx:
```bash
# On VPS
nginx -t
systemctl status nginx
```

### Check Docker:
```bash
# On VPS
docker ps
docker-compose -f /root/bolt.diy/docker-compose.vps.yaml ps
```

## TROUBLESHOOTING

### Error 526 - Invalid SSL Certificate
**Cause**: Origin certificates not uploaded or wrong
**Fix**: Upload correct certificates from Cloudflare Origin Server

### Error 521 - Web Server Down
**Cause**: Nginx not running or container not started
**Fix**:
```bash
ssh root@187.77.30.206 "systemctl start nginx && cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml up -d"
```

### DNS Not Resolving
**Cause**: DNS record not created or not propagated
**Fix**: Wait 5-10 minutes after creating DNS record

### Connection Refused
**Cause**: Firewall blocking port 443
**Fix**:
```bash
ssh root@187.77.30.206 "ufw allow 443 && ufw allow 80"
```

## COMMANDS REFERENCE

```powershell
# Quick SSH
ssh root@187.77.30.206

# Restart everything
ssh root@187.77.30.206 "cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml restart && systemctl restart nginx"

# View all logs
ssh root@187.77.30.206 "cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml logs -f"

# Update deployment
ssh root@187.77.30.206 "cd /root/bolt.diy && git pull && docker-compose -f docker-compose.vps.yaml up -d --build"

# Destroy and recreate
ssh root@187.77.30.206 "cd /root/bolt.diy && docker-compose -f docker-compose.vps.yaml down && docker-compose -f docker-compose.vps.yaml up -d --build"
```

---
**Last Updated**: 2026-05-30
**VPS**: 187.77.30.206
**Domain**: bolt.daveai.tech
