package com.agentflow.java.api;

import com.agentflow.java.api.dto.AgentEventPayload;
import com.agentflow.java.api.dto.ChatRequest;
import com.agentflow.java.runtime.AgentRuntimeService;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

@RestController
@RequestMapping("/v1/agents")
public class ChatController {

    private final AgentRuntimeService runtime;

    public ChatController(AgentRuntimeService runtime) {
        this.runtime = runtime;
    }

    @PostMapping(value = "/{agentId}/chat", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<ServerSentEvent<AgentEventPayload>> chat(
            @PathVariable String agentId, @RequestBody ChatRequest request) {
        return runtime.streamChat(agentId, request.userId(), request.sessionId(), request.message())
                .map(payload -> ServerSentEvent.builder(payload).build())
                .onErrorMap(IllegalArgumentException.class, ex -> {
                    if (ex.getMessage() != null && ex.getMessage().startsWith("unknown agent:")) {
                        return new ResponseStatusException(HttpStatus.NOT_FOUND, ex.getMessage(), ex);
                    }
                    return ex;
                });
    }

    @ExceptionHandler(IllegalArgumentException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    public Mono<Void> notFound(IllegalArgumentException ex) {
        if (ex.getMessage() != null && ex.getMessage().startsWith("unknown agent:")) {
            return Mono.empty();
        }
        return Mono.error(ex);
    }
}
