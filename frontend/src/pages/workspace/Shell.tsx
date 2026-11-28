import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import {
  Link,
  NavLink,
  Navigate,
  Outlet,
  useLocation,
  useMatch,
  useNavigate,
  useParams,
} from "react-router";

import { useChannels, type Channel } from "../../api/chat";
import { useNotifications } from "../../api/notifications";
import { api, type User } from "../../api/client";
import { ssoStartUrl } from "../../api/sso";
import { ApiError, useWorkspace, useWorkspaces, type Workspace } from "../../api/workspaces";
import { ME } from "../../auth";
import { channelTitle, isConversation } from "../../chat/conversations";
import { TypingContext, useLive, useOnline } from "../../chat/live";
import { badge } from "../../chat/unread";
import { Wordmark } from "../../components/brand";
import { AuthLayout, TextLink } from "../../components/ui";
import { Avatar, ChannelIcon, PresenceDot, RoleBadge } from "../../components/workspace";
import { rememberWorkspace } from "../../lastWorkspace";
import { isAdmin } from "../../roles";

export interface WorkspaceContext {
  workspace: Workspace;
  me: User;
}

function Switcher({ current }: { current: Workspace }) {
  const workspaces = useWorkspaces();
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="workspace-list"
        onClick={() => {
          setOpen((now) => !now);
        }}
        className="flex w-full items-center gap-3 rounded-xl p-2 text-left transition-colors hover:bg-surface focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none"
      >
        <Avatar name={current.name} colorKey={current.slug} />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold">{current.name}</span>
          <span className="block text-xs text-text-subtle">Switch workspace</span>
        </span>
        <svg
          viewBox="0 0 20 20"
          className={`size-4 text-text-subtle transition-transform ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        >
          <path d="M5 8l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" />
        </svg>
      </button>
      {open && (
        <ul
          id="workspace-list"
          className="settle absolute inset-x-0 top-full z-20 mt-1 overflow-hidden rounded-xl border border-border bg-surface-raised p-1 shadow-lg"
        >
          {workspaces.data?.map((workspace) => (
            <li key={workspace.slug}>
              <Link
                to={`/w/${workspace.slug}`}
                aria-current={workspace.slug === current.slug ? "page" : undefined}
                onClick={() => {
                  setOpen(false);
                }}
                className="flex items-center gap-3 rounded-lg p-2 hover:bg-bg-subtle aria-[current=page]:bg-bg-subtle"
              >
                <Avatar name={workspace.name} colorKey={workspace.slug} size="sm" />
                <span className="truncate text-sm font-medium">{workspace.name}</span>
              </Link>
            </li>
          ))}
          <li className="mt-1 border-t border-border pt-1">
            <Link
              to="/w/new"
              className="flex items-center gap-3 rounded-lg p-2 text-sm font-semibold text-accent-text hover:bg-bg-subtle"
            >
              <span className="grid size-7 place-items-center rounded-lg border border-dashed border-border-strong">
                +
              </span>
              New workspace
            </Link>
          </li>
        </ul>
      )}
    </div>
  );
}

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none ${
    isActive ? "bg-surface text-text shadow-sm" : "text-text-muted hover:bg-surface hover:text-text"
  }`;

function ChannelLink({
  slug,
  channel,
  meId,
  online,
}: {
  slug: string;
  channel: Channel;
  meId: number;
  online: Set<number>;
}) {
  const other = channel.kind === "direct" ? channel.people.find((p) => p.id !== meId) : undefined;
  return (
    <li>
      <NavLink to={`/w/${slug}/c/${String(channel.id)}`} className={linkClass}>
        {other ? (
          <PresenceDot online={online.has(other.id)} className="mx-0.5" />
        ) : (
          <ChannelIcon kind={channel.kind} />
        )}
        <span
          className={`truncate ${channel.archived ? "text-text-subtle line-through" : ""} ${
            channel.unread ? "font-semibold text-text" : ""
          }`}
        >
          {channelTitle(channel, meId)}
        </span>
        {channel.unread ? (
          <>
            <span
              aria-hidden="true"
              className="ml-auto rounded-full bg-unread px-1.5 text-xs font-semibold text-on-unread tabular-nums"
            >
              {badge(channel.unread)}
            </span>
            <span className="sr-only">, {channel.unread} unread</span>
          </>
        ) : null}
      </NavLink>
    </li>
  );
}

function SidebarSection({
  id,
  title,
  action,
  children,
}: {
  id: string;
  title: string;
  action: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-1">
      <div className="flex items-center justify-between px-3">
        <h2 id={id} className="text-xs font-semibold tracking-wide text-text-subtle uppercase">
          {title}
        </h2>
        {action}
      </div>
      <ul className="flex flex-col gap-0.5">{children}</ul>
    </section>
  );
}

const sectionAction =
  "rounded-md px-1.5 text-xs font-semibold text-accent-text hover:bg-surface focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none";

function SearchBox({ slug }: { slug: string }) {
  const navigate = useNavigate();
  const [words, setWords] = useState("");
  return (
    <form
      role="search"
      onSubmit={(event) => {
        event.preventDefault();
        if (!words.trim()) return;
        void navigate(`/w/${slug}/search?q=${encodeURIComponent(words.trim())}`);
        setWords("");
      }}
    >
      <label htmlFor="sidebar-search" className="sr-only">
        Search messages and files
      </label>
      <input
        id="sidebar-search"
        type="search"
        value={words}
        onChange={(event) => {
          setWords(event.target.value);
        }}
        placeholder="Search"
        className="h-9 w-full rounded-lg border border-border bg-bg px-3 text-sm outline-none placeholder:text-text-subtle focus-visible:border-focus-ring focus-visible:ring-4 focus-visible:ring-focus-ring/20"
      />
    </form>
  );
}

function NotificationsLink({ slug }: { slug: string }) {
  const notifications = useNotifications(slug);
  const unread = notifications.data?.pages[0]?.unread ?? 0;
  return (
    <NavLink to={`/w/${slug}/notifications`} className={linkClass}>
      <span className={unread ? "font-semibold text-text" : ""}>Notifications</span>
      {unread > 0 && (
        <>
          <span
            aria-hidden="true"
            className="ml-auto rounded-full bg-unread px-1.5 text-xs font-semibold text-on-unread tabular-nums"
          >
            {badge(unread)}
          </span>
          <span className="sr-only">, {unread} unread</span>
        </>
      )}
    </NavLink>
  );
}

function ChannelList({ slug, meId, guest }: { slug: string; meId: number; guest: boolean }) {
  const channels = useChannels(slug);
  const mine = channels.data?.filter((channel) => channel.is_member) ?? [];
  const rooms = mine.filter((channel) => !isConversation(channel));
  const conversations = mine.filter(isConversation);
  const online = useOnline(slug);
  return (
    <>
      {!guest && (
        <SidebarSection
          id="channels-heading"
          title="Channels"
          action={
            <Link to={`/w/${slug}/channels`} className={sectionAction}>
              Browse
            </Link>
          }
        >
          {rooms.map((channel) => (
            <ChannelLink
              key={channel.id}
              slug={slug}
              channel={channel}
              meId={meId}
              online={online}
            />
          ))}
        </SidebarSection>
      )}
      <SidebarSection
        id="conversations-heading"
        title="Direct messages"
        action={
          <Link to={`/w/${slug}/dm`} className={sectionAction}>
            New
          </Link>
        }
      >
        {conversations.map((channel) => (
          <ChannelLink key={channel.id} slug={slug} channel={channel} meId={meId} online={online} />
        ))}
      </SidebarSection>
    </>
  );
}

function Nav({ workspace }: { workspace: Workspace }) {
  const base = `/w/${workspace.slug}`;
  const admin = isAdmin(workspace.role);
  return (
    <nav aria-label="Workspace" className="flex shrink-0 gap-1 overflow-x-auto md:flex-col">
      <NavLink end to={base} className={linkClass}>
        Overview
      </NavLink>
      {workspace.role !== "guest" && (
        <NavLink to={`${base}/projects`} className={linkClass}>
          Projects
        </NavLink>
      )}
      <NavLink to={`${base}/members`} className={linkClass}>
        Members
      </NavLink>
      {admin && (
        <>
          <NavLink to={`${base}/invitations`} className={linkClass}>
            Invitations
          </NavLink>
          <NavLink to={`${base}/settings`} className={linkClass}>
            Settings
          </NavLink>
          <NavLink to={`${base}/audit`} className={linkClass}>
            Audit log
          </NavLink>
        </>
      )}
    </nav>
  );
}

function Account({ me, slug }: { me: User; slug: string }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const signOut = useMutation({
    mutationFn: async () => api.POST("/api/v1/auth/signout/"),
    onSuccess: () => {
      client.removeQueries({ predicate: (query) => query.queryKey[0] !== ME[0] });
      client.setQueryData(ME, null);
      void navigate("/signin");
    },
  });
  return (
    <div className="flex flex-col gap-1 rounded-xl p-2">
      <div className="flex items-center gap-3">
        <Avatar name={me.display_name || me.username} colorKey={me.username} size="sm" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold">
            {me.display_name || me.username}
          </span>
          <span className="block truncate text-xs text-text-subtle">@{me.username}</span>
        </span>
      </div>
      <div className="-ml-2 flex items-center gap-1">
        <Link
          to={`/w/${slug}/me`}
          className="rounded-lg px-2 py-1 text-xs font-semibold text-text-muted hover:bg-surface hover:text-text focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none"
        >
          Settings
        </Link>
        <button
          type="button"
          onClick={() => {
            signOut.mutate();
          }}
          disabled={signOut.isPending}
          className="rounded-lg px-2 py-1 text-xs font-semibold text-text-muted hover:bg-surface hover:text-text focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none"
        >
          Sign out
        </button>
      </div>
    </div>
  );
}

/** The workspace requires company sign-in and this session hasn't used it (apps/workspaces/sso.py). */
function SsoGate({ slug }: { slug: string }) {
  const location = useLocation();
  return (
    <AuthLayout
      title="Sign in through your company"
      intro="This workspace asks everyone to sign in through its own provider before opening it."
    >
      <div className="flex flex-col gap-4">
        <a
          href={ssoStartUrl(slug, location.pathname)}
          className="btn-lamp inline-flex h-12 items-center justify-center rounded-xl bg-accent px-5 font-semibold text-on-accent hover:bg-accent-hover focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none"
        >
          Continue
        </a>
        <TextLink to="/">Back to your workspaces</TextLink>
      </div>
    </AuthLayout>
  );
}

export function WorkspaceShell({ me }: { me: User }) {
  const { slug = "" } = useParams();
  const workspace = useWorkspace(slug);
  const { status: live, sendTyping } = useLive(slug, me.id);
  const inChannel = useMatch("/w/:slug/c/:channelId") !== null;

  useEffect(() => {
    if (workspace.data) rememberWorkspace(workspace.data.slug);
  }, [workspace.data]);

  if (workspace.isPending) {
    return (
      <p role="status" className="p-8 text-text-muted">
        Loading
      </p>
    );
  }
  if (workspace.error instanceof ApiError && workspace.error.status === 403) {
    return <SsoGate slug={slug} />;
  }
  // Not a member, or no such workspace: the API answers the same 404 for both.
  if (workspace.isError) return <Navigate to="/" replace />;

  const context: WorkspaceContext = { workspace: workspace.data, me };
  return (
    <div className="grid min-h-dvh bg-bg md:grid-cols-[17rem_minmax(0,1fr)]">
      <aside className="flex flex-col gap-6 border-b border-border bg-bg-subtle p-4 md:sticky md:top-0 md:h-dvh md:overflow-y-auto md:border-r md:border-b-0">
        <Link
          to="/"
          className="self-start rounded-md px-2 pt-1 focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none"
        >
          <Wordmark />
          <span className="sr-only">Baithak home</span>
        </Link>
        <Switcher current={workspace.data} />
        <div className="flex items-center gap-2 px-2">
          <span className="text-xs text-text-subtle">Your role</span>
          <RoleBadge role={workspace.data.role} />
        </div>
        <div className="flex flex-col gap-2">
          <SearchBox slug={workspace.data.slug} />
          <NotificationsLink slug={workspace.data.slug} />
        </div>
        <ChannelList
          slug={workspace.data.slug}
          meId={me.id}
          guest={workspace.data.role === "guest"}
        />
        <Nav workspace={workspace.data} />
        <div className="mt-auto hidden md:block">
          <Account me={me} slug={slug} />
          <div className="mt-1 flex gap-3 px-2 text-xs text-text-subtle">
            <Link to="/contact" className="hover:text-text">
              Help and contact
            </Link>
            <Link to="/privacy" className="hover:text-text">
              Privacy
            </Link>
          </div>
        </div>
      </aside>
      <main className={inChannel ? "min-w-0" : "min-w-0 px-5 py-8 sm:px-10 lg:px-14"}>
        <div className={inChannel ? "" : "mx-auto max-w-4xl"}>
          {live === "reconnecting" && (
            <p
              role="status"
              className={`settle rounded-xl bg-warning-soft px-4 py-2 text-sm text-warning-soft-text ${
                inChannel ? "m-3 mb-0" : "mb-4"
              }`}
            >
              Reconnecting. Messages sent meanwhile will appear when the connection is back.
            </p>
          )}
          <TypingContext value={sendTyping}>
            <Outlet context={context} />
          </TypingContext>
        </div>
        <div className={`border-t border-border pt-4 md:hidden ${inChannel ? "m-4" : "mt-12"}`}>
          <Account me={me} slug={slug} />
        </div>
      </main>
    </div>
  );
}
