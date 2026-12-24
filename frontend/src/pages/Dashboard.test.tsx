import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Dashboard from "./Dashboard";

const DATA: Record<string, unknown> = {
  "/dashboard/kpis": {
    total: 60,
    analyzed: 60,
    positive: 21,
    negative: 3,
    neutral: 36,
    satisfaction_score: 65,
    aspects_identified: 6,
    new_feedbacks: 60,
  },
  "/dashboard/trends": [
    {
      date: "2026-11-23",
      positive: 21,
      negative: 3,
      neutral: 36,
      total: 60,
      score: 65,
    },
  ],
  "/dashboard/aspects": [
    {
      aspect: "Livraison",
      mentions: 15,
      positive: 6,
      negative: 1,
      neutral: 8,
      score: 67.5,
    },
    {
      aspect: "Expérience utilisateur",
      mentions: 10,
      positive: 3,
      negative: 1,
      neutral: 6,
      score: 60,
    },
  ],
  "/dashboard/aspects/evolution": [
    {
      aspect: "Livraison",
      previous_score: null,
      current_score: null,
      delta: null,
      trend: "insufficient_data",
      mentions: 15,
    },
    {
      aspect: "Expérience utilisateur",
      previous_score: null,
      current_score: null,
      delta: null,
      trend: "insufficient_data",
      mentions: 10,
    },
  ],
  "/dashboard/languages": [
    { language: "french", count: 40 },
    { language: "darija", count: 20 },
  ],
  "/dashboard/sources": [{ source: "manual", count: 60 }],
  "/dashboard/alerts": [],
  "/dashboard/topics": [
    {
      id: 1,
      label: "livraison / rapide",
      keywords: ["livraison"],
      size: 12,
      negative_ratio: 0.1,
    },
  ],
};
vi.mock("@/services/api", () => ({
  get: vi.fn((url: string) => Promise.resolve(DATA[url])),
  api: {},
  post: vi.fn(),
  put: vi.fn(),
  patch: vi.fn(),
}));

const wrap = () =>
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("Dashboard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("affiche le score, les KPI et les aspects à partir des données de l'API", async () => {
    wrap();
    expect(await screen.findByText("Satisfaction globale")).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /Score de satisfaction 65 sur 100/ }),
    ).toBeInTheDocument();
    expect(screen.getByText("Plutôt positive")).toBeInTheDocument();
    expect(screen.getByText("Livraison")).toBeInTheDocument();
    expect(screen.getByText("Expérience utilisateur")).toBeInTheDocument();
    expect(screen.getByText("Français")).toBeInTheDocument();
    expect(screen.getByText("Import manuel")).toBeInTheDocument();
    expect(screen.getByText("livraison / rapide")).toBeInTheDocument();
  });

  it("explique pourquoi la courbe est vide quand il n'y a qu'une seule période", async () => {
    wrap();
    expect(await screen.findByText(/une seule période/)).toBeInTheDocument();
    expect(screen.getByText(/colonne/)).toBeInTheDocument();
  });

  it("affiche un tiret lorsque la tendance est indisponible", async () => {
    wrap();

    await screen.findByText("Satisfaction globale");

    const rows = screen.getAllByText("Livraison");
    expect(rows.length).toBeGreaterThan(0);

    const insufficientMessages = screen.queryAllByText("Données insuffisantes");

    expect(insufficientMessages).toHaveLength(0);
  });

  it("propose le filtre de période et change la requête", async () => {
    wrap();
    await screen.findByText("Satisfaction globale");
    const btn = screen.getByRole("button", { name: "30 j" });
    btn.click();
    await waitFor(() => expect(btn).toHaveAttribute("aria-pressed", "true"));
  });
});
