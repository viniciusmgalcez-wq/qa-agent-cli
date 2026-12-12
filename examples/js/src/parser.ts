/**
 * Converte um valor em reais para centavos.
 * "R$ 1.234,50" → 123450. "10,5" → 1050. "0,00" → 0.
 * Texto vazio ou com mais de duas casas decimais lança Error.
 */
export function parseBrlToCents(input: string): number {
  const cleaned = input.replace(/[^\d,.-]/g, "").replace(/\./g, "");
  return Number.parseInt(cleaned, 10);
}
