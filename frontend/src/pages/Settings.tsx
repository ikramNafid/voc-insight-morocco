import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  ErrorBox,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Table,
  Tabs,
  Td,
  Th,
} from "@/components/ui";
import {
  Building2,
  Bell,
  Palette,
  Brain,
  Users,
  ShieldCheck,
  LockKeyhole,
  UserPlus,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { get, patch, post, put } from "@/services/api";
import { errMsg, fmtDateTime } from "@/utils/format";
import {
  AnalysisForm,
  BrandForm,
  GeneralForm,
  saveSettings,
  settingsPayload,
  useCustomInit,
  useProfile,
  useSettings,
  type Profile,
  type SettingsData,
} from "./Forms";

interface Member {
  user_id: number;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  last_login: string | null;
}

const ROLE_LABELS: Record<string, string> = {
  owner: "Propriétaire",
  admin: "Administrateur",
  analyst: "Analyste",
};

const Ok = ({ m }: { m: boolean }) =>
  m ? (
    <span className="flex items-center gap-1 text-sm font-medium text-pos">
      <ShieldCheck className="h-4 w-4" />
      Enregistré
    </span>
  ) : null;

function SectionIntro({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="mb-5">
      <h2 className="text-base font-semibold text-ink">{title}</h2>
      <p className="mt-1 text-sm text-slate-500">{description}</p>
    </div>
  );
}

function Members() {
  const { user } = useAuth();
  const qc = useQueryClient();

  const q = useQuery({
    queryKey: ["members"],
    queryFn: () => get<Member[]>("/companies/members"),
  });

  const [f, setF] = useState({
    email: "",
    full_name: "",
    role: "analyst",
    password: "",
  });

  const add = useMutation({
    mutationFn: () => post("/companies/members", f),
    onSuccess: () => {
      setF({
        email: "",
        full_name: "",
        role: "analyst",
        password: "",
      });
      qc.invalidateQueries({ queryKey: ["members"] });
    },
  });

  const upd = useMutation({
    mutationFn: (v: { id: number; role?: string; is_active?: boolean }) =>
      patch(`/companies/members/${v.id}`, {
        role: v.role,
        is_active: v.is_active,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["members"] }),
  });

  const canManage = user?.role === "owner" || user?.role === "admin";

  return (
    <div className="space-y-5">
      <Card className="overflow-hidden">
        <CardHeader
          title="Membres de l'entreprise"
          desc="Consultez les utilisateurs ayant accès à votre espace et gérez leurs autorisations."
        />

        {q.isLoading ? (
          <div className="p-8">
            <Spinner />
          </div>
        ) : q.isError ? (
          <div className="p-5">
            <ErrorBox message={errMsg(q.error)} />
            <Button
              className="mt-3"
              variant="outline"
              onClick={() => q.refetch()}
            >
              <RefreshCw className="mr-2 h-4 w-4" />
              Réessayer
            </Button>
          </div>
        ) : !q.data?.length ? (
          <div className="p-8 text-center">
            <Users className="mx-auto mb-3 h-8 w-8 text-slate-300" />
            <p className="font-medium text-ink">Aucun membre trouvé</p>
            <p className="mt-1 text-sm text-slate-500">
              Les utilisateurs de votre entreprise apparaîtront ici.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr>
                  <Th>Utilisateur</Th>
                  <Th>Rôle</Th>
                  <Th>Dernière connexion</Th>
                  <Th>Statut</Th>
                  <Th>Actions</Th>
                </tr>
              </thead>
              <tbody>
                {q.data.map((m) => (
                  <tr key={m.user_id}>
                    <Td>
                      <div>
                        <p className="font-medium text-ink">{m.full_name}</p>
                        <p className="text-xs text-slate-500">{m.email}</p>
                      </div>
                    </Td>

                    <Td>
                      {canManage &&
                      m.role !== "owner" &&
                      m.user_id !== user?.id ? (
                        <Select
                          className="h-9 min-w-32"
                          value={m.role}
                          onChange={(e) =>
                            upd.mutate({
                              id: m.user_id,
                              role: e.target.value,
                            })
                          }
                        >
                          <option value="analyst">Analyste</option>
                          {user?.role === "owner" && (
                            <option value="admin">Administrateur</option>
                          )}
                        </Select>
                      ) : (
                        <Badge
                          tone={
                            m.role === "owner"
                              ? "brand"
                              : m.role === "admin"
                                ? "positive"
                                : "gray"
                          }
                        >
                          {ROLE_LABELS[m.role] || m.role}
                        </Badge>
                      )}
                    </Td>

                    <Td>
                      <span className="text-sm text-slate-500">
                        {m.last_login
                          ? fmtDateTime(m.last_login)
                          : "Jamais connecté"}
                      </span>
                    </Td>

                    <Td>
                      <Badge tone={m.is_active ? "positive" : "negative"}>
                        {m.is_active ? "Actif" : "Désactivé"}
                      </Badge>
                    </Td>

                    <Td>
                      {canManage &&
                        m.role !== "owner" &&
                        m.user_id !== user?.id && (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={upd.isPending}
                            onClick={() =>
                              upd.mutate({
                                id: m.user_id,
                                is_active: !m.is_active,
                              })
                            }
                          >
                            {m.is_active ? "Désactiver" : "Réactiver"}
                          </Button>
                        )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}

        {upd.isError && (
          <div className="border-t border-slate-100 p-4">
            <ErrorBox message={errMsg(upd.error)} />
          </div>
        )}
      </Card>

      {canManage && (
        <Card className="overflow-hidden">
          <CardHeader
            title="Ajouter un membre"
            desc="Créez un accès pour un nouveau collaborateur de votre entreprise."
          />

          <form
            className="grid gap-4 p-5 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              add.mutate();
            }}
          >
            <Field label="Nom complet">
              <Input
                required
                value={f.full_name}
                placeholder="Ex. : Jean Dupont"
                onChange={(e) => setF({ ...f, full_name: e.target.value })}
              />
            </Field>

            <Field label="Adresse e-mail">
              <Input
                type="email"
                required
                value={f.email}
                placeholder="nom@entreprise.com"
                onChange={(e) => setF({ ...f, email: e.target.value })}
              />
            </Field>

            <Field label="Rôle">
              <Select
                value={f.role}
                onChange={(e) => setF({ ...f, role: e.target.value })}
              >
                <option value="analyst">Analyste</option>
                {user?.role === "owner" && (
                  <option value="admin">Administrateur</option>
                )}
              </Select>
            </Field>

            <Field
              label="Mot de passe initial"
              hint="Communiquez-le au collaborateur de manière sécurisée."
            >
              <Input
                type="password"
                required
                value={f.password}
                placeholder="Mot de passe"
                onChange={(e) => setF({ ...f, password: e.target.value })}
              />
            </Field>

            {add.isError && (
              <div className="sm:col-span-2">
                <ErrorBox message={errMsg(add.error)} />
              </div>
            )}

            {add.isSuccess && (
              <p className="text-sm text-pos sm:col-span-2">
                Le membre a été ajouté avec succès.
              </p>
            )}

            <div className="sm:col-span-2">
              <Button type="submit" loading={add.isPending}>
                <UserPlus className="mr-2 h-4 w-4" />
                Ajouter le membre
              </Button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}

function Security() {
  const [f, setF] = useState({
    current_password: "",
    new_password: "",
  });

  const m = useMutation({
    mutationFn: () => post("/auth/change-password", f),
    onSuccess: () =>
      setF({
        current_password: "",
        new_password: "",
      }),
  });

  return (
    <Card className="max-w-xl overflow-hidden">
      <CardHeader
        title="Modifier le mot de passe"
        desc="Mettez à jour votre mot de passe pour sécuriser votre compte."
      />

      <form
        className="space-y-4 p-5"
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate();
        }}
      >
        {m.isError && <ErrorBox message={errMsg(m.error)} />}

        {m.isSuccess && (
          <div className="rounded-lg border border-emerald-100 bg-emerald-50 p-3 text-sm text-emerald-700">
            Votre mot de passe a été modifié avec succès.
          </div>
        )}

        <Field label="Mot de passe actuel">
          <Input
            type="password"
            required
            value={f.current_password}
            onChange={(e) => setF({ ...f, current_password: e.target.value })}
          />
        </Field>

        <Field
          label="Nouveau mot de passe"
          hint="Utilisez au moins 8 caractères, avec des lettres et des chiffres."
        >
          <Input
            type="password"
            required
            minLength={8}
            value={f.new_password}
            onChange={(e) => setF({ ...f, new_password: e.target.value })}
          />
        </Field>

        <div className="pt-2">
          <Button type="submit" loading={m.isPending}>
            <LockKeyhole className="mr-2 h-4 w-4" />
            Mettre à jour le mot de passe
          </Button>
        </div>
      </form>
    </Card>
  );
}

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const qc = useQueryClient();

  const canEdit = user?.role === "owner" || user?.role === "admin";

  const [tab, setTab] = useState("profile");

  const prof = useProfile();
  const sets = useSettings();

  const [p, setP] = useState<Profile | null>(null);
  const [s, setS] = useState<SettingsData | null>(null);

  const [custom, setCustom] = useCustomInit(sets.data);

  useEffect(() => {
    if (prof.data) setP(prof.data);
  }, [prof.data]);

  useEffect(() => {
    if (sets.data) setS(sets.data);
  }, [sets.data]);

  const saveP = useMutation({
    mutationFn: () =>
      put("/companies/profile", {
        ...p,
        has_logo: undefined,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profile"] }),
  });

  const saveS = useMutation({
    mutationFn: () =>
      saveSettings(
        settingsPayload(s!, custom, {
          notifications: s!.notifications,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }),
  });

  if (prof.isLoading || sets.isLoading || !p || !s) {
    return (
      <div className="flex min-h-64 items-center justify-center">
        <Spinner />
      </div>
    );
  }

  if (prof.isError || sets.isError) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Paramètres"
          desc="Gérez les préférences et les accès de votre entreprise."
        />
        <ErrorBox
          message={prof.isError ? errMsg(prof.error) : errMsg(sets.error)}
        />
        <Button
          variant="outline"
          onClick={() => {
            prof.refetch();
            sets.refetch();
          }}
        >
          <RefreshCw className="mr-2 h-4 w-4" />
          Réessayer
        </Button>
      </div>
    );
  }

  const SaveBar = ({
    m,
    onSave,
  }: {
    m: {
      isPending: boolean;
      isError: boolean;
      isSuccess: boolean;
      error: unknown;
    };
    onSave: () => void;
  }) => (
    <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-5">
      {canEdit ? (
        <Button onClick={onSave} loading={m.isPending}>
          Enregistrer les modifications
        </Button>
      ) : (
        <p className="text-sm text-slate-500">
          Lecture seule : seuls les administrateurs peuvent modifier ces
          paramètres.
        </p>
      )}

      <Ok m={m.isSuccess} />

      {m.isError && (
        <div className="w-full">
          <ErrorBox message={errMsg(m.error)} />
        </div>
      )}
    </div>
  );

  const notif = s.notifications || {};

  const tabs = [
    { id: "profile", label: "Profil" },
    { id: "brand", label: "Identité de marque" },
    { id: "analysis", label: "Analyses" },
    { id: "users", label: "Utilisateurs" },
    { id: "notifications", label: "Notifications" },
    { id: "security", label: "Sécurité" },
  ];

  const tabDescriptions: Record<string, string> = {
    profile: "Informations générales de votre entreprise.",
    brand: "Personnalisez l'identité visuelle de votre espace.",
    analysis: "Configurez les paramètres utilisés lors des analyses.",
    users: "Gérez les membres et leurs autorisations.",
    notifications: "Choisissez les événements pour lesquels être notifié.",
    security: "Protégez votre compte et gérez vos accès.",
  };

  return (
    <>
      <PageHeader
        title="Paramètres"
        desc="Gérez votre entreprise, vos préférences et la sécurité de votre espace."
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex items-center gap-3">
          <div className="rounded-xl bg-slate-100 p-3">
            <Building2 className="h-5 w-5 text-slate-600" />
          </div>
          <div>
            <p className="text-sm font-semibold text-ink">Espace entreprise</p>
            <p className="text-xs text-slate-500">
              Connecté en tant que {user?.full_name || user?.email}
            </p>
          </div>
        </div>

        <Badge tone={canEdit ? "positive" : "gray"}>
          {canEdit ? "Administrateur" : "Accès membre"}
        </Badge>
      </div>

      <div className="mb-5">
        <Tabs value={tab} onChange={setTab} tabs={tabs} />
      </div>

      <div className="mb-4 flex items-center gap-3">
        <div className="rounded-xl bg-slate-100 p-3">
          {tab === "profile" && (
            <Building2 className="h-5 w-5 text-slate-600" />
          )}
          {tab === "brand" && <Palette className="h-5 w-5 text-slate-600" />}
          {tab === "analysis" && <Brain className="h-5 w-5 text-slate-600" />}
          {tab === "users" && <Users className="h-5 w-5 text-slate-600" />}
          {tab === "notifications" && (
            <Bell className="h-5 w-5 text-slate-600" />
          )}
          {tab === "security" && (
            <LockKeyhole className="h-5 w-5 text-slate-600" />
          )}
        </div>

        <div>
          <h2 className="font-semibold text-ink">
            {tabs.find((item) => item.id === tab)?.label}
          </h2>
          <p className="text-sm text-slate-500">{tabDescriptions[tab]}</p>
        </div>
      </div>

      {tab === "profile" && (
        <Card className="p-5 sm:p-6">
          <SectionIntro
            title="Informations de l'entreprise"
            description="Modifiez les informations générales associées à votre espace."
          />
          <GeneralForm p={p} onChange={setP} />
          <SaveBar m={saveP} onSave={() => saveP.mutate()} />
        </Card>
      )}

      {tab === "brand" && (
        <Card className="p-5 sm:p-6">
          <SectionIntro
            title="Identité de marque"
            description="Adaptez les éléments visuels de votre entreprise."
          />
          <BrandForm p={p} onChange={setP} />
          <SaveBar m={saveP} onSave={() => saveP.mutate()} />
        </Card>
      )}

      {tab === "analysis" && (
        <Card className="p-5 sm:p-6">
          <SectionIntro
            title="Configuration des analyses"
            description="Définissez les paramètres utilisés pour traiter et interpréter les avis clients."
          />
          <AnalysisForm
            s={s}
            onChange={setS}
            custom={custom}
            setCustom={setCustom}
          />
          <SaveBar m={saveS} onSave={() => saveS.mutate()} />
        </Card>
      )}

      {tab === "users" && <Members />}

      {tab === "notifications" && (
        <Card className="max-w-2xl p-5 sm:p-6">
          <SectionIntro
            title="Préférences de notification"
            description="Choisissez les événements pour lesquels vous souhaitez recevoir une notification dans l'application."
          />

          <div className="divide-y divide-slate-100">
            {[
              {
                key: "analysis_done",
                label: "Analyse terminée",
                description:
                  "Être informé lorsqu'un traitement d'analyse est terminé.",
              },
              {
                key: "alerts",
                label: "Alertes de satisfaction",
                description:
                  "Être informé lorsqu'une évolution négative est détectée.",
              },
              {
                key: "recommendations",
                label: "Nouvelles recommandations prioritaires",
                description:
                  "Être informé lorsqu'une recommandation importante est générée.",
              },
            ].map((item) => (
              <label
                key={item.key}
                className="flex cursor-pointer items-start gap-3 py-4"
              >
                <input
                  type="checkbox"
                  className="mt-1 h-4 w-4 accent-indigo-600"
                  checked={notif[item.key] !== false}
                  onChange={(e) =>
                    setS({
                      ...s,
                      notifications: {
                        ...notif,
                        [item.key]: e.target.checked,
                      },
                    })
                  }
                />

                <span>
                  <span className="block text-sm font-medium text-ink">
                    {item.label}
                  </span>
                  <span className="mt-1 block text-xs text-slate-500">
                    {item.description}
                  </span>
                </span>
              </label>
            ))}
          </div>

          <SaveBar m={saveS} onSave={() => saveS.mutate()} />
        </Card>
      )}

      {tab === "security" && (
        <div className="space-y-5">
          <Security />

          <Card className="max-w-xl overflow-hidden">
            <CardHeader
              title="Session"
              desc="Déconnectez-vous de votre espace sur cet appareil."
            />
            <div className="flex flex-wrap items-center justify-between gap-4 p-5">
              <div className="flex items-center gap-3">
                <div className="rounded-lg bg-slate-100 p-2">
                  <LockKeyhole className="h-5 w-5 text-slate-600" />
                </div>
                <div>
                  <p className="text-sm font-medium text-ink">Déconnexion</p>
                  <p className="text-xs text-slate-500">
                    Vous devrez vous reconnecter pour accéder à votre espace.
                  </p>
                </div>
              </div>

              <Button variant="outline" onClick={logout}>
                Se déconnecter
              </Button>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
