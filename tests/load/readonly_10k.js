import http from 'k6/http';
import { check, sleep } from 'k6';
import { requireStagingUrl } from './phase7_safety.js';

const frontendBase = requireStagingUrl(__ENV.FRONTEND_BASE_URL, 'FRONTEND_BASE_URL', 'https:');
const apiBase = requireStagingUrl(__ENV.API_BASE_URL, 'API_BASE_URL', 'https:');

if (!frontendBase || !apiBase) {
  throw new Error('Set FRONTEND_BASE_URL and API_BASE_URL to the authorized test environment before running.');
}

export const options = {
  stages: [
    { duration: '2m', target: 1000 },
    { duration: '3m', target: 5000 },
    { duration: '5m', target: 10000 },
    { duration: '2m', target: 10000 },
    { duration: '2m', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<2000', 'p(99)<5000'],
  },
  discardResponseBodies: true,
};

const routes = [
  { url: `${frontendBase}/`, name: 'frontend_home' },
  { url: `${frontendBase}/images/games/wingo.png`, name: 'frontend_game_image' },
  { url: `${apiBase}/health`, name: 'api_health' },
  { url: `${apiBase}/api/v1/lottery/history?gameType=wingo_1min&limit=10`, name: 'lottery_history' },
  { url: `${apiBase}/api/cricket/matches?category=ALL`, name: 'cricket_matches' },
];

export default function () {
  // Spread each user's read request across frontend assets and backend endpoints.
  const route = routes[Math.floor(Math.random() * routes.length)];
  const response = http.get(route.url, {
    tags: { name: route.name },
    timeout: '20s',
  });
  check(response, {
    [`${route.name} responds successfully`]: (res) => res.status >= 200 && res.status < 400,
  });
  // Match the frontend's approximate five-second refresh cadence.
  sleep(5);
}
