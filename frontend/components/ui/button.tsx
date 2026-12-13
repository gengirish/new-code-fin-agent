import Link from "next/link";

import { cn } from "@/lib/utils";

type ButtonVariant = "primary" | "secondary" | "ghost";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  children: React.ReactNode;
}

const variants: Record<ButtonVariant, string> = {
  primary:
    "bg-accent text-accent-foreground shadow-glow hover:bg-accent-hover active:scale-[0.98]",
  secondary:
    "border border-border/80 bg-surface-raised text-foreground hover:bg-border/40 active:scale-[0.98]",
  ghost: "text-muted-foreground hover:bg-surface-raised hover:text-foreground active:scale-[0.98]",
};

const BASE =
  "inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-all disabled:pointer-events-none disabled:opacity-50";

/** Button styling for elements that are not <button>, such as links. */
export function buttonClassName(variant: ButtonVariant = "primary", className?: string): string {
  return cn(BASE, variants[variant], className);
}

type ButtonLinkProps = React.ComponentProps<typeof Link> & {
  variant?: ButtonVariant;
  /** Looks disabled; it stays a link (a link has no disabled state). */
  dimmed?: boolean;
};

/**
 * A link styled as a button: one <a>, never a <button> nested inside an <a>,
 * which is invalid HTML and double-focusable (QA D16).
 */
export function ButtonLink({
  variant = "primary",
  dimmed = false,
  className,
  ...props
}: ButtonLinkProps) {
  return (
    <Link className={buttonClassName(variant, cn(dimmed && "opacity-50", className))} {...props} />
  );
}

export function Button({
  variant = "primary",
  className,
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      type="button"
      className={buttonClassName(variant, className)}
      {...props}
    >
      {children}
    </button>
  );
}
