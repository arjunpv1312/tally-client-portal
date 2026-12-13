const inrCurrencyFormatters = new Map<number, Intl.NumberFormat>();
const inrNumberFormatter = new Intl.NumberFormat("en-IN", {
  maximumFractionDigits: 0,
});

export function toFiniteNumber(
  value: number | string | null | undefined,
): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function formatInrCurrency(
  value: number | string | null | undefined,
  maximumFractionDigits = 0,
): string {
  let formatter = inrCurrencyFormatters.get(maximumFractionDigits);
  if (!formatter) {
    formatter = new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits,
    });
    inrCurrencyFormatters.set(maximumFractionDigits, formatter);
  }
  return formatter.format(toFiniteNumber(value));
}

export function formatInrNumber(
  value: number | string | null | undefined,
): string {
  return inrNumberFormatter.format(toFiniteNumber(value));
}
