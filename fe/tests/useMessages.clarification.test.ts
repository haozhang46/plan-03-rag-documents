import { describe, it, expect, beforeEach } from "vitest";
import { ref } from "vue";
import { useMessages } from "../composables/useMessages";
import type { ClarificationPayload } from "@agent-flow/shared-ui";

const samplePayload: ClarificationPayload = {
  clarification_id: "c1",
  thread_id: "t1",
  question: "Need web search?",
  options: [
    { id: "yes", label: "Yes" },
    { id: "no", label: "No" },
  ],
  allow_multiple: false,
  allow_free_text: true,
  status: "pending",
};

describe("useMessages clarification helpers", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("attachClarification creates empty assistant and maps payload to ClarificationState", () => {
    const threadId = ref<string | null>("t1");
    const { messages, addUserMessage, attachClarification } = useMessages(threadId);
    addUserMessage("hello");

    attachClarification(samplePayload);

    const last = messages.value[messages.value.length - 1];
    expect(last?.role).toBe("assistant");
    expect(last?.content).toBe("");
    expect(last?.clarification).toEqual({
      clarificationId: "c1",
      threadId: "t1",
      question: "Need web search?",
      options: samplePayload.options,
      allowMultiple: false,
      allowFreeText: true,
      status: "pending",
    });
  });

  it("attachClarification reuses trailing assistant message", () => {
    const threadId = ref<string | null>("t1");
    const { messages, addUserMessage, addAssistantChunk, attachClarification } =
      useMessages(threadId);
    addUserMessage("hello");
    addAssistantChunk("partial ");
    attachClarification(samplePayload);

    expect(messages.value.filter((m) => m.role === "assistant")).toHaveLength(1);
    expect(messages.value.at(-1)?.content).toBe("partial ");
    expect(messages.value.at(-1)?.clarification?.clarificationId).toBe("c1");
  });

  it("markClarificationAnswered sets status and selection", () => {
    const threadId = ref<string | null>("t1");
    const { messages, attachClarification, markClarificationAnswered } =
      useMessages(threadId);
    attachClarification(samplePayload);

    markClarificationAnswered("c1", ["yes"], "extra");

    const c = messages.value.at(-1)?.clarification;
    expect(c?.status).toBe("answered");
    expect(c?.selectedOptionIds).toEqual(["yes"]);
    expect(c?.freeText).toBe("extra");
  });

  it("cancelClarification sets pending clarification to cancelled", () => {
    const threadId = ref<string | null>("t1");
    const { messages, attachClarification, cancelClarification } = useMessages(threadId);
    attachClarification(samplePayload);

    cancelClarification();

    expect(messages.value.at(-1)?.clarification?.status).toBe("cancelled");
  });

  it("addUserMessage cancels pending clarification on last assistant", () => {
    const threadId = ref<string | null>("t1");
    const { messages, attachClarification, addUserMessage } = useMessages(threadId);
    attachClarification(samplePayload);

    addUserMessage("new question");

    const assistant = messages.value.find((m) => m.role === "assistant");
    expect(assistant?.clarification?.status).toBe("cancelled");
    expect(messages.value.at(-1)?.role).toBe("user");
  });

  it("markClarificationSubmitting sets status to submitting", () => {
    const threadId = ref<string | null>("t1");
    const { messages, attachClarification, markClarificationSubmitting } =
      useMessages(threadId);
    attachClarification(samplePayload);

    markClarificationSubmitting("c1");

    expect(messages.value.at(-1)?.clarification?.status).toBe("submitting");
  });

  it("markClarificationPending resets submitting clarification to pending", () => {
    const threadId = ref<string | null>("t1");
    const {
      messages,
      attachClarification,
      markClarificationSubmitting,
      markClarificationPending,
    } = useMessages(threadId);
    attachClarification(samplePayload);
    markClarificationSubmitting("c1");

    markClarificationPending("c1");

    expect(messages.value.at(-1)?.clarification?.status).toBe("pending");
  });

  it("addUserMessage cancels submitting clarification on last assistant", () => {
    const threadId = ref<string | null>("t1");
    const {
      messages,
      attachClarification,
      markClarificationSubmitting,
      addUserMessage,
    } = useMessages(threadId);
    attachClarification(samplePayload);
    markClarificationSubmitting("c1");

    addUserMessage("new question");

    const assistant = messages.value.find((m) => m.role === "assistant");
    expect(assistant?.clarification?.status).toBe("cancelled");
    expect(messages.value.at(-1)?.role).toBe("user");
  });

  it("cancel/submit race: markClarificationPending does not revive cancelled", () => {
    const threadId = ref<string | null>("t1");
    const {
      messages,
      attachClarification,
      markClarificationSubmitting,
      addUserMessage,
      markClarificationPending,
      markClarificationAnswered,
    } = useMessages(threadId);
    attachClarification(samplePayload);
    markClarificationSubmitting("c1");
    addUserMessage("new question"); // cancels submitting card

    const assistant = messages.value.find((m) => m.role === "assistant");
    expect(assistant?.clarification?.status).toBe("cancelled");

    // Late failure handler must not revive cancelled card
    markClarificationPending("c1");
    expect(assistant?.clarification?.status).toBe("cancelled");

    // Sticky cancel: answered/submitting also no-op
    markClarificationAnswered("c1", ["yes"]);
    expect(assistant?.clarification?.status).toBe("cancelled");
    markClarificationSubmitting("c1");
    expect(assistant?.clarification?.status).toBe("cancelled");
  });
});
