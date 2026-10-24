# Multi-stage build: install + build in one image, run only the standalone output in a slim one.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# NEXT_PUBLIC_* values are baked into the browser bundle at build time, so they are build args.
# The browser (not the container) calls the API, hence localhost and not the compose service name.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
# Cloud deployment: build with NEXT_PUBLIC_API_URL="" – the browser then uses "/api" on the same domain,
# and app/api/[...path]/route.ts forwards to BACKEND_URL (set when the container runs, not at build time).
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
