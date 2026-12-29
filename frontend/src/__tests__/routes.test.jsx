import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AppContent } from "../App";

const MOCK_SESSIONS = [
  {
    id: 12,
    query: "Latest advances in topological quantum error correction",
    agents: 5,
    papers: 8,
    time: "18s",
    status: "completed",
    date: "2025-05-10",
    report: "# Topological QEC Brief\n\nSurface code thresholds continue improving.",
  },
  {
    id: 9,
    query: "CRISPR-Cas9 off-target mitigation strategies",
    agents: 5,
    papers: 5,
    time: "14s",
    status: "processing",
    date: "2025-05-09",
    report: null,
  },
];

function seedAuth() {
  localStorage.setItem(
    "rp_user",
    JSON.stringify({ email: "researcher@example.com", name: "researcher", id: 1 })
  );
  localStorage.setItem("rp_token", "test-jwt-token");
}

function mockFetchSessions(sessions = MOCK_SESSIONS) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => sessions,
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppContent />
    </MemoryRouter>
  );
}

describe("ResearchPilot AI routes and auth guards", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  describe("unauthenticated redirects", () => {
    const protectedPaths = [
      "/dashboard",
      "/research/new",
      "/workspace",
      "/workspace/1",
      "/history",
      "/settings",
    ];

    it.each(protectedPaths)("redirects logged-out user from %s to /signin", async (path) => {
      renderAt(path);
      expect(await screen.findByText("Access Intelligence")).toBeInTheDocument();
    });
  });

  describe("authenticated AppShell and Sidebar", () => {
    it("renders exact 5 navigation links with active-page marking", async () => {
      seedAuth();
      mockFetchSessions();
      renderAt("/dashboard");

      const nav = await screen.findByRole("navigation", { name: /main navigation/i });
      const links = within(nav).getAllByRole("link");
      expect(links).toHaveLength(5);
      expect(links.map((el) => el.textContent.replace(/^[^\w]+/, "").trim())).toEqual([
        "Dashboard",
        "New Research",
        "Workspace",
        "Research History",
        "Settings",
      ]);

      const dashboardLink = within(nav).getByRole("link", { name: /dashboard/i });
      expect(dashboardLink).toHaveAttribute("aria-current", "page");
    });

    it("navigates across all 5 sidebar links and updates aria-current", async () => {
      const user = userEvent.setup();
      seedAuth();
      mockFetchSessions();
      renderAt("/dashboard");

      const nav = await screen.findByRole("navigation", { name: /main navigation/i });

      await user.click(within(nav).getByRole("link", { name: /new research/i }));
      expect(await screen.findByRole("heading", { name: /new research mission/i })).toBeInTheDocument();
      expect(within(nav).getByRole("link", { name: /new research/i })).toHaveAttribute(
        "aria-current",
        "page"
      );

      await user.click(within(nav).getByRole("link", { name: /workspace/i }));
      expect(await screen.findByRole("heading", { name: /latest research brief/i })).toBeInTheDocument();
      expect(within(nav).getByRole("link", { name: /workspace/i })).toHaveAttribute(
        "aria-current",
        "page"
      );

      await user.click(within(nav).getByRole("link", { name: /research history/i }));
      expect(await screen.findByRole("heading", { name: /research history/i })).toBeInTheDocument();
      expect(within(nav).getByRole("link", { name: /research history/i })).toHaveAttribute(
        "aria-current",
        "page"
      );

      await user.click(within(nav).getByRole("link", { name: /settings/i }));
      expect(await screen.findByRole("heading", { name: /settings/i })).toBeInTheDocument();
      expect(within(nav).getByRole("link", { name: /settings/i })).toHaveAttribute(
        "aria-current",
        "page"
      );
    });

    it("redirects legacy paths to their Phase 2 routes", async () => {
      seedAuth();
      mockFetchSessions();

      renderAt("/research");
      expect(await screen.findByRole("heading", { name: /new research mission/i })).toBeInTheDocument();
    });

    it("redirects /briefs to /history and /analytics to /dashboard", async () => {
      seedAuth();
      mockFetchSessions();

      const { unmount } = renderAt("/briefs");
      expect(await screen.findByRole("heading", { name: /research history/i })).toBeInTheDocument();
      unmount();

      renderAt("/analytics");
      expect(await screen.findByText(/research intelligence dashboard/i)).toBeInTheDocument();
    });
  });

  describe("Workspace behavior", () => {
    it("shows the latest completed session on /workspace when available", async () => {
      seedAuth();
      mockFetchSessions();
      renderAt("/workspace");

      expect(
        await screen.findByText("Latest advances in topological quantum error correction")
      ).toBeInTheDocument();
      expect(
        screen.getByText(/Surface code thresholds continue improving\./)
      ).toBeInTheDocument();
    });

    it("shows honest empty state linking to /research/new when no completed sessions exist", async () => {
      seedAuth();
      mockFetchSessions([]);
      renderAt("/workspace");

      expect(await screen.findByText(/no completed research briefs yet/i)).toBeInTheDocument();
      const cta = screen.getByRole("link", { name: /start new research/i });
      expect(cta).toHaveAttribute("href", "/research/new");
    });

    it("displays a specific session on /workspace/:sessionId", async () => {
      seedAuth();
      mockFetchSessions();
      renderAt("/workspace/12");

      expect(await screen.findByRole("heading", { name: /session #12/i })).toBeInTheDocument();
      expect(
        await screen.findByText("Latest advances in topological quantum error correction")
      ).toBeInTheDocument();
    });
  });

  describe("NewResearch SSE streaming", () => {
    it("starts POST /research and streams SSE via fetch with Authorization header (no token in URL)", async () => {
      const user = userEvent.setup();
      seedAuth();

      const encoder = new TextEncoder();
      const sseChunks = [
        'id: 1\ndata: {"seq":1,"agent":"System","status":"queued","message":"Research session queued.","at":"2026-01-01T00:00:00Z"}\n\n',
        'id: 2\ndata: {"seq":2,"agent":"Planner","status":"active","message":"Planning research sub-queries...","at":"2026-01-01T00:00:01Z"}\n\n',
        'id: 3\ndata: {"seq":3,"agent":"Synthesis","status":"completed","message":"Research report synthesis complete.","at":"2026-01-01T00:00:05Z"}\n\n',
      ];

      const fetchMock = vi.fn(async (url, init) => {
        if (String(url).endsWith("/research") && init?.method === "POST") {
          return {
            ok: true,
            status: 202,
            json: async () => ({ session_id: 42 }),
          };
        }
        if (String(url).endsWith("/research/42/events")) {
          const stream = new ReadableStream({
            start(controller) {
              for (const chunk of sseChunks) {
                controller.enqueue(encoder.encode(chunk));
              }
              controller.close();
            },
          });
          return {
            ok: true,
            status: 200,
            body: stream,
          };
        }
        throw new Error(`Unexpected fetch: ${url}`);
      });
      vi.stubGlobal("fetch", fetchMock);

      renderAt("/research/new");

      const input = await screen.findByLabelText(/research question/i);
      await user.type(input, "quantum biology");
      await user.click(screen.getByRole("button", { name: /generate brief/i }));

      expect(await screen.findByText("Live Agent Feed")).toBeInTheDocument();
      expect(screen.getByText("Planning research sub-queries...")).toBeInTheDocument();

      const workspaceLink = await screen.findByRole("link", { name: /open in workspace/i });
      expect(workspaceLink).toHaveAttribute("href", "/workspace/42");

      const postCall = fetchMock.mock.calls.find(
        ([u, opts]) => String(u).endsWith("/research") && opts?.method === "POST"
      );
      expect(postCall).toBeTruthy();
      expect(postCall[1].headers.Authorization).toBe("Bearer test-jwt-token");
      expect(JSON.parse(postCall[1].body)).toEqual({ topic: "quantum biology" });

      const eventsCall = fetchMock.mock.calls.find(([u]) =>
        String(u).endsWith("/research/42/events")
      );
      expect(eventsCall).toBeTruthy();
      expect(eventsCall[0]).not.toContain("token=");
      expect(eventsCall[1].headers.Authorization).toBe("Bearer test-jwt-token");
    });

    it("renders Retry button on failure and calls POST /research/:id/retry", async () => {
      const user = userEvent.setup();
      seedAuth();

      const encoder = new TextEncoder();
      let streamAttempt = 0;

      const fetchMock = vi.fn(async (url, init) => {
        if (String(url).endsWith("/research") && init?.method === "POST") {
          return { ok: true, status: 202, json: async () => ({ session_id: 77 }) };
        }
        if (String(url).endsWith("/research/77/retry") && init?.method === "POST") {
          return { ok: true, status: 202, json: async () => ({ session_id: 77, status: "queued" }) };
        }
        if (String(url).endsWith("/research/77/events")) {
          streamAttempt += 1;
          const payload =
            streamAttempt === 1
              ? 'id: 1\ndata: {"seq":1,"agent":"Planner","status":"failed","message":"Invalid JSON from LLM","at":"2026-01-01T00:00:01Z"}\n\n'
              : 'id: 2\ndata: {"seq":2,"agent":"Synthesis","status":"completed","message":"Research report synthesis complete.","at":"2026-01-01T00:00:04Z"}\n\n';
          return {
            ok: true,
            status: 200,
            body: new ReadableStream({
              start(controller) {
                controller.enqueue(encoder.encode(payload));
                controller.close();
              },
            }),
          };
        }
        throw new Error(`Unexpected fetch: ${url}`);
      });
      vi.stubGlobal("fetch", fetchMock);

      renderAt("/research/new");

      await user.type(await screen.findByLabelText(/research question/i), "retry test");
      await user.click(screen.getByRole("button", { name: /generate brief/i }));

      expect(await screen.findByText("Research Session Failed")).toBeInTheDocument();
      const retryBtn = screen.getByRole("button", { name: /retry research/i });
      await user.click(retryBtn);

      const workspaceLink = await screen.findByRole("link", { name: /open in workspace/i });
      expect(workspaceLink).toHaveAttribute("href", "/workspace/77");
      expect(
        fetchMock.mock.calls.some(
          ([u, opts]) => String(u).endsWith("/research/77/retry") && opts?.method === "POST"
        )
      ).toBe(true);
    });
  });

  describe("Mobile sidebar drawer", () => {
    it("toggles drawer open and closes on Escape", async () => {
      const user = userEvent.setup();
      seedAuth();
      mockFetchSessions();
      renderAt("/dashboard");

      const toggleBtn = await screen.findByRole("button", { name: /toggle navigation/i });
      const sidebar = screen.getByLabelText(/primary sidebar/i);

      expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
      expect(sidebar).not.toHaveClass("rp-sidebar--open");

      await user.click(toggleBtn);
      expect(toggleBtn).toHaveAttribute("aria-expanded", "true");
      expect(sidebar).toHaveClass("rp-sidebar--open");

      await user.keyboard("{Escape}");
      await waitFor(() => {
        expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
        expect(sidebar).not.toHaveClass("rp-sidebar--open");
      });
    });
  });
});
