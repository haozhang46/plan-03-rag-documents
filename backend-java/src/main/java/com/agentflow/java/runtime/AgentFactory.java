package com.agentflow.java.runtime;

import io.agentscope.harness.agent.HarnessAgent;
import java.nio.file.Path;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Component;

@Component
public class AgentFactory {

    private final Path workspace;
    private final ConcurrentHashMap<String, HarnessAgent> cache = new ConcurrentHashMap<>();

    public AgentFactory(Path agentscopeWorkspace) {
        this.workspace = agentscopeWorkspace;
    }

    public HarnessAgent agentFor(AgentProfile profile) {
        return cache.computeIfAbsent(profile.id(), id -> HarnessAgent.builder()
                .name(profile.id())
                .sysPrompt(profile.systemPrompt())
                .model(profile.model())
                .workspace(workspace)
                .build());
    }
}
