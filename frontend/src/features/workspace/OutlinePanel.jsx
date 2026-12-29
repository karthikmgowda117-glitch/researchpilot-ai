import { useEditorState } from "@tiptap/react";

function computeOutlineSections(doc) {
  if (!doc) return { sections: [], offsets: [] };

  const childCount = doc.childCount;
  const offsets = [];
  let pos = 0;
  for (let i = 0; i < childCount; i += 1) {
    offsets.push(pos);
    pos += doc.child(i).nodeSize;
  }
  offsets.push(pos);

  const sections = [];
  for (let i = 0; i < childCount; i += 1) {
    const child = doc.child(i);
    if (child.type.name !== "heading") continue;

    const level = child.attrs?.level || 1;
    let endIdx = i;
    for (let j = i + 1; j < childCount; j += 1) {
      const next = doc.child(j);
      if (next.type.name === "heading" && (next.attrs?.level || 1) <= level) {
        break;
      }
      endIdx = j;
    }

    let prevStartIdx = null;
    for (let k = i - 1; k >= 0; k -= 1) {
      const prev = doc.child(k);
      if (prev.type.name === "heading") {
        const prevLevel = prev.attrs?.level || 1;
        if (prevLevel < level) break;
        if (prevLevel === level) {
          prevStartIdx = k;
          break;
        }
      }
    }

    let nextEndIdx = null;
    if (endIdx + 1 < childCount) {
      const candidate = doc.child(endIdx + 1);
      if (candidate.type.name === "heading" && (candidate.attrs?.level || 1) === level) {
        nextEndIdx = endIdx + 1;
        for (let m = endIdx + 2; m < childCount; m += 1) {
          const after = doc.child(m);
          if (after.type.name === "heading" && (after.attrs?.level || 1) <= level) {
            break;
          }
          nextEndIdx = m;
        }
      }
    }

    sections.push({
      id: `${i}-${offsets[i]}`,
      startIdx: i,
      endIdx,
      prevStartIdx,
      nextEndIdx,
      level,
      pos: offsets[i],
      text: child.textContent.trim() || "Untitled section",
    });
  }

  return { sections, offsets };
}

export function OutlinePanel({ editor, disabled = false }) {
  const outline = useEditorState({
    editor,
    selector: (ctx) => computeOutlineSections(ctx.editor?.state?.doc),
  });

  const sections = outline?.sections || [];
  const offsets = outline?.offsets || [];

  const moveBlockRange = (fromStartIdx, fromEndIdx, toStartIdx, toEndIdx) => {
    if (!editor || disabled) return;
    const firstStart = Math.min(fromStartIdx, toStartIdx);
    const firstEnd = firstStart === fromStartIdx ? fromEndIdx : toEndIdx;
    const secondStart = Math.max(fromStartIdx, toStartIdx);
    const secondEnd = secondStart === toStartIdx ? toEndIdx : fromEndIdx;

    const posAStart = offsets[firstStart];
    const posAEnd = offsets[firstEnd + 1];
    const posBStart = offsets[secondStart];
    const posBEnd = offsets[secondEnd + 1];

    if (
      posAStart == null ||
      posAEnd == null ||
      posBStart == null ||
      posBEnd == null ||
      posAEnd !== posBStart
    ) {
      return;
    }

    editor
      .chain()
      .focus()
      .command(({ tr, state, dispatch }) => {
        const fragA = state.doc.slice(posAStart, posAEnd).content;
        const fragB = state.doc.slice(posBStart, posBEnd).content;
        const combined = fragB.append(fragA);
        if (dispatch) {
          tr.replaceWith(posAStart, posBEnd, combined);
        }
        return true;
      })
      .run();
  };

  const jumpToHeading = (pos) => {
    if (!editor) return;
    editor.chain().focus().setTextSelection(pos + 1).scrollIntoView().run();
  };

  return (
    <aside className="rp-outline-panel" aria-label="Document outline">
      <div className="rp-panel-title">Outline</div>
      {sections.length === 0 ? (
        <p className="rp-panel-empty">Add headings (H1–H3) to navigate and reorder sections.</p>
      ) : (
        <ul className="rp-outline-list">
          {sections.map((sec) => (
            <li
              key={sec.id}
              className={`rp-outline-item rp-outline-item--l${Math.min(sec.level, 3)}`}
            >
              <button
                type="button"
                className="rp-outline-jump"
                onClick={() => jumpToHeading(sec.pos)}
                title={sec.text}
              >
                <span className="rp-outline-tag">H{sec.level}</span>
                <span className="rp-outline-label">{sec.text}</span>
              </button>
              <div className="rp-outline-actions">
                <button
                  type="button"
                  className="rp-outline-move"
                  disabled={disabled || sec.prevStartIdx === null}
                  aria-label={`Move ${sec.text} up`}
                  title="Move section up"
                  onClick={() =>
                    moveBlockRange(sec.prevStartIdx, sec.startIdx - 1, sec.startIdx, sec.endIdx)
                  }
                >
                  ↑
                </button>
                <button
                  type="button"
                  className="rp-outline-move"
                  disabled={disabled || sec.nextEndIdx === null}
                  aria-label={`Move ${sec.text} down`}
                  title="Move section down"
                  onClick={() =>
                    moveBlockRange(sec.startIdx, sec.endIdx, sec.endIdx + 1, sec.nextEndIdx)
                  }
                >
                  ↓
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}

export default OutlinePanel;
