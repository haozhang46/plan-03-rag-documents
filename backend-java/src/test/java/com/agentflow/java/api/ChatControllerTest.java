package com.agentflow.java.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.when;

import com.agentflow.java.api.dto.AgentEventPayload;
import com.agentflow.java.runtime.AgentRuntimeService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;
import org.springframework.web.server.ResponseStatusException;
import reactor.core.publisher.Flux;

@WebFluxTest(controllers = ChatController.class)
class ChatControllerTest {

    @Autowired
    WebTestClient client;

    @MockBean
    AgentRuntimeService runtime;

    @Test
    void streamsEventsAsSse() {
        when(runtime.streamChat(eq("general-react"), eq("u1"), eq("s1"), eq("hi")))
                .thenReturn(Flux.just(
                        new AgentEventPayload("TEXT_BLOCK_DELTA", "1", "Hi", null, null),
                        new AgentEventPayload("AGENT_END", "2", null, null, null)));

        client.post()
                .uri("/v1/agents/general-react/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue("""
                    {"userId":"u1","sessionId":"s1","message":"hi"}
                    """)
                .exchange()
                .expectStatus().isOk()
                .expectHeader().contentTypeCompatibleWith(MediaType.TEXT_EVENT_STREAM)
                .expectBodyList(String.class);
    }

    @Test
    void unknownAgentIsNotFound() {
        // Production path: AgentRuntimeService throws ResponseStatusException sync via orElseThrow
        when(runtime.streamChat(eq("missing"), any(), any(), any()))
                .thenThrow(new ResponseStatusException(HttpStatus.NOT_FOUND, "unknown agent: missing"));

        client.post()
                .uri("/v1/agents/missing/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue("""
                    {"userId":"u1","sessionId":"s1","message":"hi"}
                    """)
                .exchange()
                .expectStatus().isNotFound()
                .expectBody(String.class)
                .value(body -> assertThat(body).contains("unknown agent:"));
    }
}
