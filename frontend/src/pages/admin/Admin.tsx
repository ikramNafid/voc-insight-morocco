import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  PageHeader,
  Pager,
  Select,
  Spinner,
  Stat,
  statusTone,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { get, patch, post } from "@/services/api";
import { fmtDate, fmtDateTime } from "@/utils/format";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;

type AdminTab = "companies" | "users";

// ======================================================
// DASHBOARD
// ======================================================

export function AdminDashboard() {
  const { data, isLoading } = useQuery({
    queryKey: ["a-dash"],
    queryFn: () => get<Any>("/admin/dashboard"),
  });

  if (isLoading) return <Spinner />;

  const d = data;

  return (
    <>
      <PageHeader
        title="Vue d'ensemble"
        desc="Activité globale de la plateforme (métadonnées uniquement)."
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Stat label="Entreprises" value={d.companies} />
        <Stat label="Actives" value={d.active_companies} tone="pos" />
        <Stat label="Utilisateurs" value={d.users} />
        <Stat
          label="Feedbacks traités"
          value={d.feedbacks.toLocaleString("fr-FR")}
        />
        <Stat label="Importations" value={d.imports} />
        <Stat label="Analyses" value={d.analyses} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Inscriptions (30 jours)" />
          <div className="h-60 p-3">
            {d.signups_30d.length ? (
              <ResponsiveContainer>
                <LineChart data={d.signups_30d}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef0f5" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line
                    dataKey="count"
                    name="Inscriptions"
                    stroke="#3846D4"
                    strokeWidth={2}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <EmptyState title="Aucune inscription récente" />
            )}
          </div>
        </Card>

        <Card>
          <CardHeader title="Répartition par secteur" />
          <div className="h-60 p-3">
            <ResponsiveContainer>
              <BarChart data={d.sectors}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="#eef0f5"
                  vertical={false}
                />
                <XAxis dataKey="sector" tick={{ fontSize: 10 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar
                  dataKey="count"
                  name="Entreprises"
                  fill="#15183A"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <Card className="mt-5">
        <CardHeader title="Inscriptions récentes" />
        <ul className="divide-y divide-slate-100">
          {d.recent_companies.map((c: Any) => (
            <li key={c.id} className="flex justify-between px-5 py-3 text-sm">
              <Link
                className="font-medium text-brand hover:underline"
                to={`/admin/companies/${c.id}`}
              >
                {c.name}
              </Link>
              <span className="text-slate-500">{fmtDate(c.created_at)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

// ======================================================
// GESTION DES ENTREPRISES ET UTILISATEURS
// ======================================================

export function AdminCompanies() {
  const [tab, setTab] = useState<AdminTab>("companies");

  const qc = useQueryClient();

  const [companyQuery, setCompanyQuery] = useState("");
  const [companyActive, setCompanyActive] = useState("");
  const [companyPage, setCompanyPage] = useState(1);

  const [userQuery, setUserQuery] = useState("");
  const [userPage, setUserPage] = useState(1);

  const companyParams = {
    q: companyQuery || undefined,
    active: companyActive === "" ? undefined : companyActive === "1",
    page: companyPage,
    page_size: 20,
  };

  const { data: companiesData, isLoading: companiesLoading } = useQuery({
    queryKey: ["a-comp", companyParams],
    queryFn: () => get<Any>("/admin/companies", companyParams),
    enabled: tab === "companies",
  });

  const { data: usersData, isLoading: usersLoading } = useQuery({
    queryKey: ["a-users", userQuery, userPage],
    queryFn: () =>
      get<Any>("/admin/users", {
        q: userQuery || undefined,
        page: userPage,
        page_size: 20,
      }),
    enabled: tab === "users",
  });

  const toggleCompany = useMutation({
    mutationFn: (v: { id: number; is_active: boolean }) =>
      patch(`/admin/companies/${v.id}`, {
        is_active: v.is_active,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["a-comp"] });
    },
  });

  const toggleUser = useMutation({
    mutationFn: (v: { id: number; is_active: boolean }) =>
      patch(`/admin/users/${v.id}`, undefined, {
        is_active: v.is_active,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["a-users"] });
    },
  });

  return (
    <>
      <PageHeader
        title="Gestion des entreprises"
        desc="Gérez les entreprises inscrites et les comptes utilisateurs de la plateforme."
      />

      {/* Navigation interne */}
      <div className="mb-5 flex flex-wrap gap-2 border-b border-slate-200">
        <button
          type="button"
          onClick={() => setTab("companies")}
          className={`border-b-2 px-4 py-3 text-sm font-medium transition ${
            tab === "companies"
              ? "border-brand text-brand"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          Entreprises
        </button>

        <button
          type="button"
          onClick={() => setTab("users")}
          className={`border-b-2 px-4 py-3 text-sm font-medium transition ${
            tab === "users"
              ? "border-brand text-brand"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          Utilisateurs
        </button>
      </div>

      {/* VUE ENTREPRISES */}
      {tab === "companies" && (
        <>
          <Card className="mb-4 flex flex-wrap gap-3 p-4">
            <Input
              className="max-w-xs"
              placeholder="Rechercher une entreprise..."
              value={companyQuery}
              onChange={(e) => {
                setCompanyQuery(e.target.value);
                setCompanyPage(1);
              }}
              aria-label="Recherche entreprise"
            />

            <Select
              className="w-44"
              value={companyActive}
              onChange={(e) => {
                setCompanyActive(e.target.value);
                setCompanyPage(1);
              }}
              aria-label="Statut entreprise"
            >
              <option value="">Tous les statuts</option>
              <option value="1">Actives</option>
              <option value="0">Désactivées</option>
            </Select>
          </Card>

          <Card>
            {companiesLoading ? (
              <Spinner />
            ) : !companiesData?.items?.length ? (
              <EmptyState title="Aucune entreprise trouvée" />
            ) : (
              <>
                <Table>
                  <thead>
                    <tr>
                      <Th>Entreprise</Th>
                      <Th>Responsable</Th>
                      <Th>E-mail</Th>
                      <Th>Secteur</Th>
                      <Th>Inscription</Th>
                      <Th>Utilisateurs</Th>
                      <Th>Feedbacks</Th>
                      <Th>Statut</Th>
                      <Th>Actions</Th>
                    </tr>
                  </thead>

                  <tbody>
                    {companiesData.items.map((c: Any) => (
                      <tr key={c.id}>
                        <Td>
                          <Link
                            className="font-medium text-brand hover:underline"
                            to={`/admin/companies/${c.id}`}
                          >
                            {c.name}
                          </Link>
                        </Td>

                        <Td>{c.owner_name || "—"}</Td>
                        <Td>{c.owner_email || "—"}</Td>
                        <Td>{c.sector || "—"}</Td>
                        <Td>{fmtDate(c.created_at)}</Td>
                        <Td>{c.users}</Td>
                        <Td>{c.feedbacks}</Td>

                        <Td>
                          <Badge tone={c.is_active ? "positive" : "negative"}>
                            {c.is_active ? "Active" : "Désactivée"}
                          </Badge>
                        </Td>

                        <Td>
                          <div className="flex flex-wrap gap-1">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() =>
                                toggleCompany.mutate({
                                  id: c.id,
                                  is_active: !c.is_active,
                                })
                              }
                            >
                              {c.is_active ? "Désactiver" : "Activer"}
                            </Button>

                            <Link
                              to={`/admin/companies/${c.id}`}
                              className="inline-flex items-center rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Détails
                            </Link>
                          </div>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>

                <Pager
                  page={companyPage}
                  pageSize={20}
                  total={companiesData.total}
                  onChange={setCompanyPage}
                />
              </>
            )}
          </Card>
        </>
      )}

      {/* VUE UTILISATEURS */}
      {tab === "users" && (
        <>
          <Card className="mb-4 p-4">
            <Input
              className="max-w-xs"
              placeholder="Rechercher par nom ou e-mail..."
              value={userQuery}
              onChange={(e) => {
                setUserQuery(e.target.value);
                setUserPage(1);
              }}
              aria-label="Recherche utilisateur"
            />
          </Card>

          <Card>
            {usersLoading ? (
              <Spinner />
            ) : !usersData?.items?.length ? (
              <EmptyState title="Aucun utilisateur trouvé" />
            ) : (
              <>
                <Table>
                  <thead>
                    <tr>
                      <Th>Utilisateur</Th>
                      <Th>E-mail</Th>
                      <Th>Entreprise</Th>
                      <Th>Rôle</Th>
                      <Th>Dernière connexion</Th>
                      <Th>Statut</Th>
                      <Th>Actions</Th>
                    </tr>
                  </thead>

                  <tbody>
                    {usersData.items.map((u: Any) => (
                      <tr key={u.id}>
                        <Td className="font-medium">{u.full_name || "—"}</Td>

                        <Td>{u.email}</Td>
                        <Td>{u.company || "—"}</Td>

                        <Td>
                          <Badge>{u.role}</Badge>
                        </Td>

                        <Td>{fmtDateTime(u.last_login)}</Td>

                        <Td>
                          <Badge tone={u.is_active ? "positive" : "negative"}>
                            {u.is_active ? "Actif" : "Désactivé"}
                          </Badge>
                        </Td>

                        <Td>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              toggleUser.mutate({
                                id: u.id,
                                is_active: !u.is_active,
                              })
                            }
                          >
                            {u.is_active ? "Désactiver" : "Activer"}
                          </Button>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>

                <Pager
                  page={userPage}
                  pageSize={20}
                  total={usersData.total}
                  onChange={setUserPage}
                />
              </>
            )}
          </Card>
        </>
      )}
    </>
  );
}

// ======================================================
// DETAIL ENTREPRISE + CONFIGURATION APIFY
// ======================================================

export function AdminCompanyDetail() {
  const { id } = useParams();

  const { data: c, isLoading } = useQuery({
    queryKey: ["a-comp1", id],
    queryFn: () => get<Any>(`/admin/companies/${id}`),
  });

  const [apifyToken, setApifyToken] = useState("");
  const [showToken, setShowToken] = useState(false);
  const [draftReady, setDraftReady] = useState(false);

  if (isLoading) return <Spinner />;
  if (!c) return <EmptyState title="Entreprise introuvable" />;

  const members = c.members || [];

  return (
    <>
      <PageHeader
        title={c.name}
        desc={`${c.sector || "Secteur non renseigné"} · ${c.city || ""} ${c.country || ""}`}
        actions={
          <Badge tone={c.is_active ? "positive" : "negative"}>
            {c.is_active ? "Entreprise active" : "Entreprise désactivée"}
          </Badge>
        }
      />

      <p className="mb-5 rounded-lg border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
        Les informations présentées ici concernent uniquement la gestion de
        l'entreprise. Le contenu des feedbacks reste confidentiel.
      </p>

      {/* STATISTIQUES */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Stat label="Utilisateurs" value={c.users ?? members.length} />
        <Stat label="Feedbacks" value={c.feedbacks ?? 0} />
        <Stat label="Date d'inscription" value={fmtDate(c.created_at)} />
      </div>

      {/* INFORMATIONS GÉNÉRALES */}
      <Card className="mt-5">
        <CardHeader title="Informations générales" />

        <div className="grid gap-4 p-5 sm:grid-cols-2">
          <div>
            <p className="text-xs text-slate-500">Nom de l'entreprise</p>
            <p className="mt-1 font-medium text-slate-900">{c.name}</p>
          </div>

          <div>
            <p className="text-xs text-slate-500">Secteur d'activité</p>
            <p className="mt-1 font-medium text-slate-900">
              {c.sector || "Non renseigné"}
            </p>
          </div>

          <div>
            <p className="text-xs text-slate-500">Localisation</p>
            <p className="mt-1 font-medium text-slate-900">
              {[c.city, c.country].filter(Boolean).join(", ") ||
                "Non renseignée"}
            </p>
          </div>

          <div>
            <p className="text-xs text-slate-500">Date de création</p>
            <p className="mt-1 font-medium text-slate-900">
              {fmtDate(c.created_at)}
            </p>
          </div>
        </div>
      </Card>

      {/* TOKEN APIFY */}
      <Card className="mt-5">
        <CardHeader title="Token Apify" />

        <div className="p-5">
          <label className="mb-2 block text-sm font-medium text-slate-700">
            Token API Apify
          </label>

          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type={showToken ? "text" : "password"}
              value={apifyToken}
              onChange={(e) => {
                setApifyToken(e.target.value);
                setDraftReady(false);
              }}
              placeholder="Saisir le token Apify..."
              autoComplete="off"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />

            <Button variant="outline" onClick={() => setShowToken((v) => !v)}>
              {showToken ? "Masquer" : "Afficher"}
            </Button>

            <Button
              disabled={!apifyToken.trim()}
              onClick={() => setDraftReady(true)}
            >
              Ajouter
            </Button>
          </div>

          {draftReady && (
            <p className="mt-2 text-xs text-amber-700">
              Token saisi, mais pas encore enregistré sur le serveur.
            </p>
          )}
        </div>
      </Card>

      {/* UTILISATEURS */}
      <Card className="mt-5">
        <CardHeader
          title={`Utilisateurs de l'entreprise (${members.length})`}
        />

        {members.length === 0 ? (
          <EmptyState title="Aucun utilisateur associé" />
        ) : (
          <div className="divide-y divide-slate-100">
            {members.slice(0, 5).map((m: Any) => (
              <div
                key={m.user_id}
                className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
              >
                <div>
                  <p className="text-sm font-medium text-slate-900">
                    {m.full_name}
                  </p>
                  <p className="text-xs text-slate-500">{m.email}</p>
                </div>

                <Badge>{m.role}</Badge>
              </div>
            ))}

            {members.length > 5 && (
              <p className="px-5 py-3 text-xs text-slate-500">
                Et {members.length - 5} autre(s) utilisateur(s).
              </p>
            )}
          </div>
        )}
      </Card>
    </>
  );
}

// ======================================================
// ANCIENNE ROUTE UTILISATEURS - COMPATIBILITE
// ======================================================

export function AdminUsers() {
  return <AdminCompanies />;
}

// ======================================================
// MONITORING
// ======================================================

export function AdminMonitoring() {
  const { data, isLoading } = useQuery({
    queryKey: ["a-mon"],
    queryFn: () => get<Any>("/admin/monitoring"),
    refetchInterval: 15000,
  });

  if (isLoading) return <Spinner />;

  const t = data.tasks;

  return (
    <>
      <PageHeader title="Monitoring" desc="Rafraîchi toutes les 15 secondes." />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat
          label="Backend"
          value={data.backend.status.toUpperCase()}
          tone="pos"
        />
        <Stat
          label="PostgreSQL"
          value={data.database.status.toUpperCase()}
          tone={data.database.status === "ok" ? "pos" : "neg"}
        />
        <Stat label="Tâches en attente" value={t.pending} />
        <Stat label="Terminées" value={t.completed} tone="pos" />
        <Stat
          label="Échouées"
          value={t.failed}
          tone={t.failed ? "neg" : "neu"}
        />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Pipeline NLP" />

          <Table>
            <thead>
              <tr>
                <Th>Module</Th>
                <Th>Modèle</Th>
                <Th>Statut</Th>
                <Th>Poids</Th>
              </tr>
            </thead>

            <tbody>
              {data.nlp.map((m: Any) => (
                <tr key={m.task}>
                  <Td>{m.task}</Td>
                  <Td className="text-xs">
                    {m.name} v{m.version}
                  </Td>
                  <Td>
                    <Badge tone={statusTone(m.status)}>{m.status}</Badge>
                  </Td>
                  <Td>
                    {m.weights_present ? "présents" : "—"}
                    {m.error && <p className="text-xs text-neg">{m.error}</p>}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>

        <Card>
          <CardHeader title="Connecteurs" />

          {!data.connectors.length ? (
            <EmptyState
              title="Aucun connecteur connecté"
              desc="Aucune entreprise n'a de connecteur actif."
            />
          ) : (
            <ul className="divide-y">
              {data.connectors.map((c: Any) => (
                <li
                  key={c.kind}
                  className="flex justify-between px-5 py-3 text-sm"
                >
                  {c.kind}
                  <Badge>{c.connected_companies} entreprise(s)</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Erreurs récentes (7 jours)" />

          {!data.recent_errors.length ? (
            <EmptyState title="Aucune erreur" />
          ) : (
            <ul className="divide-y">
              {data.recent_errors.map((e: Any, i: number) => (
                <li key={i} className="px-5 py-3 text-sm">
                  <span className="font-medium text-neg">{e.action}</span>{" "}
                  <span className="text-xs text-slate-400">
                    {fmtDateTime(e.created_at)}
                  </span>
                  <p className="text-xs text-slate-500">
                    {JSON.stringify(e.detail)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

// ======================================================
// MODELES
// ======================================================

export function AdminModels() {
  const qc = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ["a-models"],
    queryFn: () => get<Any[]>("/admin/models"),
  });

  const reload = useMutation({
    mutationFn: () => post("/admin/models/reload"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["a-models"] }),
  });

  return (
    <>
      <PageHeader
        title="Modèles"
        desc="Versions de modèles enregistrées. Déposez vos poids dans backend/app/nlp/weights/ puis rechargez (voir docs/NLP.md)."
        actions={
          <Button
            variant="outline"
            loading={reload.isPending}
            onClick={() => reload.mutate()}
          >
            Recharger les poids
          </Button>
        }
      />

      <Card>
        {isLoading ? (
          <Spinner />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Tâche</Th>
                <Th>Modèle</Th>
                <Th>Version</Th>
                <Th>Statut</Th>
                <Th>Métriques</Th>
                <Th>Chemin des poids</Th>
                <Th>Entraîné le</Th>
              </tr>
            </thead>

            <tbody>
              {data!.map((m) => (
                <tr key={m.id}>
                  <Td>{m.task}</Td>
                  <Td>{m.name}</Td>
                  <Td>{m.version}</Td>
                  <Td>
                    <Badge tone={statusTone(m.status)}>{m.status}</Badge>
                  </Td>
                  <Td className="text-xs">
                    {m.metrics ? JSON.stringify(m.metrics) : "—"}
                  </Td>
                  <Td
                    className="max-w-[240px] truncate text-xs text-slate-500"
                    title={m.weights_path}
                  >
                    {m.weights_path}
                  </Td>
                  <Td>{fmtDate(m.trained_at)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </>
  );
}

// ======================================================
// LOGS & AUDIT
// ======================================================

export function AdminAudit() {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);

  const { data, isLoading } = useQuery({
    queryKey: ["a-audit", action, page],
    queryFn: () =>
      get<Any>("/admin/audit-logs", {
        action: action || undefined,
        page,
        page_size: 50,
      }),
  });

  return (
    <>
      <PageHeader title="Logs & audit" />

      <Card className="mb-4 p-4">
        <Select
          className="max-w-xs"
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setPage(1);
          }}
          aria-label="Catégorie"
        >
          <option value="">Toutes les actions</option>
          {[
            "auth.",
            "company.",
            "import.",
            "analysis.",
            "admin.",
            "connector.",
          ].map((a) => (
            <option key={a} value={a}>
              {a}*
            </option>
          ))}
        </Select>
      </Card>

      <Card>
        {isLoading ? (
          <Spinner />
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Date</Th>
                  <Th>Action</Th>
                  <Th>Utilisateur</Th>
                  <Th>Entreprise</Th>
                  <Th>Détail</Th>
                </tr>
              </thead>

              <tbody>
                {data.items.map((l: Any) => (
                  <tr key={l.id}>
                    <Td className="whitespace-nowrap">
                      {fmtDateTime(l.created_at)}
                    </Td>
                    <Td>
                      <Badge
                        tone={l.action.includes("failed") ? "negative" : "gray"}
                      >
                        {l.action}
                      </Badge>
                    </Td>
                    <Td>{l.user_id ?? "—"}</Td>
                    <Td>{l.company_id ?? "—"}</Td>
                    <Td
                      className="max-w-[360px] truncate text-xs text-slate-500"
                      title={JSON.stringify(l.detail)}
                    >
                      {JSON.stringify(l.detail)}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>

            <Pager
              page={page}
              pageSize={50}
              total={data.total}
              onChange={setPage}
            />
          </>
        )}
      </Card>
    </>
  );
}
