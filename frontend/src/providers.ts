/** Why a sign-in came back to /signin?error=...: apps/accounts/views.py, apps/workspaces/sso_views.py. */
export const PROVIDER_PROBLEMS: Record<string, string> = {
  cancelled: "Signing in with Google was cancelled.",
  failed: "Signing in with Google did not work. Try again.",
  unverified: "Your Google account's email address isn't verified, so it can't sign in here.",
  inactive: "This account is turned off. Write to support if you need help.",
  locked: "This account is locked after too many wrong attempts. Try again later.",
  sso_cancelled: "Signing in through your company was cancelled.",
  sso_failed:
    "Signing in through your company did not work. Try again, or ask your workspace owner.",
  link: "An account with your email already exists. Sign in to it here first, then sign in through your company again to connect the two.",
  no_email:
    "Your company's sign-in did not share an email address, so Baithak can't make an account.",
};
