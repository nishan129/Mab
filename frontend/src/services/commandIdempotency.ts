const pending = new Map<string, string>();

/** One UUID per logical submission; failed calls retain it for an identical retry. */
export function commandKey(command: string, payload: unknown): string {
  const fingerprint = `${command}:${JSON.stringify(payload)}`;
  let key = pending.get(fingerprint);
  if (!key) {
    key = crypto.randomUUID();
    pending.set(fingerprint, key);
  }
  return key;
}

export function completeCommand(command: string, payload: unknown): void {
  pending.delete(`${command}:${JSON.stringify(payload)}`);
}
