package com.agentflow.java.runtime;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class AgentProfileRegistry {

    private final Map<String, AgentProfile> profiles;

    public AgentProfileRegistry(@Value("${agentscope.model:openai:gpt-4o-mini}") String defaultModel) {
        AgentProfile general = new AgentProfile(
                "general-react",
                "General ReAct",
                "You are a helpful assistant.",
                defaultModel);
        this.profiles = Map.of(general.id(), general);
    }

    public Optional<AgentProfile> get(String id) {
        return Optional.ofNullable(profiles.get(id));
    }

    public List<AgentProfile> list() {
        return List.copyOf(profiles.values());
    }
}
