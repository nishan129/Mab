type BetSubmission = {
  gameType: string;
  issueNumber: string;
  betType: string;
  betSelect: string;
  amount: string;
  multiple: string;
};

const pendingKeys = new Map<string, string>();

function signature(payload: BetSubmission): string {
  return JSON.stringify([
    payload.gameType,
    payload.issueNumber,
    payload.betType,
    payload.betSelect,
    payload.amount,
    payload.multiple,
  ]);
}

export function idempotencyKeyForBet(payload: BetSubmission): string {
  const key = signature(payload);
  let idempotencyKey = pendingKeys.get(key);
  if (!idempotencyKey) {
    idempotencyKey = crypto.randomUUID();
    pendingKeys.set(key, idempotencyKey);
  }
  return idempotencyKey;
}

export function completeBetSubmission(payload: BetSubmission): void {
  pendingKeys.delete(signature(payload));
}
