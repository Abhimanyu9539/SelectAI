import type { Role } from "./types";

type SettingsTab = { href: string; label: string };

const EVERYONE: SettingsTab[] = [
  { href: "/settings/guardrails", label: "Guardrails" },
  { href: "/settings/account", label: "My account" },
];

const ADMINS: SettingsTab[] = [
  { href: "/settings/users", label: "Users" },
  { href: "/settings/connections", label: "Connections" },
  { href: "/settings/access", label: "Access" },
  { href: "/settings/glossary", label: "Glossary" },
  { href: "/settings/examples", label: "Verified examples" },
  { href: "/settings/review", label: "Review queue" },
];

/** The Settings pages this role can use. Only tidiness: the API refuses staff on the admin ones. */
export function settingsTabs(role: Role | undefined): SettingsTab[] {
  return role === "admin" ? [...EVERYONE, ...ADMINS] : EVERYONE;
}
