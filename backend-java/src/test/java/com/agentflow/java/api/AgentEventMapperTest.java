package com.agentflow.java.api;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.agentflow.java.api.dto.AgentEventPayload;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.AgentEventType;
import io.agentscope.core.event.TextBlockDeltaEvent;
import org.junit.jupiter.api.Test;

class AgentEventMapperTest {

    private final AgentEventMapper mapper = new AgentEventMapper();

    @Test
    void mapsTextDelta() {
        TextBlockDeltaEvent event = mock(TextBlockDeltaEvent.class);
        when(event.getType()).thenReturn(AgentEventType.TEXT_BLOCK_DELTA);
        when(event.getId()).thenReturn("e1");
        when(event.getDelta()).thenReturn("Hello");

        AgentEventPayload p = mapper.toPayload(event);
        assertEquals("TEXT_BLOCK_DELTA", p.type());
        assertEquals("e1", p.id());
        assertEquals("Hello", p.delta());
    }

    @Test
    void mapsUnknownTypeWithNameOnly() {
        AgentEvent event = mock(AgentEvent.class);
        when(event.getType()).thenReturn(AgentEventType.AGENT_END);
        when(event.getId()).thenReturn("e2");

        AgentEventPayload p = mapper.toPayload(event);
        assertEquals("AGENT_END", p.type());
        assertEquals("e2", p.id());
        assertNull(p.delta());
    }
}
