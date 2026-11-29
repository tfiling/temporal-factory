FROM node:24-trixie-slim AS node

FROM python:3.12-slim

# Node 24 from the official image (Debian's nodejs is 20); npm and corepack come with it.
COPY --from=node /usr/local/bin/node /usr/local/bin/
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && ln -s ../lib/node_modules/corepack/dist/corepack.js /usr/local/bin/corepack

# pnpm cached at build (shared, no download prompt); a repo pinning another version still gets it on demand.
ENV COREPACK_HOME=/usr/local/share/corepack COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN apt-get update \
    && apt-get install -y --no-install-recommends git gh ca-certificates bash \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @anthropic-ai/claude-code \
    && corepack enable \
    && corepack install -g pnpm@12.23.0 && pnpm -v && chmod -R a+rX "$COREPACK_HOME"

# Target repo E2E (barav-logistics): Chromium and its libraries. Keep the version equal to the repo's
# @playwright/test so the browser revision matches.
ARG PLAYWRIGHT_VERSION=1.65.1
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps chromium \
    && chmod -R a+rX /ms-playwright && rm -rf /var/lib/apt/lists/* /root/.npm

# Claude Code refuses bypassPermissions as root.
RUN useradd -m -u 1000 factory && mkdir /app /data && chown factory /app /data
WORKDIR /app

COPY pyproject.toml checks.sh entrypoint.sh ./
COPY factory ./factory
COPY tests ./tests
RUN pip install --no-cache-dir -e ".[dev]"

# Last, so a new version doesn't invalidate the layers above.
ARG FACTORY_VERSION=unknown
ENV FACTORY_VERSION=$FACTORY_VERSION

USER factory
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "-m", "factory.worker"]
