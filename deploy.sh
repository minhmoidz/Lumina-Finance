#!/bin/bash
# ╔══════════════════════════════════════════════════════════════╗
# ║  LUMINA FINANCE — One-click Deploy Script                  ║
# ║  Usage: ./deploy.sh                                        ║
# ╚══════════════════════════════════════════════════════════════╝

set -e

echo "🚀 Lumina Finance — Deploying..."

# 1. Add all changes
git add -A

# 2. Commit with timestamp
TIMESTAMP=$(date +"%Y-%m-%d %H:%M")
git commit -m "🚀 Deploy: $TIMESTAMP" --allow-empty

# 3. Push to GitHub → Render auto-deploys
git push origin main

echo ""
echo "✅ Code pushed to GitHub!"
echo "⏳ Render.com is now building and deploying automatically..."
echo "📊 Monitor at: https://dashboard.render.com"
echo ""
