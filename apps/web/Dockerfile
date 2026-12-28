FROM node:22-alpine

WORKDIR /srv
COPY package.json package-lock.json* ./
RUN npm ci || npm install
COPY . .
ARG API_URL=http://127.0.0.1:8000
RUN npm run build

EXPOSE 3000
CMD ["npm", "run", "start"]
