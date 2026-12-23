/** The mark and the name: a document with a check on a petrol square, or a light one `onPetrol`. */
export function Logo({ onPetrol = false }: { onPetrol?: boolean }) {
  return (
    <span className="flex items-center gap-2.5 font-heading text-lg font-semibold tracking-tight">
      <svg viewBox="0 0 32 32" aria-hidden="true" className="size-8 shrink-0">
        <rect
          width="32"
          height="32"
          rx="8"
          fill={onPetrol ? "var(--sidebar-accent)" : "#0F4A58"}
        />
        <path
          d="M10 7.5h8.5L23 12v12.5H10z"
          fill="none"
          stroke="#DFEDEF"
          strokeWidth="1.75"
          strokeLinejoin="round"
        />
        <path
          d="m13 17.5 2.5 2.5 4.5-5"
          fill="none"
          stroke="#F4DCC0"
          strokeWidth="2.25"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      InvoiceGuard
    </span>
  );
}
