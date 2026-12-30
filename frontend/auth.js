import { getApp, getApps, initializeApp } from 'firebase/app';
import {
  getAuth, inMemoryPersistence, initializeAuth, RecaptchaVerifier,
  signInWithPhoneNumber, signOut,
} from 'firebase/auth';

const config = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY?.trim(),
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN?.trim(),
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID?.trim(),
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID?.trim(),
};

const signupApp = 'sat-signup';
export const signupOtpSetupError = Object.values(config).every(Boolean)
  ? null
  : process.env.NODE_ENV === 'development'
    ? 'Set all four NEXT_PUBLIC_FIREBASE_* values in frontend/.env.local and restart Next.js to enable SMS verification.'
    : 'Phone verification is unavailable. Please contact support.';

function signupAuth() {
  if (signupOtpSetupError) throw new Error(signupOtpSetupError);
  if (getApps().some(app => app.name === signupApp)) return getAuth(getApp(signupApp));
  return initializeAuth(initializeApp(config, signupApp), { persistence: inMemoryPersistence });
}

export async function sendSignupOtp(phone, container) {
  const auth = signupAuth();
  // Firebase's clear() leaves invisible reCAPTCHA markup on its host. Give
  // each send its own element so a retry never renders over an old widget.
  const host = document.createElement('div');
  container.appendChild(host);
  let verifier;
  try {
    verifier = new RecaptchaVerifier(auth, host, { size: 'invisible' });
    return await signInWithPhoneNumber(auth, phone, verifier);
  } finally {
    verifier?.clear();
    host.remove();
  }
}

export async function verifySignupOtp(confirmation, code) {
  const result = await confirmation.confirm(code);
  try {
    return await result.user.getIdToken();
  } finally {
    await signOut(signupAuth());
  }
}

export function signupOtpError(error) {
  switch (error?.code) {
    case 'auth/app-not-authorized':
    case 'auth/unauthorized-domain':
      return 'Phone verification is unavailable on this domain. Please contact support.';
    case 'auth/invalid-api-key':
    case 'auth/invalid-app-id':
    case 'auth/configuration-not-found':
    case 'auth/operation-not-allowed':
    case 'auth/billing-not-enabled':
      return 'SMS verification is unavailable for this app. Please contact support.';
    case 'auth/captcha-check-failed':
    case 'auth/invalid-app-credential':
    case 'auth/missing-app-credential':
    case 'auth/invalid-recaptcha-token':
      return 'The security check failed. Allow reCAPTCHA in your browser and try again.';
    case 'auth/invalid-phone-number':
    case 'auth/missing-phone-number':
      return 'Enter a valid mobile number with its country code.';
    case 'auth/invalid-verification-code':
      return 'That code is incorrect. Check it and try again.';
    case 'auth/code-expired':
    case 'auth/session-expired':
    case 'auth/invalid-verification-id':
      return 'The code expired. Request a new one.';
    case 'auth/too-many-requests':
    case 'auth/quota-exceeded':
      return 'Too many verification requests. Wait before trying again.';
    case 'auth/timeout':
    case 'auth/network-request-failed':
      return 'Could not reach the verification service. Check your connection and try again.';
    default:
      return 'Could not verify your mobile right now. Try again.';
  }
}
