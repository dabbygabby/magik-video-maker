import type { StoryMechanic } from "@/lib/api/types";

export const MECHANICS: { value: StoryMechanic; label: string }[] = [
  { value: "none", label: "None" },
  { value: "spot_it", label: "Spot it (a hidden detail)" },
  { value: "pov_choice", label: "Your choice (POV)" },
  { value: "comments_decide", label: "Comments decide next" },
  { value: "guess", label: "Guess before the reveal" },
];

export function mechanicLabel(m: StoryMechanic | undefined): string {
  return MECHANICS.find((x) => x.value === m)?.label ?? "None";
}
