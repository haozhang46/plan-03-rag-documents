package com.agentflow.java.config;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.ClassPathResource;

@Configuration
public class AgentScopeConfig {

    // AgentScope needs a real filesystem Path; copy classpath AGENTS.md into tmpdir on startup.
    @Bean
    public Path agentscopeWorkspace() throws IOException {
        Path workspace = Path.of(System.getProperty("java.io.tmpdir"), "agentflow-as-workspace");
        Files.createDirectories(workspace);
        Path agentsMd = workspace.resolve("AGENTS.md");
        if (!Files.exists(agentsMd)) {
            ClassPathResource resource = new ClassPathResource("agentscope/workspace/AGENTS.md");
            try (InputStream in = resource.getInputStream()) {
                Files.copy(in, agentsMd);
            }
        }
        return workspace;
    }
}
