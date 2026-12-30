export function cleanMobileInput(value: string): string {
  const digits = value.replace(/\D/g, '');
  if (value.trimStart().startsWith('+')) return '+' + digits.slice(0, 15);
  if (digits.length === 12 && digits.startsWith('91')) return digits.slice(2);
  return digits.slice(0, 10);
}

export function toInternationalMobile(value: string): string | null {
  if (value.startsWith('+')) return /^\+[1-9][0-9]{9,14}$/.test(value) ? value : null;
  return /^[0-9]{10}$/.test(value) ? `+91${value}` : null;
}
