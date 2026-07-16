package com.agentflow.java.api;

import com.agentflow.java.api.dto.AgentEventPayload;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.TextBlockDeltaEvent;
import io.agentscope.core.event.ToolCallStartEvent;
import org.springframework.stereotype.Component;

@Component
public class AgentEventMapper {

    public AgentEventPayload toPayload(AgentEvent event) {
        String type = event.getType() != null ? event.getType().name() : "UNKNOWN";
        String id = event.getId();
        if (event instanceof TextBlockDeltaEvent delta) {
            return new AgentEventPayload(type, id, delta.getDelta(), null, null);
        }
        if (event instanceof ToolCallStartEvent tool) {
            return new AgentEventPayload(type, id, null, tool.getToolCallName(), null);
        }
        return new AgentEventPayload(type, id, null, null, null);
    }
}
