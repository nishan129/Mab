import { getApp, getApps, initializeApp } from 'firebase/app';
import {
  getAuth, inMemoryPersistence, initializeAuth, RecaptchaVerifier,
  signInWithPhoneNumber, signOut,
} from 'firebase/auth';

const config = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID,
};

const signupApp = 'sat-signup';

function signupAuth() {
  if (Object.values(config).some(value => !value?.trim())) {
    throw new Error('Signup phone verification is temporarily unavailable.');
  }
  if (getApps().some(app => app.name === signupApp)) return getAuth(getApp(signupApp));
  return initializeAuth(initializeApp(config, signupApp), { persistence: inMemoryPersistence });
}

export async function sendSignupOtp(phone, container) {
  const auth = signupAuth();
  const verifier = new RecaptchaVerifier(auth, container, { size: 'invisible' });
  try {
    return await signInWithPhoneNumber(auth, phone, verifier);
  } finally {
    verifier.clear();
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
    case 'auth/network-request-failed':
      return 'Could not reach the verification service. Check your connection and try again.';
    default:
      return 'Could not verify your mobile right now. Try again.';
  }
}
