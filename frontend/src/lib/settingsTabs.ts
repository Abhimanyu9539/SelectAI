import {
  BadgeCheck,
  BookOpen,
  Database,
  Gauge,
  KeyRound,
  type LucideIcon,
  MessageSquareWarning,
  UserRound,
  Users,
} from "lucide-react";

import type { Role } from "./types";

type SettingsTab = { href: string; label: string; icon: LucideIcon; group: "Personal" | "Administration" };

const EVERYONE: SettingsTab[] = [
  { href: "/settings/guardrails", label: "Guardrails", icon: Gauge, group: "Personal" },
  { href: "/settings/account", label: "My account", icon: UserRound, group: "Personal" },
];

const ADMINS: SettingsTab[] = [
  { href: "/settings/users", label: "Users", icon: Users, group: "Administration" },
  { href: "/settings/connections", label: "Connections", icon: Database, group: "Administration" },
  { href: "/settings/access", label: "Access", icon: KeyRound, group: "Administration" },
  { href: "/settings/glossary", label: "Glossary", icon: BookOpen, group: "Administration" },
  { href: "/settings/examples", label: "Verified examples", icon: BadgeCheck, group: "Administration" },
  { href: "/settings/review", label: "Review queue", icon: MessageSquareWarning, group: "Administration" },
];

/** The Settings pages this role can use. Only tidiness: the API refuses staff on the admin ones. */
export function settingsTabs(role: Role | undefined): SettingsTab[] {
  return role === "admin" ? [...EVERYONE, ...ADMINS] : EVERYONE;
}
