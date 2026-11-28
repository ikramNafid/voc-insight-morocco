import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Badge, EmptyState, SentimentBadge, Stat } from "./index";

describe("ui kit", () => {
  it("renders sentiment labels in French", () => {
    render(<><SentimentBadge s="positive" /><SentimentBadge s="negative" /></>);
    expect(screen.getByText("Positif")).toBeInTheDocument();
    expect(screen.getByText("Négatif")).toBeInTheDocument();
  });
  it("renders stat and empty state", () => {
    render(<><Stat label="Total" value={42} /><EmptyState title="Rien ici" desc="Importez des données" /><Badge>x</Badge></>);
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText("Rien ici")).toBeInTheDocument();
  });
});
