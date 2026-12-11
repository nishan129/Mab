const blockedHost = /(^|[.-])(prod|production|live)([.-]|$)/i;

export function requireStagingUrl(raw, label, expectedProtocol, env = __ENV) {
  if (env.PHASE7_TARGET_ENV !== 'staging' || env.PHASE7_STAGING_CONFIRM !== 'ONLY-STAGING') {
    throw new Error('Phase 7 load is disabled unless PHASE7_TARGET_ENV=staging and PHASE7_STAGING_CONFIRM=ONLY-STAGING');
  }
  const allowed = (env.STAGING_ALLOWED_HOSTS || '').split(',').map((host) => host.trim().toLowerCase()).filter(Boolean);
  if (!allowed.length) throw new Error('STAGING_ALLOWED_HOSTS must be an exact hostname allowlist');
  let parsed;
  try { parsed = new URL(raw); } catch { throw new Error(`${label} must be a valid absolute URL`); }
  if (parsed.protocol !== expectedProtocol || parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error(`${label} must use ${expectedProtocol} and contain no credentials, query, or fragment`);
  }
  if (!allowed.includes(parsed.hostname.toLowerCase()) || blockedHost.test(parsed.hostname)) {
    throw new Error(`${label} host is not an allowed staging hostname`);
  }
  return parsed.toString().replace(/\/$/, '');
}

export function loadTestUsers(path, openFile = open) {
  if (!path) throw new Error('STAGING_TEST_USERS_FILE is required; pre-provision unique staging test accounts');
  const users = JSON.parse(openFile(path));
  if (!Array.isArray(users) || !users.length || users.some((user) => !user.phone || !user.pwd)) {
    throw new Error('STAGING_TEST_USERS_FILE must contain an array of {phone,pwd} test accounts');
  }
  return users;
}
