package com.agentflow.java.runtime;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;

import com.agentflow.java.api.AgentEventMapper;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

class AgentRuntimeServiceTest {

    @Test
    void unknownAgentThrowsNotFoundWithMessage() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        AgentRuntimeService service =
                new AgentRuntimeService(registry, mock(AgentFactory.class), mock(AgentEventMapper.class));

        assertThatThrownBy(() -> service.streamChat("missing", "u1", "s1", "hi"))
                .isInstanceOf(ResponseStatusException.class)
                .satisfies(ex -> {
                    ResponseStatusException rse = (ResponseStatusException) ex;
                    assertThat(rse.getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);
                    assertThat(rse.getReason()).startsWith("unknown agent:");
                });
    }
}
