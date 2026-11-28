import { useMemo, useState } from "react";

export const RANGES = [{ v: "all", l: "Toute la période", s: "Tout" }, { v: "30", l: "30 derniers jours", s: "30 j" }, { v: "90", l: "90 derniers jours", s: "90 j" }, { v: "180", l: "6 derniers mois", s: "6 mois" }, { v: "365", l: "12 derniers mois", s: "12 mois" }];
export function useRange(initial = "all") {
  const [range, setRange] = useState(initial);
  const params = useMemo(() => (range === "all" ? {} : { start: new Date(Date.now() - Number(range) * 86400000).toISOString() }), [range]);
  return { range, setRange, params };
}
