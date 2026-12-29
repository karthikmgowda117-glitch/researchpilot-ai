import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, within, fireEvent, act, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthContext } from "../context/useAuth";
import { Workspace } from "../pages/Workspace";
import { ReportEditor } from "../features/workspace/ReportEditor";

const SAMPLE_MARKDOWN = [
  "# Quantum Error Correction",
  "",
  "## Background",
  "",
  "Surface codes achieve high thresholds [S1].",
  "",
  "| Code | Threshold | Source |",
  "| --- | --- | --- |",
  "| Surface | 1.1% | [S1] |",
  "| Color | 0.8% | [S2] |",
  "",
  "## Future Outlook",
  "",
  "Fault-tolerant logical qubits are scaling rapidly [S2].",
].join("\n");

const SAMPLE_SOURCES = [
  {
    id: 1,
    source_key: "S1",
    type: "arxiv",
    title: "Surface Code Thresholds Revisited",
    authors: ["Alice Smith", "Bob Lee"],
    published_date: "2025-01-15",
    snippet: "Numerical analysis confirms surface code threshold near 1.1%.",
    url: "https://arxiv.org/abs/2501.00001",
  },
  {
    id: 2,
    source_key: "S2",
    type: "web",
    title: "Logical Qubit Scaling Roadmap",
    authors: ["Carol Chen"],
    published_date: "2025-03-02",
    snippet: "Demonstrates modular neutral-atom error correction.",
    url: "javascript:alert(1)",
  },
];

const SAMPLE_FINDINGS = [
  {
    id: 10,
    kind: "finding",
    statement: "Surface codes tolerate depolarizing noise up to 1.1%.",
    source_keys: ["S1"],
  },
  {
    id: 11,
    kind: "contradiction",
    statement: "Neutral-atom decoding latency estimates diverge across simulators.",
    source_keys: ["S1", "S2"],
  },
  {
    id: 12,
    kind: "gap",
    statement: "Limited hardware benchmarks beyond 50 logical qubits.",
    source_keys: ["S2"],
  },
];

const SAMPLE_HYPOTHESES = [
  {
    id: 20,
    position: 0,
    statement: "Correlated syndrome decoding reduces logical error rate by 2x.",
    independent_variable: "Decoder correlation window",
    dependent_variable: "Logical error rate per cycle",
    verification_method: "Compare MWPM vs correlated tensor-network decoder on d=7 circuits.",
    evidence: [
      {
        finding_id: 10,
        rank: 1,
        score: 0.942,
        statement: "Surface codes tolerate depolarizing noise up to 1.1%.",
      },
    ],
  },
];

const SAMPLE_VERSIONS = [
  {
    version_no: 2,
    trigger: "manual",
    created_at: "2025-05-10T12:00:00Z",
  },
  {
    version_no: 1,
    trigger: "auto",
    created_at: "2025-05-10T11:45:00Z",
  },
];

const RESTORED_DOC = {
  type: "doc",
  content: [
    {
      type: "heading",
      attrs: { level: 1 },
      content: [{ type: "text", text: "Restored Snapshot Title" }],
    },
    {
      type: "paragraph",
      content: [{ type: "text", text: "Restored draft paragraph body." }],
    },
  ],
};

function makeJsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => "application/json" },
    json: async () => data,
  };
}

