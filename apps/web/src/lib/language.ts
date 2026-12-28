const NAMES: Record<string, string> = {
  typescript: "TypeScript",
  javascript: "JavaScript",
  python: "Python",
  rust: "Rust",
  go: "Go",
};
export const languageName = (l: string | null) => (l ? (NAMES[l.toLowerCase()] ?? l) : null);
