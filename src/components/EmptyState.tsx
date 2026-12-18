import type { ComponentType, ReactNode } from "react";
import { useI18n } from "@/i18n";

interface EmptyStateProps {
  // Matches lucide-react's own icon component shape (`size?: string |
  // number`, not just `number`), every icon in this codebase is a
  // lucide-react component passed by reference (e.g. `icon={Blocks}`,
  // never `icon={<Blocks />}`), and narrowing `size` to `number` alone
  // made every one of those a type error despite being correct usage.
  icon: ComponentType<{ size?: number | string; strokeWidth?: number | string }>;
  title: string;
  description: string;
  action?: ReactNode;
}

/**
 * An empty screen is an invitation to act, not an apology, it names
 * what's missing and what to do about it, in the interface's own
 * voice rather than a person's.
 */
export function EmptyState({ icon: Icon, title, description, action }: EmptyStateProps) {
  const { t } = useI18n();
  return (
    <div className="empty-state">
      <div className="empty-state-icon">
        <Icon size={22} strokeWidth={1.5} />
      </div>
      <p className="empty-state-title">{t(title)}</p>
      <p className="empty-state-description">{t(description)}</p>
      {action && <div className="empty-state-action">{action}</div>}
    </div>
  );
}
