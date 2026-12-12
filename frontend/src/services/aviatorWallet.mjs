export function walletSnapshot(payload) {
  const value = payload?.data ?? payload;
  const cash = Number(value?.cash);
  const version = Number(value?.version);
  if (!Number.isFinite(cash) || !Number.isSafeInteger(version) || version < 0) return null;
  return { cash, version };
}

export function applyWalletSnapshot(current, incoming) {
  if (!incoming || (current && incoming.version <= current.version)) return current;
  return incoming;
}

export function actionState(result) {
  if (result?.state === 'credit_pending') return 'pending';
  if (result?.ok === false) return 'rejected';
  return 'completed';
}

export function actionMessage(result, action) {
  const state = actionState(result);
  if (state === 'pending') return 'Cashout decided; wallet credit pending. Your balance will update when confirmed.';
  if (state === 'rejected') return result?.error || `${action} was rejected. Check your balance before retrying.`;
  return action === 'cashout' ? 'You have cashed out!' : `${action[0].toUpperCase()}${action.slice(1)} completed.`;
}

export function showLoginPrompt(isLoading, isAuthenticated) {
  return !isLoading && !isAuthenticated;
}
