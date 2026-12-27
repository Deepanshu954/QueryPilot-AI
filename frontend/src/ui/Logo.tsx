/** A Q whose tail is the route. */
export function Logo({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" strokeWidth="4" aria-hidden="true">
      <circle cx="14" cy="14" r="10" stroke="currentColor" />
      <path d="M13 15c5.500 1.200 10 5.600 16 14" stroke="var(--route)" strokeLinecap="round" />
    </svg>
  );
}
