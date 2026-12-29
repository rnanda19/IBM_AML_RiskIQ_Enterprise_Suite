// k6 load test for one AML RiskIQ scoring service - run by CI on every pull request against the real container.
//   docker run --rm -i --network host -e BASE_URL=http://127.0.0.1:8000 -e API_KEY=... -e RATE=100 \
//     grafana/k6 run - < loadtest/score_load.js
// Load: a constant RATE requests per second for DURATION (default 60 s) against /score of ONE container with ONE
// worker. The request body is built from the service's own OpenAPI schema (synthetic values, no customer data);
// BP3 cycles through real account keys from its lookup plus an unknown key. The test FAILS unless
// p95 latency < 50 ms (the alerting objective), < 1% errors and > 99% of checks pass.
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const KEY = __ENV.API_KEY || '';
const RATE = parseInt(__ENV.RATE || '100');
const SERVICE = __ENV.SERVICE || 'bp1';
const BP3_KEYS = ['020|800104D70', '03196|800107150', 'unknown|000000000'];

export const options = {
  scenarios: {
    scoring: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: __ENV.DURATION || '60s',
      preAllocatedVUs: 50,
      maxVUs: 200,
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<50'],
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  if (SERVICE === 'bp3') return { fields: [] };
  const schema = http.get(`${BASE}/openapi.json`).json();
  return { fields: schema.components.schemas.TxnFeatures.required };
}

function body(fields) {
  if (SERVICE === 'bp3') return { account_key: BP3_KEYS[Math.floor(Math.random() * BP3_KEYS.length)] };
  const f = {};
  for (const c of fields) f[c] = Math.round(Math.random() * 1000) / 1000; // synthetic, no customer data
  return f;
}

export default function (data) {
  const res = http.post(`${BASE}/score`, JSON.stringify(body(data.fields)), {
    headers: { 'Content-Type': 'application/json', 'X-API-Key': KEY },
  });
  check(res, { 'status 200': (r) => r.status === 200 });
}

export function handleSummary(data) {
  const m = data.metrics;
  const v = (name, stat) => (m[name] && m[name].values[stat] !== undefined ? m[name].values[stat] : null);
  const out = {
    service: SERVICE,
    rate_rps: RATE,
    requests: v('http_reqs', 'count'),
    achieved_rps: v('http_reqs', 'rate'),
    error_rate: v('http_req_failed', 'rate'),
    p50_ms: v('http_req_duration', 'p(50)'),
    p95_ms: v('http_req_duration', 'p(95)'),
    p99_ms: v('http_req_duration', 'p(99)'),
  };
  return { stdout: JSON.stringify(out, null, 2) + '\n', 'loadtest-summary.json': JSON.stringify(out, null, 2) };
}
