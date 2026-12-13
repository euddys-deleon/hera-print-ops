FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
ARG HERA_API_URL=http://api:8000
ENV HERA_API_URL=$HERA_API_URL
RUN npm ci
COPY . .
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app ./
USER node
EXPOSE 3000
CMD ["npx", "next", "start", "-p", "3000"]
