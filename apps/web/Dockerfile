FROM node:24-alpine AS build
WORKDIR /workspace
RUN corepack enable
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY patches patches
COPY apps/web/package.json apps/web/package.json
COPY tools/lint/package.json tools/lint/package.json
COPY tools/browser-smoke/package.json tools/browser-smoke/package.json
RUN pnpm install --frozen-lockfile
COPY apps/web apps/web
COPY tools/lint tools/lint
ARG API_URL=http://api:8765
ENV API_URL=$API_URL NEXT_TELEMETRY_DISABLED=1
RUN pnpm build
FROM node:24-alpine
WORKDIR /workspace
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /workspace/apps/web/.next/standalone /workspace
COPY --from=build --chown=node:node /workspace/apps/web/.next/static /workspace/apps/web/.next/static
COPY --from=build --chown=node:node /workspace/apps/web/public /workspace/apps/web/public
USER node
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
