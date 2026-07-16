package com.agentflow.java.config;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.ClassPathResource;

@Configuration
public class AgentScopeConfig {

    // Real filesystem path → use/create it; unset or classpath: → tmpdir; seed AGENTS.md from classpath if missing.
    @Bean
    public Path agentscopeWorkspace(
            @Value("${agentscope.workspace:classpath:agentscope/workspace}") String workspaceProp)
            throws IOException {
        Path workspace = resolveWorkspace(workspaceProp);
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

    static Path resolveWorkspace(String workspaceProp) {
        if (workspaceProp == null
                || workspaceProp.isBlank()
                || workspaceProp.startsWith("classpath:")) {
            return Path.of(System.getProperty("java.io.tmpdir"), "agentflow-as-workspace");
        }
        return Path.of(workspaceProp);
    }
}
