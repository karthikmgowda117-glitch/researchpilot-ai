import { useEditorState } from "@tiptap/react";

export function Toolbar({ editor, disabled = false }) {
  const state = useEditorState({
    editor,
    selector: (ctx) => {
      if (!ctx.editor) {
        return {
          h1: false,
          h2: false,
          h3: false,
          paragraph: false,
          bulletList: false,
          orderedList: false,
          inTable: false,
          canUndo: false,
          canRedo: false,
        };
      }
      return {
        h1: ctx.editor.isActive("heading", { level: 1 }),
        h2: ctx.editor.isActive("heading", { level: 2 }),
        h3: ctx.editor.isActive("heading", { level: 3 }),
        paragraph: ctx.editor.isActive("paragraph"),
        bulletList: ctx.editor.isActive("bulletList"),
        orderedList: ctx.editor.isActive("orderedList"),
        inTable: ctx.editor.isActive("table"),
        canUndo: ctx.editor.can().undo(),
        canRedo: ctx.editor.can().redo(),
      };
    },
  });

  if (!editor) return null;

  return (
    <div className="rp-editor-toolbar" role="toolbar" aria-label="Formatting toolbar">
      <div className="rp-toolbar-group">
        {[1, 2, 3].map((level) => (
          <button
            key={level}
            type="button"
            disabled={disabled}
            aria-pressed={state?.[`h${level}`] || false}
            className={`rp-toolbar-btn${state?.[`h${level}`] ? " rp-toolbar-btn--active" : ""}`}
            onClick={() => editor.chain().focus().toggleHeading({ level }).run()}
          >
            H{level}
          </button>
        ))}
        <button
          type="button"
          disabled={disabled}
          aria-pressed={state?.paragraph || false}
          className={`rp-toolbar-btn${state?.paragraph ? " rp-toolbar-btn--active" : ""}`}
          onClick={() => editor.chain().focus().setParagraph().run()}
        >
          Paragraph
        </button>
      </div>

      <div className="rp-toolbar-group">
        <button
          type="button"
          disabled={disabled}
          aria-pressed={state?.bulletList || false}
          className={`rp-toolbar-btn${state?.bulletList ? " rp-toolbar-btn--active" : ""}`}
          onClick={() => editor.chain().focus().toggleBulletList().run()}
        >
          • Bullet List
        </button>
        <button
          type="button"
          disabled={disabled}
          aria-pressed={state?.orderedList || false}
          className={`rp-toolbar-btn${state?.orderedList ? " rp-toolbar-btn--active" : ""}`}
          onClick={() => editor.chain().focus().toggleOrderedList().run()}
        >
          1. Ordered List
        </button>
        <button
          type="button"
          disabled={disabled}
          className="rp-toolbar-btn"
          onClick={() =>
            editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()
          }
        >
          + Table
        </button>
      </div>

      {state?.inTable && (
        <div className="rp-toolbar-group">
          <button
            type="button"
            disabled={disabled}
            className="rp-toolbar-btn"
            onClick={() => editor.chain().focus().addRowAfter().run()}
          >
            + Row
          </button>
          <button
            type="button"
            disabled={disabled}
            className="rp-toolbar-btn"
            onClick={() => editor.chain().focus().addColumnAfter().run()}
          >
            + Col
          </button>
          <button
            type="button"
            disabled={disabled}
            className="rp-toolbar-btn"
            onClick={() => editor.chain().focus().deleteTable().run()}
          >
            Remove Table
          </button>
        </div>
      )}

      <div className="rp-toolbar-group">
        <button
          type="button"
          disabled={disabled || !state?.canUndo}
          className="rp-toolbar-btn"
          aria-label="Undo"
          onClick={() => editor.chain().focus().undo().run()}
        >
          ↶ Undo
        </button>
        <button
          type="button"
          disabled={disabled || !state?.canRedo}
          className="rp-toolbar-btn"
          aria-label="Redo"
          onClick={() => editor.chain().focus().redo().run()}
        >
          ↷ Redo
        </button>
      </div>
    </div>
  );
}

export default Toolbar;
