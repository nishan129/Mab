export function walletSnapshot(payload) {
  const value = payload?.data ?? payload;
  const cash = Number(value?.cash);
  const version = Number(value?.version);
  if (!Number.isFinite(cash) || !Number.isSafeInteger(version) || version < 0) return null;
  return { cash, version };
}

export function formatWalletCash(value) {
  if (value == null || (typeof value === 'number' && !Number.isFinite(value))) return null;
  const text = String(value).trim();
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(text);
  if (!match) return null;
  const negative = match[1] === '-';
  const fraction = match[3] ?? '';
  let cents = Number((fraction + '00').slice(0, 2));
  if (fraction.length > 2 && fraction[2] >= '5') cents += 1;
  let whole = BigInt(match[2]);
  if (cents === 100) { whole += 1n; cents = 0; }
  const grouped = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(whole);
  return `${negative && (whole !== 0n || cents !== 0) ? '-' : ''}₹${grouped}.${String(cents).padStart(2, '0')}`;
}

export function applyWalletSnapshot(current, incoming) {
  if (!incoming || (current && incoming.version < current.version)) return current;
  if (current && incoming.version === current.version && incoming.cash === current.cash) return current;
  return incoming;
}

export function actionState(result) {
  if (result?.state === 'credit_pending' || result?.state === 'registration_pending') return 'pending';
  if (result?.ok === false) return 'rejected';
  return 'completed';
}

export function actionMessage(result, action) {
  const state = actionState(result);
  if (result?.state === 'registration_pending') return 'Bet registration is being verified. Your stake is reserved until confirmation.';
  if (state === 'pending') return 'Cashout decided; wallet credit pending. Your balance will update when confirmed.';
  if (state === 'rejected') return result?.error || `${action} was rejected. Check your balance before retrying.`;
  return action === 'cashout' ? 'You have cashed out!' : `${action[0].toUpperCase()}${action.slice(1)} completed.`;
}

export function showLoginPrompt(isLoading, isAuthenticated) {
  return !isLoading && !isAuthenticated;
}
