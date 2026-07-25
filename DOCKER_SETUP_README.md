# Bolt.diy Docker Setup - MiniMax + DeepSeek

This directory contains a Docker-based setup for Bolt.diy configured specifically for **MiniMax HighSpeed 2.7** and **DeepSeek V4** API providers.

## Quick Start

### 1. Configure API Keys

Edit the `.env` file and add your actual API keys:

```env
# DeepSeek API Key (from https://platform.deepseek.com/api_keys)
DEEPSEEK_API_KEY=your_actual_deepseek_key_here

# MiniMax API Key (from https://www.minimaxi.com/user-center/basic-information/interface-key)
OPENAI_LIKE_API_KEY=your_actual_minimax_key_here
```

### 2. Launch Bolt.diy

**Option 1: Desktop Shortcut**
- Double-click the "Bolt.diy (Docker)" shortcut on your desktop

**Option 2: PowerShell Script**
```powershell
.\Launch-BoltDIY.ps1
```

**Option 3: Batch File**
```cmd
Launch-BoltDIY.bat
```

**Option 4: Manual Docker**
```bash
docker-compose -f docker-compose.minimax-deepseek.yaml up -d --build
```

### 3. Access Bolt.diy

Once running, open your browser to:
- **URL**: http://localhost:5173

## Configuration Details

### Supported Models

**DeepSeek:**
- `deepseek-coder` - Optimized for coding tasks
- `deepseek-chat` - General chat model
- `deepseek-reasoner` - Reasoning tasks
- `deepseek-v3.2` - Latest coding + tool use
- `deepseek-v3.2-speciale` - High-compute variant

**MiniMax (via OpenAI-compatible API):**
- `MiniMax-M2.7-highspeed` - High-speed inference
- `MiniMax-Text-01` - Text generation model

### Environment Variables

The `.env` file contains:
- `DEEPSEEK_API_KEY` - Your DeepSeek API key
- `OPENAI_LIKE_API_KEY` - Your MiniMax API key
- `OPENAI_LIKE_API_BASE_URL` - MiniMax API endpoint (https://api.minimaxi.chat/v1)
- `OPENAI_LIKE_API_MODELS` - Comma-separated list of MiniMax models

## Managing the Container

### Stop the Container
```bash
docker-compose -f docker-compose.minimax-deepseek.yaml down
```

### View Logs
```bash
docker-compose -f docker-compose.minimax-deepseek.yaml logs -f
```

### Rebuild (after code changes)
```bash
docker-compose -f docker-compose.minimax-deepseek.yaml up -d --build
```

### Check Container Status
```bash
docker ps --filter "name=bolt-diy"
```

## Troubleshooting

### Docker Not Running
If you see "Docker is not running", start Docker Desktop first and wait for it to fully initialize.

### API Key Errors
If you see authentication errors in the logs:
1. Verify your API keys are correctly set in `.env`
2. Ensure keys don't have placeholder text like "your_key_here"
3. Restart the container after updating `.env`

### Port Already in Use
If port 5173 is already in use:
1. Edit `docker-compose.minimax-deepseek.yaml`
2. Change the port mapping (e.g., `'8080:5173'`)
3. Access via the new port (e.g., http://localhost:8080)

### Build Failures
If the Docker build fails:
1. Ensure you have sufficient disk space
2. Try clearing Docker build cache: `docker system prune -a`
3. Run the build again

## Files Overview

| File | Purpose |
|------|---------|
| `.env` | API keys and configuration |
| `docker-compose.minimax-deepseek.yaml` | Docker Compose configuration |
| `Launch-BoltDIY.ps1` | PowerShell launcher script |
| `Launch-BoltDIY.bat` | Batch file launcher |
| `Create-DesktopShortcut.ps1` | Creates desktop shortcut |
| `DOCKER_SETUP_README.md` | This documentation |

## Updating Bolt.diy

To update to the latest version:
1. Pull latest changes: `git pull`
2. Rebuild the container: `docker-compose -f docker-compose.minimax-deepseek.yaml up -d --build --force-recreate`

## Support

- [Bolt.diy GitHub](https://github.com/stackblitz-labs/bolt.diy)
- [DeepSeek API Docs](https://platform.deepseek.com/)
- [MiniMax API Docs](https://www.minimaxi.com/)
