import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DistBar, ScoreGauge } from "./widgets";

describe("widgets", () => {
  it("jauge : libellés selon le score", () => {
    const { rerender } = render(<ScoreGauge score={80} />);
    expect(screen.getByText("Très positive")).toBeInTheDocument();
    rerender(<ScoreGauge score={50} />); expect(screen.getByText("Mitigée")).toBeInTheDocument();
    rerender(<ScoreGauge score={30} />); expect(screen.getByText("À surveiller")).toBeInTheDocument();
    rerender(<ScoreGauge score={null} />); expect(screen.getByText("Pas de données")).toBeInTheDocument();
  });
  it("barre de répartition accessible", () => {
    render(<DistBar pos={2} neu={1} neg={1} />);
    expect(screen.getByRole("img", { name: "2 positifs, 1 neutres, 1 négatifs" })).toBeInTheDocument();
  });
});
