FROM node:24-alpine AS base
WORKDIR /frontend
COPY package.json package-lock.json ./
RUN npm ci
COPY . ./

FROM base AS build
RUN npm run build

FROM base AS test
CMD ["sh", "-c", "npm run check && npm run test:run"]

FROM node:20-slim AS e2e
WORKDIR /frontend
COPY package.json package-lock.json ./
RUN npm ci
RUN --mount=type=cache,target=/root/.cache/ms-playwright \
    npx playwright install --with-deps chromium && \
    mkdir -p /opt/ms-playwright && \
    cp -a /root/.cache/ms-playwright/. /opt/ms-playwright/
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
COPY . ./
CMD ["npm", "run", "e2e"]
