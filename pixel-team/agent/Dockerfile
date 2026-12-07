FROM node:22-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends git python3 python3-pytest ripgrep ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @anthropic-ai/claude-code \
    && npm cache clean --force
USER node
WORKDIR /work
