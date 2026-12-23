import { useState, type ReactNode } from "react";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Globe, LogOut, Menu, Moon, Search, Sun, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router-dom";
import { getNavGroupsForRole, type UserRole } from "../../config/navigation";
import { setDocumentDirection } from "../../i18n";
import { cn, getInitials } from "../../lib/format";

export interface ShellUser {
  username: string;
  full_name: string;
  role: UserRole;
}

export interface AppShellProps {
  user: ShellUser;
  children: ReactNode;
  searchQuery?: string;
  onSearchChange?: (value: string) => void;
  onSearchSubmit?: (value: string) => void;
  onLogout?: () => void;
  theme?: "light" | "dark";
  onToggleTheme?: () => void;
}

export function AppShell({
  user,
  children,
  searchQuery = "",
  onSearchChange,
  onSearchSubmit,
  onLogout,
  theme = "light",
  onToggleTheme,
}: AppShellProps) {
  const { t, i18n } = useTranslation();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const groups = getNavGroupsForRole(user.role);

  const handleToggleLanguage = () => {
    const nextLang = i18n.language === "ur" ? "en" : "ur";
    i18n.changeLanguage(nextLang);
    setDocumentDirection(nextLang);
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-sidebar-bg px-3 py-5 text-sidebar-text">
      <div className="mb-5 px-2.5">
        <span className="text-[16px] font-semibold tracking-tight text-white">
          {t("appName")}
        </span>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 space-y-5 overflow-y-auto">
        {groups.map((group) => (
          <div key={group.id}>
            {group.labelKey && (
              <p className="mt-0 mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-sidebar-heading">
                {t(group.labelKey)}
              </p>
            )}
            <ul className="m-0 list-none space-y-0.5 p-0">
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.id}>
                    <NavLink
                      to={item.to}
                      end={item.to === "/"}
                      onClick={() => setMobileNavOpen(false)}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-2.5 rounded-control px-2.5 py-2 text-[14px] transition-colors duration-150",
                          isActive
                            ? "bg-sidebar-active font-medium text-sidebar-active-text"
                            : "text-sidebar-text hover:bg-sidebar-active/60 hover:text-white"
                        )
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{t(item.labelKey)}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      {/* Fixed 220px Desktop Dark Navy Sidebar */}
      <aside className="hidden w-[220px] shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile / Tablet Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-[220px] shrink-0">{sidebarContent}</div>
          <div
            className="flex-1 bg-black/40"
            onClick={() => setMobileNavOpen(false)}
            aria-hidden="true"
          />
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation menu"
            className="absolute top-3 end-3 rounded-control bg-surface p-1.5 text-ink"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* White Top Bar */}
        <header className="flex h-16 items-center justify-between gap-4 border-b border-border bg-surface px-6">
          <div className="flex flex-1 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label={t("topbar.openMenu")}
              className="inline-flex h-9 w-9 items-center justify-center rounded-control border border-border text-ink lg:hidden cursor-pointer"
            >
              <Menu className="h-4 w-4" aria-hidden="true" />
            </button>

            <form
              role="search"
              onSubmit={(e) => {
                e.preventDefault();
                onSearchSubmit?.(searchQuery);
              }}
              className="flex w-full max-w-sm items-center gap-2 rounded-control border border-border-control bg-surface px-3 py-1.5"
            >
              <label
                htmlFor="global-workspace-search"
                className="flex items-center gap-1.5 text-[12px] font-medium text-ink-secondary whitespace-nowrap"
              >
                <Search className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("topbar.searchLabel")}</span>
              </label>
              <input
                id="global-workspace-search"
                type="search"
                value={searchQuery}
                onChange={(e) => onSearchChange?.(e.target.value)}
                placeholder={t("topbar.searchPlaceholder")}
                className="w-full min-w-0 border-0 bg-transparent text-[13px] text-ink placeholder:text-ink-placeholder focus:outline-none"
              />
            </form>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleToggleLanguage}
              aria-label={t("topbar.switchLanguage")}
              className="inline-flex h-8 items-center gap-1 rounded-control border border-border px-2 text-[12px] font-medium text-ink-secondary hover:bg-surface-subtle hover:text-ink cursor-pointer"
            >
              <Globe className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{i18n.language === "ur" ? "UR" : "EN"}</span>
            </button>

            {onToggleTheme && (
              <button
                type="button"
                onClick={onToggleTheme}
                aria-label={t("topbar.toggleTheme")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-control border border-border text-ink-secondary hover:bg-surface-subtle hover:text-ink cursor-pointer"
              >
                {theme === "dark" ? (
                  <Sun className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Moon className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            )}

            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <button
                  type="button"
                  aria-label={`${user.full_name || user.username} user menu`}
                  className="flex items-center gap-2.5 rounded-control px-2 py-1 text-start hover:bg-surface-subtle cursor-pointer"
                >
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-[12px] font-semibold text-white">
                    {getInitials(user.full_name, user.username)}
                  </span>
                  <span className="hidden sm:block leading-tight">
                    <span className="block text-[13px] font-semibold text-ink">
                      {user.full_name || user.username}
                    </span>
                    <span className="block text-[12px] capitalize text-ink-secondary">
                      {user.role}
                    </span>
                  </span>
                </button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content
                  align="end"
                  className="z-50 min-w-[160px] rounded-panel border border-border bg-surface p-1.5 shadow-overlay"
                >
                  <DropdownMenu.Item
                    onSelect={() => onLogout?.()}
                    className="flex cursor-pointer items-center gap-2 rounded-control px-2.5 py-1.5 text-[13px] text-danger-text outline-none hover:bg-danger-tint"
                  >
                    <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{t("topbar.signOut")}</span>
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </header>

        {/* Page Content Canvas */}
        <main className="flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}
