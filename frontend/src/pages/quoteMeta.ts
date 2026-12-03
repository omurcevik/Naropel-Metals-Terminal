export const MODULE_LABEL: Record<string, string> = { copper: "Bakır", granule: "Granül", trade: "Al-Sat", cable: "Kablo" };
export const STATUS_LABEL: Record<string, string> = { draft: "Taslak", sent: "Gönderildi", won: "Kazanıldı", lost: "Olumsuz" };
export const STATUS_COLOR: Record<string, string> = { draft: "", sent: "blue", won: "green", lost: "red" };
export const VAT_MODES = [{ value: "exportExempt", label: "İhracat (KDV muaf)" }, { value: "domestic", label: "İç piyasa (KDV dahil)" }];
export const CURRENCIES = ["EUR", "USD", "TRY"].map((c) => ({ value: c, label: c }));
export const MARGIN_TYPES = [
  { value: "percent", label: "% (maliyet üzeri)" },
  { value: "onSales", label: "% (satış üzerinden)" },
  { value: "amountPerTon", label: "Tutar / TON" },
  { value: "amountPerKg", label: "Tutar / KG" },
];
