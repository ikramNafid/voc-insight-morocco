import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Connectors from "./Connectors";

const apiMocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/services/api", () => apiMocks);

const connector = {
  kind: "google_maps",
  label: "Google Maps (Apify)",
  status: "ready",
  required_env: ["APIFY_API_TOKEN"],
  docs: "Import des avis via Apify.",
  credentials_configured: true,
  sync_implemented: false,
  note: "L'import à la demande est disponible.",
};

describe("Google Maps import form", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.get.mockImplementation((url: string) => {
      if (url === "/connectors") return Promise.resolve([connector]);
      if (url === "/import/71") {
        return Promise.resolve({
          id: 71,
          filename: "Google Maps",
          type: "google_maps",
          status: "completed",
          total_rows: 99_999,
          imported: 42,
          duplicates: 3,
          rejected: 0,
          created_at: "2026-12-17T00:00:00Z",
          finished_at: "2026-12-17T00:01:00Z",
          report: {},
        });
      }
      return Promise.reject(new Error(`Unexpected GET ${url}`));
    });
    apiMocks.post.mockResolvedValue({ job: { id: 71 } });
  });

  it("requests up to 99,999 reviews, warns about credits, and displays the imported count", async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <Connectors />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Prêt pour l'import")).toBeInTheDocument();
    expect(screen.getByText(/peut prendre du temps et consommer des crédits Apify/)).toBeInTheDocument();
    expect(screen.getByText(/pas une garantie de récupérer tous les avis/)).toBeInTheDocument();
    expect(screen.queryByText("Configuration")).not.toBeInTheDocument();
    expect(screen.queryByText(/APIFY_API_TOKEN|Variables serveur/)).not.toBeInTheDocument();
    const maxReviews = screen.getByRole("spinbutton", { name: /^Nombre maximal d'avis/ });
    expect(maxReviews).toHaveValue(99_999);
    expect(maxReviews).toHaveAttribute("max", "99999");

    fireEvent.change(screen.getByRole("textbox", { name: /^Lien Google Maps de votre établissement/ }), {
      target: { value: "https://www.google.com/maps/place/Test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Importer les avis" }));

    await waitFor(() => expect(apiMocks.post).toHaveBeenCalledWith(
      expect.stringContaining("max_reviews=99999"),
      {},
    ));
    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(screen.getByText("Nouveaux avis importés")).toBeInTheDocument();
    expect(screen.getByText("Doublons ignorés")).toBeInTheDocument();
  });

  it("shows an inline error when the import request fails", async () => {
    apiMocks.post.mockRejectedValue({ response: { data: { detail: "Le service est temporairement indisponible." } } });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <Connectors />
      </QueryClientProvider>,
    );

    fireEvent.change(await screen.findByRole("textbox", { name: /^Lien Google Maps de votre établissement/ }), {
      target: { value: "https://www.google.com/maps/place/Test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Importer les avis" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Le service est temporairement indisponible.");
  });

  it("shows a loading indicator while the import request is being sent", async () => {
    apiMocks.post.mockReturnValue(new Promise(() => {}));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <Connectors />
      </QueryClientProvider>,
    );

    fireEvent.change(await screen.findByRole("textbox", { name: /^Lien Google Maps de votre établissement/ }), {
      target: { value: "https://www.google.com/maps/place/Test" },
    });
    const button = screen.getByRole("button", { name: "Importer les avis" });
    fireEvent.click(button);

    await waitFor(() => expect(button).toBeDisabled());
    expect(button.querySelector("svg")).toHaveClass("animate-spin");
  });
});
