import { Node, mergeAttributes } from "@tiptap/core";
import { NodeViewWrapper, ReactNodeViewRenderer } from "@tiptap/react";

const CITATION_REGEX = /^\[([A-Za-z][A-Za-z0-9_-]*\d+[A-Za-z0-9_-]*)\](?!\()/;
const CITATION_START_REGEX = /\[([A-Za-z][A-Za-z0-9_-]*\d+[A-Za-z0-9_-]*)\](?!\()/;

function CitationBadgeView({ node, extension, selected }) {
  const key = node.attrs?.key || "";

  const handleClick = (event) => {
    event.preventDefault();
    event.stopPropagation();
    const onSelect = extension.storage?.onSelect || extension.options?.onSelect;
    onSelect?.(key, event.currentTarget);
  };

  return (
    <NodeViewWrapper as="span" className="rp-citation-wrap">
      <button
        type="button"
        className={`rp-citation-chip${selected ? " rp-citation-chip--selected" : ""}`}
        data-citation-key={key}
        aria-label={`Citation ${key}`}
        onClick={handleClick}
      >
        [{key}]
      </button>
    </NodeViewWrapper>
  );
}

export const CitationNode = Node.create({
  name: "citation",
  group: "inline",
  inline: true,
  atom: true,
  selectable: true,

  addOptions() {
    return {
      onSelect: null,
    };
  },

  addStorage() {
    return {
      onSelect: null,
    };
  },

  addAttributes() {
    return {
      key: {
        default: "",
        parseHTML: (element) => element.getAttribute("data-citation-key") || "",
        renderHTML: (attributes) => ({
          "data-citation-key": attributes.key || "",
        }),
      },
    };
  },

  parseHTML() {
    return [
      {
        tag: "span[data-citation-key]",
      },
    ];
  },

  renderHTML({ node, HTMLAttributes }) {
    const key = node.attrs?.key || "";
    return [
      "span",
      mergeAttributes(HTMLAttributes, {
        class: "rp-citation-chip",
        "data-citation-key": key,
      }),
      `[${key}]`,
    ];
  },

  addNodeView() {
    return ReactNodeViewRenderer(CitationBadgeView);
  },

  markdownTokenName: "citation",

  markdownTokenizer: {
    name: "citation",
    level: "inline",
    start(src) {
      const match = src.match(CITATION_START_REGEX);
      return match ? match.index : -1;
    },
    tokenize(src) {
      const match = CITATION_REGEX.exec(src);
      if (!match) return undefined;
      return {
        type: "citation",
        raw: match[0],
        key: match[1],
      };
    },
  },

  parseMarkdown(token, helpers) {
    return helpers.createNode("citation", {
      key: token.key || "",
    });
  },

  renderMarkdown(node) {
    const key = node.attrs?.key || "";
    return `[${key}]`;
  },
});

export default CitationNode;