function renderWorkspace(route = "/workspace/42") {
  return render(
    <AuthContext.Provider
      value={{
        token: "jwt-test-token",
        user: { id: 1, email: "researcher@example.com" },
        login: vi.fn(),
        logout: vi.fn(),
      }}
    >
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path="/workspace" element={<Workspace />} />
          <Route path="/workspace/:sessionId" element={<Workspace />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>
  );
}

describe("Phase 4 Workspace & TipTap ReportEditor", () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
    const rect = {
      top: 0,
      bottom: 0,
      left: 0,
      right: 0,
      width: 100,
      height: 20,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    };
    const rectList = Object.assign([rect], { item: (i) => (i === 0 ? rect : null) });
    Element.prototype.getBoundingClientRect = () => rect;
    Element.prototype.getClientRects = () => rectList;
    Text.prototype.getClientRects = () => rectList;
    Text.prototype.getBoundingClientRect = () => rect;
    if (typeof Range !== "undefined") {
      Range.prototype.getClientRects = () => rectList;
      Range.prototype.getBoundingClientRect = () => rect;
    }
    if (!document.elementFromPoint) {
      document.elementFromPoint = () => null;
    }
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("round-trips markdown with tables and [S1] citations and exports .md with references", async () => {
    const user = userEvent.setup();
    let capturedBlob = null;
    URL.createObjectURL = vi.fn((blob) => {
      capturedBlob = blob;
      return "blob:mock-report";
    });
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => {
        if (url.endsWith("/research/42")) {
          return makeJsonResponse({
            id: 42,
            topic: "Quantum Error Correction",
            status: "completed",
          });
        }
        if (url.endsWith("/research/42/report")) {
          return makeJsonResponse({
            original_markdown: SAMPLE_MARKDOWN,
            draft_doc: null,
            revision: 0,
            updated_at: "2025-05-10T12:00:00Z",
          });
        }
        if (url.endsWith("/research/42/sources")) return makeJsonResponse(SAMPLE_SOURCES);
        if (url.endsWith("/research/42/findings")) return makeJsonResponse(SAMPLE_FINDINGS);
        if (url.endsWith("/research/42/hypotheses")) return makeJsonResponse(SAMPLE_HYPOTHESES);
        if (url.endsWith("/research/42/report/versions")) return makeJsonResponse(SAMPLE_VERSIONS);
        return makeJsonResponse({}, 404);
      })
    );

    renderWorkspace("/workspace/42");

    // Citation chip renders and table renders in ProseMirror
    const citationButtons = await screen.findAllByRole("button", { name: "Citation S1" });
    expect(citationButtons.length).toBeGreaterThanOrEqual(2);
    expect(document.querySelector("table")).toBeInTheDocument();
    expect(screen.getByText("Surface")).toBeInTheDocument();

    // Export .md preserves tables, [S1] citations, and appends ## References
    await user.click(screen.getByRole("button", { name: /export \.md/i }));
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(capturedBlob).toBeTruthy();

    const exportedText = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsText(capturedBlob);
    });
    expect(exportedText).toMatch(/\|\s*Code\s*\|\s*Threshold\s*\|\s*Source\s*\|/);
    expect(exportedText).toMatch(/\|\s*Surface\s*\|\s*1\.1%\s*\|\s*\[S1\]\s*\|/);
    expect(exportedText).toContain("[S1]");
    expect(exportedText).toContain("## References");
    expect(exportedText).toContain("Surface Code Thresholds Revisited");
    expect(exportedText).toContain("https://arxiv.org/abs/2501.00001");
    expect(exportedText).not.toContain("javascript:alert(1)");
  });

  it("opens citation metadata popover when clicking [S1] and toggles Original AI Report", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => {
        if (url.endsWith("/research/42")) {
          return makeJsonResponse({ id: 42, topic: "QEC", status: "completed" });
        }
        if (url.endsWith("/research/42/report")) {
          return makeJsonResponse({
            original_markdown: SAMPLE_MARKDOWN,
            draft_doc: null,
            revision: 0,
            updated_at: "2025-05-10T12:00:00Z",
          });
        }
        if (url.endsWith("/research/42/sources")) return makeJsonResponse(SAMPLE_SOURCES);
        if (url.endsWith("/research/42/findings")) return makeJsonResponse([]);
        if (url.endsWith("/research/42/hypotheses")) return makeJsonResponse([]);
        if (url.endsWith("/research/42/report/versions")) return makeJsonResponse([]);
        return makeJsonResponse({}, 404);
      })
    );

    renderWorkspace("/workspace/42");

    const citationBtns = await screen.findAllByRole("button", { name: "Citation S1" });
    await user.click(citationBtns[0]);

    const dialog = await screen.findByRole("dialog", { name: /citation details for S1/i });
    expect(within(dialog).getByText("Surface Code Thresholds Revisited")).toBeInTheDocument();
    expect(within(dialog).getByText(/Alice Smith, Bob Lee/)).toBeInTheDocument();
    expect(within(dialog).getByText(/2025-01-15/)).toBeInTheDocument();
    const link = within(dialog).getByRole("link", { name: /arxiv\.org\/abs\/2501\.00001/i });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");

    await user.click(within(dialog).getByRole("button", { name: /close citation details/i }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // Original AI Report toggle
    await user.click(screen.getByRole("button", { name: /original ai report/i }));
    expect(screen.getByText("Original AI Report (Read-only)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /back to draft editor/i }));
    expect(screen.queryByText("Original AI Report (Read-only)")).not.toBeInTheDocument();
  });

  it("moves whole sections up and down via OutlinePanel", async () => {
    const user = userEvent.setup();
    render(
      <ReportEditor
        sessionId={42}
        token="jwt"
        report={{
          original_markdown:
            "# Main Title\n\n## Alpha Section\n\nAlpha body text.\n\n## Beta Section\n\nBeta body text.",
          draft_doc: null,
          revision: 0,
          updated_at: "2025-05-10T12:00:00Z",
          isLegacyFallback: true,
        }}
        sources={[]}
        versions={[]}
      />
    );

    const moveBetaUp = await screen.findByRole("button", { name: "Move Beta Section up" });
    await user.click(moveBetaUp);

    const prose = document.querySelector(".ProseMirror");
    const html = prose.innerHTML;
    expect(html.indexOf("Beta Section")).toBeLessThan(html.indexOf("Alpha Section"));
    expect(html.indexOf("Beta body text.")).toBeLessThan(html.indexOf("Alpha Section"));
    expect(html.indexOf("Alpha Section")).toBeLessThan(html.indexOf("Alpha body text."));
  });

  it("debounces autosave by 2 seconds and handles 409 conflict without overwriting", async () => {
    let putCallCount = 0;
    const fetchMock = vi.fn(async (url, opts) => {
      if (url.endsWith("/research/42/report/draft") && opts?.method === "PUT") {
        putCallCount += 1;
        if (putCallCount === 1) {
          return makeJsonResponse({ revision: 1, saved_at: "2025-05-10T12:05:00Z" }, 200);
        }
        return makeJsonResponse({ detail: "Draft conflict", revision: 3 }, 409);
      }
      if (url.endsWith("/research/42/report")) {
        return makeJsonResponse({
          original_markdown: "# Initial",
          draft_doc: RESTORED_DOC,
          revision: 3,
          updated_at: "2025-05-10T12:06:00Z",
        });
      }
      return makeJsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    render(
      <ReportEditor
        sessionId={42}
        token="jwt"
        report={{
          original_markdown: "# Initial\n\nFirst draft.",
          draft_doc: null,
          revision: 0,
          updated_at: "2025-05-10T12:00:00Z",
        }}
        sources={[]}
        versions={[]}
      />
    );

    await screen.findByRole("button", { name: "H2" });

    vi.useFakeTimers();

    // Trigger an edit via toolbar
    fireEvent.click(screen.getByRole("button", { name: "H2" }));
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();

    // Before 2000ms: no PUT yet
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1900);
    });
    expect(putCallCount).toBe(0);

    // At 2000ms: PUT fires with base_revision: 0
    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });
    expect(putCallCount).toBe(1);
    expect(screen.getByText(/Saved at/i)).toBeInTheDocument();

    const firstPutBody = JSON.parse(
      fetchMock.mock.calls.find((c) => c[0].endsWith("/report/draft"))[1].body
    );
    expect(firstPutBody.base_revision).toBe(0);

    // Second edit triggers 409 Conflict
    fireEvent.click(screen.getByRole("button", { name: "H3" }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2050);
    });
    expect(putCallCount).toBe(2);

    vi.useRealTimers();

    expect(await screen.findByRole("alert")).toHaveTextContent(/conflict detected/i);
    expect(screen.getByText(/First draft\./)).toBeInTheDocument();

    // Copy my text copies user's unsaved text
    fireEvent.click(screen.getByRole("button", { name: /copy my text/i }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    expect(writeText.mock.calls[0][0]).toContain("First draft.");

    // Reload latest fetches server draft and replaces content cleanly
    fireEvent.click(screen.getByRole("button", { name: /reload latest/i }));
    expect(
      await screen.findByRole("heading", { name: "Restored Snapshot Title" })
    ).toBeInTheDocument();
  });

  it("supports manual save, inspecting, and restoring versions", async () => {
    const user = userEvent.setup();
    let versionsState = [...SAMPLE_VERSIONS];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url, opts) => {
        if (url.endsWith("/research/42")) {
          return makeJsonResponse({ id: 42, topic: "QEC", status: "completed" });
        }
        if (url.endsWith("/research/42/report")) {
          return makeJsonResponse({
            original_markdown: SAMPLE_MARKDOWN,
            draft_doc: null,
            revision: 1,
            updated_at: "2025-05-10T12:00:00Z",
          });
        }
        if (url.endsWith("/research/42/sources")) return makeJsonResponse(SAMPLE_SOURCES);
        if (url.endsWith("/research/42/findings")) return makeJsonResponse([]);
        if (url.endsWith("/research/42/hypotheses")) return makeJsonResponse([]);
        if (url.endsWith("/research/42/report/versions") && opts?.method === "POST") {
          versionsState = [
            { version_no: 3, trigger: "manual", created_at: "2025-05-10T12:10:00Z" },
            ...versionsState,
          ];
          return makeJsonResponse(versionsState[0], 201);
        }
        if (url.endsWith("/research/42/report/versions")) {
          return makeJsonResponse(versionsState);
        }
        if (url.endsWith("/research/42/report/versions/1")) {
          return makeJsonResponse({
            version_no: 1,
            trigger: "auto",
            created_at: "2025-05-10T11:45:00Z",
            doc: RESTORED_DOC,
          });
        }
        if (url.endsWith("/research/42/report/versions/1/restore") && opts?.method === "POST") {
          versionsState = [
            { version_no: 4, trigger: "pre_restore", created_at: "2025-05-10T12:12:00Z" },
            ...versionsState,
          ];
          return makeJsonResponse({
            draft_doc: RESTORED_DOC,
            revision: 2,
            restored_from: 1,
            pre_restore_version_no: 4,
            saved_at: "2025-05-10T12:12:00Z",
          });
        }
        return makeJsonResponse({}, 404);
      })
    );

    renderWorkspace("/workspace/42");

    await screen.findByText("v2");
    await user.click(screen.getByRole("button", { name: /manual save/i }));
    expect(await screen.findByText("v3")).toBeInTheDocument();

    const inspectButtons = screen.getAllByRole("button", { name: "Inspect" });
    await user.click(inspectButtons[inspectButtons.length - 1]);
    expect(
      await screen.findByRole("region", { name: /preview version 1/i })
    ).toHaveTextContent("Restored Snapshot Title");

    await user.click(screen.getByRole("button", { name: /restore v1/i }));
    expect(
      await screen.findByRole("heading", { name: "Restored Snapshot Title" })
    ).toBeInTheDocument();
    expect(await screen.findByText("pre_restore")).toBeInTheDocument();
  });

  it("switches across Sources, Findings & Gaps, Hypotheses, and Agent Activity tabs", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (url) => {
      if (url.endsWith("/research/42")) {
        return makeJsonResponse({ id: 42, topic: "QEC", status: "completed" });
      }
      if (url.endsWith("/research/42/report")) {
        return makeJsonResponse({
          original_markdown: SAMPLE_MARKDOWN,
          draft_doc: null,
          revision: 0,
          updated_at: "2025-05-10T12:00:00Z",
        });
      }
      if (url.endsWith("/research/42/sources")) return makeJsonResponse(SAMPLE_SOURCES);
      if (url.endsWith("/research/42/findings")) return makeJsonResponse(SAMPLE_FINDINGS);
      if (url.endsWith("/research/42/hypotheses")) return makeJsonResponse(SAMPLE_HYPOTHESES);
      if (url.endsWith("/research/42/report/versions")) return makeJsonResponse([]);
      if (url.endsWith("/research/42/events")) {
        // Return out-of-order seq events to verify seq ordering
        return makeJsonResponse([
          { seq: 2, agent: "Search", status: "completed", message: "Fetched 12 sources" },
          { seq: 1, agent: "Planner", status: "completed", message: "Planned 3 queries" },
        ]);
      }
      return makeJsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWorkspace("/workspace/42");
    await screen.findByRole("tab", { name: /sources & papers/i });

    // Sources & Papers tab
    await user.click(screen.getByRole("tab", { name: /sources & papers/i }));
    expect(await screen.findByText("Surface Code Thresholds Revisited")).toBeInTheDocument();
    expect(screen.getByText("Logical Qubit Scaling Roadmap")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: /open source/i });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "https://arxiv.org/abs/2501.00001");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");

    // Findings & Gaps tab
    await user.click(screen.getByRole("tab", { name: /findings & gaps/i }));
    expect(await screen.findByRole("region", { name: "Findings & Claims" })).toHaveTextContent(
      "Surface codes tolerate depolarizing noise up to 1.1%."
    );
    expect(screen.getByRole("region", { name: "Contradictions" })).toHaveTextContent(
      "Neutral-atom decoding latency estimates diverge across simulators."
    );
    expect(screen.getByRole("region", { name: "Gaps" })).toHaveTextContent(
      "Limited hardware benchmarks beyond 50 logical qubits."
    );

    // Hypotheses tab
    await user.click(screen.getByRole("tab", { name: /hypotheses/i }));
    expect(
      await screen.findByText("Correlated syndrome decoding reduces logical error rate by 2x.")
    ).toBeInTheDocument();
    expect(screen.getByText("Decoder correlation window")).toBeInTheDocument();
    expect(screen.getByText("Logical error rate per cycle")).toBeInTheDocument();
    expect(screen.getByText(/Score: 0\.942/)).toBeInTheDocument();

    // Agent Activity tab (uses Authorization header + seq order)
    await user.click(screen.getByRole("tab", { name: /agent activity/i }));
    const timeline = await screen.findByRole("list", { name: /agent activity timeline/i });
    const items = within(timeline).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Planner");
    expect(items[0]).toHaveTextContent("Planned 3 queries");
    expect(items[1]).toHaveTextContent("Search");
    expect(items[1]).toHaveTextContent("Fetched 12 sources");

    const eventsCall = fetchMock.mock.calls.find((c) => c[0].endsWith("/research/42/events"));
    expect(eventsCall[1].headers.Authorization).toBe("Bearer jwt-test-token");
  });
});
