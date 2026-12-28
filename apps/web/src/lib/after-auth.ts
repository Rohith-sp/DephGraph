// Pages sign-in may return to. Anything else falls back to the overview (no open redirect).
const ALLOWED = /^\/(overview|services(\/\d+|\?add)?|vulnerabilities|remediation|clusters|settings|reset-password)$/;
export const afterAuth = (next: string | null | undefined): string => (next && ALLOWED.test(next) ? next : "/overview");
