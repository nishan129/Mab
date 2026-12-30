function publishedDocument(value: string | undefined): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && !url.username && !url.password) return url.href;
  } catch {
    return undefined;
  }
}

export const termsUrl = publishedDocument(process.env.NEXT_PUBLIC_TERMS_URL);
export const privacyUrl = publishedDocument(process.env.NEXT_PUBLIC_PRIVACY_URL);
export const rngReportUrl = publishedDocument(process.env.NEXT_PUBLIC_RNG_REPORT_URL);
