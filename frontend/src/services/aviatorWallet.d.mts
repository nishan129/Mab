export type MainWalletSnapshot = { cash: number; version: number };
export function walletSnapshot(payload: any): MainWalletSnapshot | null;
export function formatWalletCash(value: string | number | null | undefined): string | null;
export function applyWalletSnapshot(current: MainWalletSnapshot | null, incoming: MainWalletSnapshot | null): MainWalletSnapshot | null;
export function actionState(result: any): 'pending' | 'rejected' | 'completed';
export function actionMessage(result: any, action: string): string;
export function showLoginPrompt(isLoading: boolean, isAuthenticated: boolean): boolean;
