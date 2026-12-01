import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/services/api", () => ({ get: mocks.get, post: mocks.post }));

import { GooglePlacesCard } from "./GooglePlacesCard";

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><GooglePlacesCard /></QueryClientProvider>);
}

const configuredStatus = {
  kind: "google_places", label: "Google Maps – Places API", configured: true, credentials_configured: true,
  status: "configured", missing_env: [], mode: "api_key", docs: "", attribution_required: true,
  max_reviews_per_place: 5, storage_policy: "temporary_consultation", selected_place_id: null,
};

describe("GooglePlacesCard", () => {
  beforeEach(() => { mocks.get.mockReset(); mocks.post.mockReset(); });

  it("affiche l'état non configuré sans OAuth", async () => {
    mocks.get.mockResolvedValue({ ...configuredStatus, configured: false, status: "not_configured", missing_env: ["GOOGLE_MAPS_API_KEY"] });
    renderCard();
    expect(await screen.findByText(/Places API non configurée côté serveur/i)).toBeInTheDocument();
    expect(screen.getByText(/GOOGLE_MAPS_API_KEY/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Se connecter/i })).not.toBeInTheDocument();
  });

  it("recherche et affiche des résultats", async () => {
    mocks.get.mockImplementation((url: string) => {
      if (url === "/connectors/google_places/status") return Promise.resolve(configuredStatus);
      return Promise.reject(new Error(url));
    });
    mocks.post.mockResolvedValueOnce({
      count: 1,
      results: [{ place_id: "ChIJ123", name: "Café Oujda", address: "Oujda", rating: 4.5, user_rating_count: 10, google_maps_uri: "https://maps.google.com/?cid=1" }],
    });
    renderCard();
    await screen.findByText(/Rechercher un établissement public/i);
    fireEvent.change(screen.getByLabelText(/Nom ou catégorie/i), { target: { value: "cafe" } });
    fireEvent.change(screen.getByLabelText(/Ville/i), { target: { value: "Oujda" } });
    fireEvent.click(screen.getByRole("button", { name: /Rechercher/i }));
    expect(await screen.findByText("Café Oujda")).toBeInTheDocument();
    expect(mocks.post).toHaveBeenCalledWith("/connectors/google_places/search", { query: "cafe", city: "Oujda" });
  });

  it("affiche un état vide quand aucun résultat", async () => {
    mocks.get.mockResolvedValue(configuredStatus);
    mocks.post.mockResolvedValueOnce({ count: 0, results: [] });
    renderCard();
    await screen.findByText(/Rechercher un établissement public/i);
    fireEvent.change(screen.getByLabelText(/Nom ou catégorie/i), { target: { value: "introuvable" } });
    fireEvent.click(screen.getByRole("button", { name: /Rechercher/i }));
    expect(await screen.findByText(/Aucun établissement trouvé/i)).toBeInTheDocument();
  });

  it("affiche les avis en consultation directe avec attribution", async () => {
    mocks.get.mockImplementation((url: string) => {
      if (url === "/connectors/google_places/status") return Promise.resolve(configuredStatus);
      if (url === "/connectors/google_places/ChIJ123") return Promise.resolve({
        place: {
          place_id: "ChIJ123", name: "Café Oujda", address: "Oujda", rating: 4.5, user_rating_count: 10, google_maps_uri: "https://maps.google.com/?cid=1",
          reviews_count: 2,
          reviews: [
            { rating: 5, text: "Super", language_code: "fr", publish_time: "2026-11-01T10:00:00Z", relative_publish_time: "il y a 2 jours", author_name: "Salma", author_uri: "https://google.com/u/1", author_photo_uri: null, google_maps_uri: "https://maps.google.com/r/1", flag_content_uri: "https://google.com/report/1", review_name: "r1" },
            { rating: 4, text: "Bien", language_code: "fr", publish_time: "2026-11-02T10:00:00Z", relative_publish_time: "il y a 1 jour", author_name: "Youssef", author_uri: null, author_photo_uri: null, google_maps_uri: null, flag_content_uri: null, review_name: "r2" },
          ],
        },
      });
      return Promise.reject(new Error(url));
    });
    mocks.post.mockImplementation((url: string) => {
      if (url === "/connectors/google_places/search") return Promise.resolve({
        count: 1,
        results: [{ place_id: "ChIJ123", name: "Café Oujda", address: "Oujda", rating: 4.5, user_rating_count: 10, google_maps_uri: "https://maps.google.com/?cid=1" }],
      });
      if (url === "/connectors/google_places/ChIJ123/import-reviews") return Promise.resolve({
        storage: "temporary_consultation",
        message: "Avis consultés en direct. Aucun contenu stocké durablement.",
        place: {
          place_id: "ChIJ123", name: "Café Oujda", address: "Oujda", rating: 4.5, user_rating_count: 10, google_maps_uri: "https://maps.google.com/?cid=1",
          reviews_count: 2, reviews: [
            { rating: 5, text: "Super", language_code: "fr", publish_time: "2026-11-01T10:00:00Z", relative_publish_time: "il y a 2 jours", author_name: "Salma", author_uri: "https://google.com/u/1", author_photo_uri: null, google_maps_uri: "https://maps.google.com/r/1", flag_content_uri: "https://google.com/report/1", review_name: "r1" },
          ],
        },
      });
      return Promise.reject(new Error(url));
    });

    renderCard();
    await screen.findByText(/Rechercher un établissement public/i);
    fireEvent.change(screen.getByLabelText(/Nom ou catégorie/i), { target: { value: "cafe" } });
    fireEvent.click(screen.getByRole("button", { name: /Rechercher/i }));
    fireEvent.click(await screen.findByText("Café Oujda"));
    expect(await screen.findByText(/consultation en direct/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Consulter les avis/i }));
    await waitFor(() => expect(screen.getByText(/Aucun contenu stocké durablement/i)).toBeInTheDocument());
    expect(screen.getAllByText(/Informations fournies par Google Maps/i).length).toBeGreaterThan(0);
  });
});
