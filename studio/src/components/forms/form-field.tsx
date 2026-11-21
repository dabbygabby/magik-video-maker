import type { ReactNode } from "react";
import type { FieldError as RhfFieldError } from "react-hook-form";
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field";

interface Props {
  label: string;
  htmlFor: string;
  error?: RhfFieldError;
  description?: ReactNode;
  children: ReactNode;
}

/** Label + control + hint + validation error, for react-hook-form fields. */
export function FormField({ label, htmlFor, error, description, children }: Props) {
  return (
    <Field data-invalid={error ? true : undefined}>
      <FieldLabel htmlFor={htmlFor}>{label}</FieldLabel>
      {children}
      {description && <FieldDescription>{description}</FieldDescription>}
      <FieldError errors={[error]} />
    </Field>
  );
}
