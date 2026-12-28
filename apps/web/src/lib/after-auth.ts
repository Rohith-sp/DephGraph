// Where /auth/callback may send a user. Anything else falls back to the overview (no open redirect).
const ALLOWED = ["/overview", "/services", "/reset-password"] as const;
export type AfterAuth = (typeof ALLOWED)[number];
export const afterAuth = (next: string | null): AfterAuth => ALLOWED.find((p) => p === next) ?? "/overview";
