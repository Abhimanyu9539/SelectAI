import { cn } from "@/lib/utils";

/** The blue "S*" square from the mockups. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex size-8 items-center justify-center rounded-lg bg-primary font-heading text-sm font-semibold text-primary-foreground",
        className,
      )}
    >
      S*
    </span>
  );
}
