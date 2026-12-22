# syntax=docker/dockerfile:1

FROM node:24-alpine AS base
ENV PNPM_HOME=/pnpm \
    NEXT_TELEMETRY_DISABLED=1
RUN corepack enable
WORKDIR /app


# Dependencies from the lockfile only, so this layer is reused when only the source changes.
FROM base AS deps
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,id=pnpm,target=/pnpm/store \
    pnpm install --frozen-lockfile


# Build: `output: "standalone"` emits a minimal server with only the files it needs.
# API_URL is not needed here; the server reads it per request at runtime.
FROM base AS build
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN pnpm build


# Run: standalone server and static assets only, as the image's non-root `node` user.
FROM node:24-alpine AS run
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /app
# CVE-2026-124709: the base image still ships OpenSSL 3.5.9-r0. Drop this once it ships r2.
RUN apk upgrade --no-cache libcrypto3 libssl3 busybox busybox-binsh ssl_client
# The server needs only `node`: drop the package managers the base image ships (npm, corepack), so
# their bundled packages are not in the image or its scan.
RUN rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack

COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public

# Numeric (the image's `node` user), so Kubernetes can check runAsNonRoot (R4-3).
USER 1000:1000
EXPOSE 3000
CMD ["node", "server.js"]
