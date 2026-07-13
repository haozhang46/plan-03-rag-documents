/** Parse interactive elements from assistant message content. */

export interface ParsedOption {
  type: "select";
  options: string[];
}

export interface ParsedInput {
  type: "input";
  placeholder: string;
  name?: string;
}

export type InteractiveElement = ParsedOption | ParsedInput;

/** Extract interactive elements and return remaining text. */
export function parseInteractiveElements(text: string | undefined | null): {
  elements: InteractiveElement[];
  cleanText: string;
} {
  const elements: InteractiveElement[] = [];
  if (!text) return { elements, cleanText: "" };

  // Parse [select:opt1,opt2,opt3]
  let cleaned = text.replace(/\[select:([^\]]+)\]/g, (_match, opts: string) => {
    elements.push({ type: "select", options: opts.split(",").map((s: string) => s.trim()) });
    return "";
  });

  // Parse [input:placeholder]
  cleaned = cleaned.replace(/\[input:([^\]]+)\]/g, (_match, placeholder: string) => {
    elements.push({ type: "input", placeholder: placeholder.trim() });
    return "";
  });

  // Clean up extra whitespace
  cleaned = cleaned.replace(/\n{3,}/g, "\n\n").trim();

  return { elements, cleanText: cleaned };
}
