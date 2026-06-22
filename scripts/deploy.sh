#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Agent Flow Container — Deploy to 1.14.158.173
# ============================================================
# Usage: ./scripts/deploy.sh
# Uses rsync to push code directly (server has no GitHub access)

SERVER_HOST="1.14.158.173"
SERVER_USER="root"
SERVER_PATH="/root/agentFlowContainer"
COMPOSE_FILE="docker-compose.server.yml"

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "=== 1. Push shared-ui submodule to GitHub ==="
cd "$REPO_ROOT/packages/shared-ui"
git push origin main 2>&1 || echo "  (already up to date)"

echo ""
echo "=== 2. Rsync code to server ==="
cd "$REPO_ROOT"
rsync -avz --delete \
  --exclude '.git' \
  --exclude '.env' \
  --exclude 'node_modules/' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.venv/' \
  --exclude '.output/' \
  --exclude 'out/' \
  --exclude 'dist/' \
  --exclude '.nuxt/' \
  --exclude '*.egg-info/' \
  --exclude '.claude/' \
  --exclude '.worktrees/' \
  --exclude '.pnpm-store/' \
  --exclude '.agentflow/' \
  --exclude 'fe/packages/' \
  --exclude 'fe/pnpm-workspace.yaml' \
  ./ "${SERVER_USER}@${SERVER_HOST}:/root/agentFlowContainer/"

echo ""
echo "=== 3. Init shared-ui submodule on server (if needed) ==="
ssh "${SERVER_USER}@${SERVER_HOST}" <<'ENDSSH'
set -e
cd /root/agentFlowContainer

# Initialize shared-ui submodule as a regular directory from the rsync'ed files
# (server can't clone from GitHub, but rsync already copied the content)
if [ -d packages/shared-ui/src ]; then
  # Rsync already delivered the submodule content — mark it as valid
  if [ ! -f packages/shared-ui/.git ]; then
    echo "  → shared-ui content delivered via rsync (OK)"
  fi
fi

echo ""
echo "=== 4. Prep fe build context ==="
# fe Docker build needs shared-ui accessible and a valid lockfile
# Copy shared-ui into fe build context
mkdir -p /root/agentFlowContainer/fe/packages
rm -rf /root/agentFlowContainer/fe/packages/shared-ui
cp -r /root/agentFlowContainer/packages/shared-ui /root/agentFlowContainer/fe/packages/shared-ui
# Rewrite Dockerfile: COPY all files BEFORE pnpm install so workspace + shared-ui are visible
cat > /root/agentFlowContainer/fe/Dockerfile.prod <<'DEOF'
FROM node:20-slim AS builder

WORKDIR /app

RUN npm install -g pnpm@9

COPY . .

ARG NUXT_PUBLIC_API_BASE=http://localhost:8000
ARG NUXT_PUBLIC_DEFAULT_FLOW_ID=default
ENV NUXT_PUBLIC_API_BASE=$NUXT_PUBLIC_API_BASE
ENV NUXT_PUBLIC_DEFAULT_FLOW_ID=$NUXT_PUBLIC_DEFAULT_FLOW_ID

RUN pnpm install --no-frozen-lockfile
RUN pnpm build

FROM node:20-slim

WORKDIR /app

COPY --from=builder /app/.output ./.output

ENV PORT=3000
ENV HOST=0.0.0.0
EXPOSE 3000

CMD ["node", ".output/server/index.mjs"]
DEOF
# Create standalone workspace config so workspace:* resolves
cat > /root/agentFlowContainer/fe/pnpm-workspace.yaml <<'WSEOF'
packages:
  - "."
  - "packages/shared-ui"
WSEOF

echo ""
echo "=== 5. Rebuild & restart api + fe ==="
docker compose -f docker-compose.server.yml up -d --build api fe

echo "  → wait for containers..."
sleep 8

echo "  → health check"
curl -s http://localhost:8000/health && echo "  ✓ backend healthy" || echo "  ⚠ backend health check failed"
curl -s -o /dev/null -w "  fe HTTP %{http_code}" http://localhost:3000/ && echo "" || echo "  ⚠ fe check failed"

echo ""
echo "=== containers ==="
docker compose -f docker-compose.server.yml ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}"
ENDSSH

echo ""
echo "=== Deploy complete ==="
echo "  Backend:  http://${SERVER_HOST}:8000"
echo "  Frontend: http://${SERVER_HOST}:3000"
