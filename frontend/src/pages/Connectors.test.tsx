import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ConnectorSummary } from "@/types";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("@/services/api", () => ({
  get: mocks.get,
  post: mocks.post,
  put: vi.fn(),
  patch: vi.fn(),
  downloadCsv: vi.fn(),
}));

import Connectors from "./Connectors";

const baseConnector = (over: Partial<ConnectorSummary> = {}): ConnectorSummary => ({
  kind: "google_maps",
  label: "Google Business Profile (Maps)",
  status: "not_configured",
  scopes: ["https://www.googleapis.com/auth/business.manage"],
  required_env: ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
  missing_env: ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
  docs: "Google Business Profile API — accès soumis à approbation de Google.",
  credentials_configured: false,
  sync_implemented: true,
  oauth_available: false,
  oauth_redirect_uri: "http://localhost:8000/api/v1/connectors/google_maps/oauth/callback",
  connected: false,
  locations_count: 0,
  selected_count: 0,
  last_sync: null,
  last_sync_at: null,
  note: "Connecteur non configuré.",
  ...over,
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/app/connectors"]}>
        <Connectors />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function mockApi(google: ConnectorSummary, locations: { id: number; external_id: string; account_id: string | null; title: string; address: string | null; is_selected: boolean }[] = []) {
  mocks.get.mockImplementation((url: string) => {
    if (url === "/connectors") return Promise.resolve([google]);
    if (url === "/connectors/google_maps/sync-runs") return Promise.resolve([]);
    if (url === "/connectors/google_maps/locations") return Promise.resolve({ locations, accounts: 1 });
    if (url === "/connectors/google_places/status") return Promise.resolve({
      kind: "google_places", label: "Google Maps – Places API", configured: false, credentials_configured: false,
      status: "not_configured", missing_env: ["GOOGLE_MAPS_API_KEY"], mode: "api_key", docs: "",
      attribution_required: true, max_reviews_per_place: 5, storage_policy: "temporary_consultation", selected_place_id: null,
    });
    return Promise.reject(new Error(`URL inattendue : ${url}`));
  });
}

describe("page Connecteurs — états Google", () => {
  beforeEach(() => {
    mocks.get.mockReset();
    mocks.post.mockReset();
  });
  afterEach(() => vi.clearAllMocks());

  it("non configuré : affiche les instructions et un bouton Connecter désactivé", async () => {
    mockApi(baseConnector());
    renderPage();

    expect(await screen.findByText("Le connecteur n'est pas configuré côté serveur")).toBeInTheDocument();
    expect(screen.getByText("Configurer la connexion Google")).toBeInTheDocument();
    expect(screen.getAllByText(/GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/oauth\/callback/).length).toBeGreaterThan(0);

    const buttons = screen.getAllByRole("button", { name: /Connecter Google/i });
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).toBeDisabled();
    expect(screen.queryByText("Synchronisation des avis")).not.toBeInTheDocument();
  });

  it("configuré mais non connecté : bouton Connecter Google actif, sans accès aux établissements", async () => {
    mockApi(baseConnector({
      status: "not_connected",
      credentials_configured: true,
      oauth_available: true,
      missing_env: [],
      note: "Cliquez sur « Connecter Google » pour autoriser l'accès en lecture aux avis de vos établissements.",
    }));
    renderPage();

    expect(await screen.findByText("Connectez votre compte Google Business Profile")).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: /Connecter Google/i });
    expect(buttons).toHaveLength(2);
    for (const b of buttons) expect(b).toBeEnabled();
    expect(screen.queryByText("Synchronisation des avis")).not.toBeInTheDocument();
    expect(mocks.get).not.toHaveBeenCalledWith("/connectors/google_maps/locations", expect.anything());
  });

  it("connecté : affiche établissements, synchronisation et déconnexion", async () => {
    mockApi(
      baseConnector({
        status: "connected",
        credentials_configured: true,
        oauth_available: true,
        missing_env: [],
        connected: true,
        locations_count: 2,
        selected_count: 1,
        note: "Compte Google connecté.",
      }),
      [
        { id: 1, external_id: "accounts/1/locations/1", account_id: "accounts/1", title: "Centre Casablanca", address: "Casablanca", is_selected: true },
        { id: 2, external_id: "accounts/1/locations/2", account_id: "accounts/1", title: "Agence Rabat", address: "Rabat", is_selected: false },
      ]
    );
    renderPage();

    expect(await screen.findByText("Centre Casablanca")).toBeInTheDocument();
    expect(screen.getByText("Synchronisation des avis")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Synchroniser les avis/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Déconnecter/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Voir les avis/i })).toBeInTheDocument();
    expect(screen.queryByText("Configurer la connexion Google")).not.toBeInTheDocument();
  });
});
