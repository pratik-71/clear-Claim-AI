export type NavIconName = "claim" | "audit" | "policies";

export interface NavItem {
  id: string;
  label: string;
  href: string;
  icon: NavIconName;
  count?: number;
}

/**
 * Central sidebar navigation registry.
 * Add a route here and create `app/<route>/page.tsx` to extend the workspace.
 */
export const NAV_ITEMS: NavItem[] = [
  {
    id: "claims",
    label: "Submit Claim",
    href: "/submit",
    icon: "claim",
  },
  {
    id: "audit",
    label: "Audit Queue",
    href: "/audit",
    icon: "audit",
  },
  {
    id: "policies",
    label: "Rulebooks",
    href: "/policies",
    icon: "policies",
  },
];
