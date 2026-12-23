import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Connectors from "./Connectors";

const apiMocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), role: "owner" as string }));
vi.mock("@/services/api", () => apiMocks);
vi.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: { role: apiMocks.role } }) }));

const savedUrl = "https://www.google.com/maps/place/Test";
let serverEnabled = false;
let serverStatus = "disabled";
let serverError: string | null = null;
let retryJobId: number | null = null;
const syncState = () => ({ url: savedUrl, enabled: serverEnabled, frequency_days: 7, last_run_at: null, next_run_at: serverEnabled ? "2026-12-29T00:00:00Z" : null, status: serverStatus, active_job_id: null, last_error: serverError, retry_job_id: retryJobId, run_uncertain: false });
const renderPage = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Connectors /></QueryClientProvider>);

describe("Google Maps connector", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    serverEnabled = false;
    serverStatus = "disabled";
    serverError = null;
    retryJobId = null;
    apiMocks.role = "owner";
    apiMocks.get.mockImplementation((url: string) => {
      if (url === "/google-maps-sync") return Promise.resolve(syncState());
      if (url === "/import/history") return Promise.resolve([]);
      if (url === "/import/71") return Promise.resolve({ id: 71, filename: "Google Maps", type: "google_maps", status: "completed", total_rows: 5, imported: 2, duplicates: 3, rejected: 0, created_at: "2026-12-17T00:00:00Z", finished_at: "2026-12-17T00:01:00Z", report: {} });
      return Promise.reject(new Error(`Unexpected GET ${url}`));
    });
    apiMocks.post.mockImplementation((url: string) => url.endsWith("/retry")
      ? Promise.resolve({ id: 71, status: "pending" })
      : Promise.resolve({ job: { id: 71, status: "pending" } }));
    apiMocks.put.mockImplementation((_url: string, body: { enabled: boolean }) => { serverEnabled = body.enabled; return Promise.resolve(syncState()); });
  });

  it("shows the connection, schedule and recent-import sections and reuses the saved Maps link", async () => {
    const { container } = renderPage();
    expect(await screen.findByRole("heading", { name: "Connectez votre établissement" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Actualisation automatique" })).toBeInTheDocument();
    expect(container.querySelectorAll(".card")).toHaveLength(3);
    expect(screen.getByRole("textbox", { name: "Lien Google Maps" })).toHaveValue(savedUrl);
    expect(screen.queryByText(/Apify|Worker|Run ID|Dataset|Lease|API|Job/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /diagnostic|mettre à jour maintenant|résoudre/i })).not.toBeInTheDocument();
  });

  it("imports using the saved link and shows a plain success message", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Importer mes avis" }));
    await waitFor(() => expect(apiMocks.post).toHaveBeenCalledWith(expect.stringContaining(encodeURIComponent(savedUrl)), {}));
    expect(apiMocks.post.mock.calls[0][0]).not.toContain("max_reviews");
    expect(await screen.findByText("Vos avis ont été importés avec succès.")).toBeInTheDocument();
  });

  it("shows a generic error instead of a backend error", async () => {
    const diagnostic = vi.spyOn(console, "error").mockImplementation(() => undefined);
    apiMocks.post.mockRejectedValue({ response: { data: { detail: "HTTP 400 Apify secret diagnostic" } } });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Importer mes avis" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Impossible de récupérer vos avis. Veuillez réessayer.");
    expect(screen.queryByText(/HTTP 400|Apify secret diagnostic/)).not.toBeInTheDocument();
    expect(diagnostic).toHaveBeenCalledWith("[VoC Insight] Google Maps import failed", expect.objectContaining({ detail: "HTTP 400 Apify secret diagnostic" }));
    diagnostic.mockRestore();
  });

  it("shows a loading state while the import request is being sent", async () => {
    apiMocks.post.mockReturnValue(new Promise(() => {}));
    renderPage();
    const button = await screen.findByRole("button", { name: "Importer mes avis" });
    fireEvent.click(button);
    await waitFor(() => expect(button).toBeDisabled());
    expect(button.querySelector("svg")).toHaveClass("animate-spin");
  });

  it("activates and deactivates only after the server confirms each change", async () => {
    renderPage();
    const toggle = await screen.findByRole("switch");
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(apiMocks.put).toHaveBeenCalledWith("/google-maps-sync", expect.objectContaining({ url: savedUrl, enabled: true })));
    await waitFor(() => expect(toggle).toBeChecked());
    expect(screen.getByText("L'actualisation automatique est activée.")).toBeInTheDocument();
    expect(screen.getByText(/Prochaine actualisation/).parentElement).toHaveTextContent("29 décembre 2026");
    fireEvent.click(toggle);
    await waitFor(() => expect(apiMocks.put).toHaveBeenLastCalledWith("/google-maps-sync", expect.objectContaining({ enabled: false })));
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(screen.getByText("L'actualisation automatique est désactivée.")).toBeInTheDocument();
  });

  it("keeps the displayed switch off when activation is rejected", async () => {
    apiMocks.put.mockRejectedValue({ response: { data: { detail: "internal lease error" } } });
    renderPage();
    const toggle = await screen.findByRole("switch");
    fireEvent.click(toggle);
    expect(await screen.findByRole("alert")).toHaveTextContent("Impossible de récupérer vos avis. Veuillez réessayer.");
    expect(toggle).not.toBeChecked();
    expect(screen.queryByText("L'actualisation automatique est activée.")).not.toBeInTheDocument();
  });

  it("does not expose a usable switch to an analyst", async () => {
    apiMocks.role = "analyst";
    renderPage();
    expect(await screen.findByRole("switch")).toBeDisabled();
    expect(apiMocks.put).not.toHaveBeenCalled();
  });

  it("shows a persisted automatic failure after reload and offers a controlled retry", async () => {
    serverEnabled = true;
    serverStatus = "failed";
    serverError = "Impossible de récupérer vos avis pour le moment.";
    retryJobId = 71;
    renderPage();
    expect(await screen.findByText("Dernière actualisation échouée")).toBeInTheDocument();
    expect(screen.getByText("Impossible de récupérer vos avis. Veuillez réessayer.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    await waitFor(() => expect(apiMocks.post).toHaveBeenCalledWith("/import/71/retry", {}));
  });
});
