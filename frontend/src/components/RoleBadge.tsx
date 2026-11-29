import { ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { Role } from "@/lib/types";

/** Admins get a tinted tag with a shield, staff a plain grey one. */
export function RoleBadge({ role }: { role: Role }) {
  if (role === "staff") {
    return <Badge variant="secondary">Staff</Badge>;
  }
  return (
    <Badge className="bg-primary/10 text-primary">
      <ShieldCheck aria-hidden data-icon="inline-start" />
      Admin
    </Badge>
  );
}
