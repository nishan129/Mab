const fs = require('fs');

const indexJs = fs.readFileSync('index-bundle.js', 'utf8');

function extractSnippets(keyword, length = 300, maxCount = 5) {
  console.log(`\n=================== SNIPPETS FOR: ${keyword} ===================`);
  let idx = 0;
  let count = 0;
  while ((idx = indexJs.indexOf(keyword, idx)) !== -1 && count < maxCount) {
    const start = Math.max(0, idx - 100);
    const end = Math.min(indexJs.length, idx + length);
    console.log(`--- Match ${count + 1} at pos ${idx} ---`);
    console.log(indexJs.substring(start, end));
    idx += keyword.length;
    count++;
  }
}

// 1. Inspect Sports and Cricket integration
extractSnippets('bti', 400, 5);
extractSnippets('cricket', 400, 5);
extractSnippets('MobileIframe', 400, 3);

// 2. Inspect Bet Slip / Bets
extractSnippets('betSlip', 300, 3);
extractSnippets('bets/hist', 300, 3);

// 3. Inspect Axios / Request config / Auth headers
extractSnippets('baseURL', 250, 4);
extractSnippets('headers', 250, 4);
extractSnippets('token', 200, 4);
extractSnippets('Authorization', 200, 3);

// 4. Inspect Admin Dashboard references
extractSnippets('admin', 300, 5);

// 5. Inspect WebSocket / Socket / Polling / SSE
extractSnippets('WebSocket', 300, 3);
extractSnippets('EventSource', 300, 3);
extractSnippets('setInterval', 200, 3);
