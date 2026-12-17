/** Panel label for a record list that the API may cap (issue #118: incidents return the newest 200 plus records_total). */
export function recordCountLabel(shown: number, total: number | undefined): string {
  const all = total ?? shown;
  if (all > shown) return `NEWEST ${shown.toLocaleString("en-US")} OF ${all.toLocaleString("en-US")} RECORDS`;
  return `${shown.toLocaleString("en-US")} ${shown === 1 ? "RECORD" : "RECORDS"}`;
}
