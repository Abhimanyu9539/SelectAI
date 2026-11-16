# Build. next.config.ts is read here, so the API address in the rewrites is fixed at build time.
FROM node:20 AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG API_ORIGIN
ENV API_ORIGIN=$API_ORIGIN
RUN npm run build

# Run: only the standalone server, plus the static files it serves but doesn't copy itself.
FROM node:20-slim
WORKDIR /app
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
