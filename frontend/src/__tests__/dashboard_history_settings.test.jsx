import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../context/AuthContext";
import { Dashboard } from "../pages/Dashboard";
import { History } from "../pages/History";
import { Settings } from "../pages/Settings";

function seedAuth(email = "researcher@example.com") {
  localStorage.setItem(
    "rp_user",
    JSON.stringify({ email, name: email.split("@")[0], id: 1 })
  );
  localStorage.setItem("rp_token", "test-jwt-token");
}

function renderWithProviders(ui, initialPath = "/") {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/" element={<div>Landing Page</div>} />
          <Route path="/dashboard" element={ui} />
          <Route path="/history" element={ui} />
          <Route path="/settings" element={ui} />
          <Route path="/research/new" element={<div>New Research Page</div>} />
          <Route path="/workspace/:sessionId" element={<div>Workspace Page</div>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>
  );
}

describe("Phase 5 Dashboard, History, and Settings", () => {
  beforeEach(() => {
    localStorage.clear();
    seedAuth();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  describe("Dashboard", () => {
    it("renders SQL counts, running banner linking to /research/new?session_id=..., and recent briefs", async () => {
      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          sessions: 7,
          reports: 4,
          sources: 19,
          hypotheses: 11,
          running: {
            id: 9,
            topic: "Room-temperature superconductivity claims",
            status: "running",
            current_agent: "Search",
            started_at: "2026-03-01T10:00:00Z",
          },
          recent: [
            {
              id: 9,
              topic: "Room-temperature superconductivity claims",
              status: "running",
              current_agent: "Search",
              created_at: "2026-03-01T10:00:00Z",
              time_taken: null,
            },
            {
              id: 5,
              topic: "CRISPR prime editing delivery vectors",
              status: "completed",
              current_agent: null,
              created_at: "2026-02-28T15:30:00Z",
              time_taken: "24s",
            },
          ],
        }),
      });
      vi.stubGlobal("fetch", fetchMock);

      renderWithProviders(<Dashboard />, "/dashboard");

      expect(await screen.findByText("7")).toBeInTheDocument();
      expect(screen.getByText("Sessions")).toBeInTheDocument();
      expect(screen.getByText("4")).toBeInTheDocument();
      expect(screen.getByText("Reports")).toBeInTheDocument();
      expect(screen.getByText("19")).toBeInTheDocument();
      expect(screen.getByText("Sources")).toBeInTheDocument();
      expect(screen.getByText("11")).toBeInTheDocument();
      expect(screen.getByText("Hypotheses")).toBeInTheDocument();

      const newResearchLink = screen.getByRole("link", { name: /new research/i });
      expect(newResearchLink).toHaveAttribute("href", "/research/new");

      const liveBannerLink = screen.getByRole("link", { name: /view live progress/i });
      expect(liveBannerLink).toHaveAttribute("href", "/research/new?session_id=9");

      const briefLink = screen.getByRole("link", {
        name: /crispr prime editing delivery vectors/i,
      });
      expect(briefLink).toHaveAttribute("href", "/workspace/5");

      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringMatching(/\/dashboard\/summary$/),
        expect.objectContaining({
          headers: { Authorization: "Bearer test-jwt-token" },
        })
      );
    });

    it("renders honest Empty state linking to /research/new when sessions is 0", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          json: async () => ({
            sessions: 0,
            reports: 0,
            sources: 0,
            hypotheses: 0,
            recent: [],
            running: null,
          }),
        })
      );

      renderWithProviders(<Dashboard />, "/dashboard");

      expect(await screen.findByText(/no research briefs yet/i)).toBeInTheDocument();
      const cta = screen.getByRole("link", { name: /start new research/i });
      expect(cta).toHaveAttribute("href", "/research/new");
      expect(screen.queryByText("Hypotheses")).not.toBeInTheDocument();
    });
  });

  describe("History", () => {
    it("supports search, status filter, pagination, and delete with confirmation prompt", async () => {
      const user = userEvent.setup();

      const page1Items = [
        {
          id: 21,
          topic: "Running Fusion Study",
          status: "running",
          current_agent: "Analysis",
          created_at: "2026-03-02T09:00:00Z",
          completed_at: null,
          time_taken: null,
        },
        {
          id: 20,
          topic: "Completed Quantum Study",
          status: "completed",
          current_agent: null,
          created_at: "2026-03-01T09:00:00Z",
          completed_at: "2026-03-01T09:00:20Z",
          time_taken: "20s",
        },
      ];

      let deletedIds = new Set();

      const fetchMock = vi.fn(async (url, init) => {
        const u = String(url);
        if (init?.method === "DELETE") {
          const idMatch = u.match(/\/research\/(\d+)$/);
          const id = Number(idMatch[1]);
          deletedIds.add(id);
          return { ok: true, status: 204 };
        }

        const parsed = new URL(u, "http://127.0.0.1:8000");
        const page = Number(parsed.searchParams.get("page") || "1");
        const status = parsed.searchParams.get("status") || "all";
        const q = parsed.searchParams.get("q") || "";

        if (status === "failed") {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: 18,
                  topic: "Failed Protein Folding Run",
                  status: "failed",
                  current_agent: "Planner",
                  created_at: "2026-02-20T08:00:00Z",
                  completed_at: null,
                  time_taken: null,
                },
              ],
              total: 1,
              page: 1,
              page_size: 10,
              total_pages: 1,
            }),
          };
        }

        if (page === 2) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: 10,
                  topic: "Page Two Archival Session",
                  status: "completed",
                  current_agent: null,
                  created_at: "2026-02-10T08:00:00Z",
                  completed_at: "2026-02-10T08:00:15Z",
                  time_taken: "15s",
                },
              ],
              total: 11,
              page: 2,
              page_size: 10,
              total_pages: 2,
            }),
          };
        }

        const remaining = page1Items.filter(
          (item) =>
            !deletedIds.has(item.id) &&
            (!q || item.topic.toLowerCase().includes(q.toLowerCase()))
        );
        return {
          ok: true,
          json: async () => ({
            items: remaining,
            total: q ? remaining.length : 11 - deletedIds.size,
            page: 1,
            page_size: 10,
            total_pages: q ? 1 : 2,
          }),
        };
      });
      vi.stubGlobal("fetch", fetchMock);

      renderWithProviders(<History />, "/history");

      expect(await screen.findByText("Running Fusion Study")).toBeInTheDocument();
      expect(screen.getByText("Completed Quantum Study")).toBeInTheDocument();
      expect(screen.getByText(/Page 1 of 2/i)).toBeInTheDocument();

      // Open in Workspace link exists
      const workspaceLinks = screen.getAllByRole("link", { name: /open in workspace/i });
      expect(workspaceLinks[1]).toHaveAttribute("href", "/workspace/20");

      // Running session delete button is disabled; completed session delete is enabled
      const deleteButtons = screen.getAllByRole("button", { name: /^delete$/i });
      expect(deleteButtons[0]).toBeDisabled();
      expect(deleteButtons[1]).toBeEnabled();

      // Click Delete -> Cancel does not fire DELETE
      await user.click(deleteButtons[1]);
      expect(screen.getByRole("button", { name: /confirm delete/i })).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: /cancel/i }));
      expect(screen.queryByRole("button", { name: /confirm delete/i })).not.toBeInTheDocument();
      expect(fetchMock.mock.calls.some(([, opts]) => opts?.method === "DELETE")).toBe(false);

      // Click Delete -> Confirm Delete fires DELETE /research/20 and refreshes
      await user.click(screen.getAllByRole("button", { name: /^delete$/i })[1]);
      await user.click(screen.getByRole("button", { name: /confirm delete/i }));

      await waitFor(() => {
        expect(screen.queryByText("Completed Quantum Study")).not.toBeInTheDocument();
      });
      expect(
        fetchMock.mock.calls.some(
          ([u, opts]) => String(u).endsWith("/research/20") && opts?.method === "DELETE"
        )
      ).toBe(true);

      // Pagination Next -> page 2
      await user.click(screen.getByRole("button", { name: /next/i }));
      expect(await screen.findByText("Page Two Archival Session")).toBeInTheDocument();
      expect(screen.getByText(/Page 2 of 2/i)).toBeInTheDocument();

      // Status filter -> failed
      await user.selectOptions(screen.getByLabelText(/filter by status/i), "failed");
      expect(await screen.findByText("Failed Protein Folding Run")).toBeInTheDocument();

      // Search input resets to all/query
      await user.selectOptions(screen.getByLabelText(/filter by status/i), "all");
      await user.type(screen.getByLabelText(/search research topics/i), "Fusion");
      expect(await screen.findByText("Running Fusion Study")).toBeInTheDocument();
    });
  });

  describe("Settings", () => {
    it("loads GET /me, updates email via PATCH /me, changes password via POST /me/password, and signs out", async () => {
      const user = userEvent.setup();
      let currentEmail = "researcher@example.com";

      const fetchMock = vi.fn(async (url, init) => {
        const u = String(url);
        if (u.endsWith("/me") && (!init?.method || init.method === "GET")) {
          return {
            ok: true,
            json: async () => ({ id: 42, email: currentEmail }),
          };
        }
        if (u.endsWith("/me") && init?.method === "PATCH") {
          const body = JSON.parse(init.body);
          currentEmail = body.email;
          return {
            ok: true,
            json: async () => ({ id: 42, email: currentEmail }),
          };
        }
        if (u.endsWith("/me/password") && init?.method === "POST") {
          const body = JSON.parse(init.body);
          if (body.current_password === "wrong-pass") {
            return {
              ok: false,
              status: 400,
              json: async () => ({ detail: "Current password is incorrect." }),
            };
          }
          return {
            ok: true,
            json: async () => ({
              status: "success",
              message: "Password updated successfully",
            }),
          };
        }
        throw new Error(`Unexpected fetch: ${u}`);
      });
      vi.stubGlobal("fetch", fetchMock);

      renderWithProviders(<Settings />, "/settings");

      const emailInput = await screen.findByLabelText(/email address/i);
      expect(emailInput).toHaveValue("researcher@example.com");
      expect(screen.getByText("Account #42")).toBeInTheDocument();

      // Update email
      await user.clear(emailInput);
      await user.type(emailInput, "new.lead@example.com");
      await user.click(screen.getByRole("button", { name: /update email/i }));

      expect(await screen.findByText(/email updated successfully/i)).toBeInTheDocument();
      expect(JSON.parse(localStorage.getItem("rp_user")).email).toBe("new.lead@example.com");

      // Mismatched confirm password is caught client-side
      await user.type(screen.getByLabelText(/current password/i), "old-password-123");
      await user.type(screen.getByLabelText(/^new password$/i), "brand-new-pass-1");
      await user.type(screen.getByLabelText(/confirm new password/i), "mismatch-pass-2");
      await user.click(screen.getByRole("button", { name: /change password/i }));

      expect(await screen.findByText(/do not match/i)).toBeInTheDocument();
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).endsWith("/me/password"))
      ).toBe(false);

      // Wrong current password displays backend error
      await user.clear(screen.getByLabelText(/current password/i));
      await user.type(screen.getByLabelText(/current password/i), "wrong-pass");
      await user.clear(screen.getByLabelText(/confirm new password/i));
      await user.type(screen.getByLabelText(/confirm new password/i), "brand-new-pass-1");
      await user.click(screen.getByRole("button", { name: /change password/i }));

      expect(await screen.findByText(/current password is incorrect/i)).toBeInTheDocument();

      // Correct current password succeeds
      await user.clear(screen.getByLabelText(/current password/i));
      await user.type(screen.getByLabelText(/current password/i), "old-password-123");
      await user.click(screen.getByRole("button", { name: /change password/i }));

      expect(await screen.findByText(/password updated successfully/i)).toBeInTheDocument();

      // Sign out clears auth and redirects to /
      await user.click(screen.getByRole("button", { name: /sign out/i }));
      expect(await screen.findByText("Landing Page")).toBeInTheDocument();
      expect(localStorage.getItem("rp_token")).toBeNull();
    });
  });
});
