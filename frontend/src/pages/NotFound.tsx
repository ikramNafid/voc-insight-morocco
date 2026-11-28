import { Link } from "react-router-dom";
import { Button } from "@/components/ui";
export const NotFound = () => (
  <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-center">
    <p className="font-display text-5xl font-semibold text-ink">404</p><p className="text-slate-500">Cette page n'existe pas.</p>
    <Button asChild><Link to="/">Retour à l'accueil</Link></Button>
  </div>
);
