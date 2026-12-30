import { notFound, redirect } from 'next/navigation';

const routeNames: Record<string, string> = {
  "cricket": "cricket",
  "games": "games",
  "lottery": "lottery",
  "aviator": "aviator",
  "mini-roulette": "mini-roulette",
  "road-crossing": "road-crossing",
  "vip": "vip",
  "responsible-gambling": "responsible-gambling",
  "account-issue": "account-issue",
  "login": "login",
  "register": "register",
  "dashboard": "dashboard",
  "deposit": "deposit",
  "withdraw": "withdraw",
  "history": "history",
  "admin": "admin",
  "mobileallgame": "mobileAllGame",
  "vipclub": "vipClub",
  "accountissue": "AccountIssue",
  "signin": "SignIn",
  "signup": "SignUp",
  "profile": "profile",
  "wallet": "wallet",
  "accountright": "AccountRight",
  "mobiledepositv3": "mobileDepositV3",
  "mobilewithdraw": "mobileWithdraw",
  "bethistory": "betHistory",
  "mobilehistory": "mobileHistory"
};

export default async function LegacyPath({ params, searchParams }: {
  params: Promise<{ path: string[] }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { path } = await params;
  const name = path[0].toLowerCase();
  const route = path.length === 1 && Object.hasOwn(routeNames, name) ? routeNames[name] : undefined;
  if (!route) notFound();
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(await searchParams)) {
    for (const item of Array.isArray(value) ? value : value === undefined ? [] : [value]) query.append(key, item);
  }
  redirect(`/${route}${query.size ? `?${query}` : ''}`);
}
