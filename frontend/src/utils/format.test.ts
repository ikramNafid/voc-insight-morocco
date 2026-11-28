import { describe, expect, it } from "vitest";
import { errMsg, isArabic, pct } from "./format";

describe("format utils", () => {
  it("pct handles zero total", () => { expect(pct(1, 0)).toBe(0); expect(pct(1, 4)).toBe(25); });
  it("detects arabic script", () => { expect(isArabic("المنتوج زوين")).toBe(true); expect(isArabic("mzyan")).toBe(false); });
  it("extracts API error messages", () => {
    expect(errMsg({ response: { data: { detail: "Cet e-mail est déjà utilisé" } } })).toBe("Cet e-mail est déjà utilisé");
    expect(errMsg({ response: { data: { detail: [{ msg: "Value error, trop court" }] } } })).toBe("trop court");
  });
});
