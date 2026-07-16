package com.agentflow.java.runtime;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class AgentProfileRegistryTest {

    @Test
    void getGeneralReact() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        AgentProfile p = registry.get("general-react").orElseThrow();
        assertEquals("general-react", p.id());
        assertEquals("General ReAct", p.title());
        assertEquals("openai:gpt-4o-mini", p.model());
        assertFalse(p.systemPrompt().isBlank());
    }

    @Test
    void unknownReturnsEmpty() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        assertTrue(registry.get("nope").isEmpty());
    }

    @Test
    void listContainsGeneralReact() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        assertTrue(registry.list().stream().anyMatch(p -> p.id().equals("general-react")));
    }
}
