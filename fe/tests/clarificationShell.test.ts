import { describe, it, expect } from "vitest";
import type { ChatMessage } from "@agent-flow/shared-ui";
import {
  shouldKeepClarificationShell,
  shouldPopEmptyAssistantShell,
} from "../composables/clarificationShell";

const clarificationOnlyAssistant: ChatMessage = {
  role: "assistant",
  content: "",
  clarification: {
    clarificationId: "c1",
    threadId: "t1",
    question: "Pick one",
    options: [{ id: "a", label: "A" }],
    allowMultiple: false,
    allowFreeText: false,
    status: "pending",
  },
};

const emptyAssistant: ChatMessage = {
  role: "assistant",
  content: "",
};

const assistantWithContent: ChatMessage = {
  role: "assistant",
  content: "Hello",
};

describe("shouldKeepClarificationShell", () => {
  it("keeps shell when awaiting_clarification is true", () => {
    expect(shouldKeepClarificationShell(emptyAssistant, true)).toBe(true);
    expect(shouldKeepClarificationShell(undefined, true)).toBe(true);
  });

  it("keeps clarification-only empty assistant without awaiting flag", () => {
    expect(shouldKeepClarificationShell(clarificationOnlyAssistant, false)).toBe(
      true,
    );
  });

  it("does not keep empty assistant without clarification", () => {
    expect(shouldKeepClarificationShell(emptyAssistant, false)).toBe(false);
  });

  it("does not keep assistant with content even if clarification exists", () => {
    expect(
      shouldKeepClarificationShell(
        { ...clarificationOnlyAssistant, content: "Done" },
        false,
      ),
    ).toBe(false);
  });

  it("does not keep assistant with thinking even if clarification exists", () => {
    expect(
      shouldKeepClarificationShell(
        { ...clarificationOnlyAssistant, thinking: "hmm" },
        false,
      ),
    ).toBe(false);
  });
});

describe("shouldPopEmptyAssistantShell", () => {
  it("pops empty assistant without clarification", () => {
    expect(shouldPopEmptyAssistantShell(emptyAssistant, false)).toBe(true);
  });

  it("does not pop clarification-only shell", () => {
    expect(shouldPopEmptyAssistantShell(clarificationOnlyAssistant, false)).toBe(
      false,
    );
  });

  it("does not pop when awaiting clarification", () => {
    expect(shouldPopEmptyAssistantShell(emptyAssistant, true)).toBe(false);
  });

  it("does not pop assistant with content", () => {
    expect(shouldPopEmptyAssistantShell(assistantWithContent, false)).toBe(
      false,
    );
  });

  it("does not pop user messages", () => {
    expect(
      shouldPopEmptyAssistantShell({ role: "user", content: "" }, false),
    ).toBe(false);
  });
});
