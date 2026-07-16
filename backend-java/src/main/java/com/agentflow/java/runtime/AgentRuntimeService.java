package com.agentflow.java.runtime;

import com.agentflow.java.api.AgentEventMapper;
import com.agentflow.java.api.dto.AgentEventPayload;
import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.UserMessage;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import reactor.core.publisher.Flux;
import reactor.util.context.Context;

@Service
public class AgentRuntimeService {

    private final AgentProfileRegistry registry;
    private final AgentFactory factory;
    private final AgentEventMapper mapper;

    public AgentRuntimeService(
            AgentProfileRegistry registry, AgentFactory factory, AgentEventMapper mapper) {
        this.registry = registry;
        this.factory = factory;
        this.mapper = mapper;
    }

    public Flux<AgentEventPayload> streamChat(
            String agentId, String userId, String sessionId, String message) {
        AgentProfile profile = registry
                .get(agentId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "unknown agent: " + agentId));

        RuntimeContext ctx = RuntimeContext.builder()
                .userId(userId)
                .sessionId(sessionId)
                .build();

        return factory.agentFor(profile)
                .streamEvents(new UserMessage(message), ctx)
                .map(mapper::toPayload)
                .doOnSubscribe(s -> {
                    MDC.put("userId", userId);
                    MDC.put("sessionId", sessionId);
                    MDC.put("agent_id", agentId);
                })
                .doFinally(signal -> MDC.clear())
                .contextWrite(Context.of(
                        "userId", userId,
                        "sessionId", sessionId,
                        "agent_id", agentId));
    }
}
