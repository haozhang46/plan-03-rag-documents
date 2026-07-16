package com.agentflow.java.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Path;
import org.junit.jupiter.api.Test;

class AgentScopeConfigTest {

    @Test
    void classpathOrBlankFallsBackToTmpdir() {
        Path tmp = Path.of(System.getProperty("java.io.tmpdir"), "agentflow-as-workspace");
        assertThat(AgentScopeConfig.resolveWorkspace("classpath:agentscope/workspace")).isEqualTo(tmp);
        assertThat(AgentScopeConfig.resolveWorkspace("")).isEqualTo(tmp);
        assertThat(AgentScopeConfig.resolveWorkspace(null)).isEqualTo(tmp);
    }

    @Test
    void filesystemPathIsUsedAsIs() {
        Path custom = Path.of("/tmp/custom-as-workspace");
        assertThat(AgentScopeConfig.resolveWorkspace("/tmp/custom-as-workspace")).isEqualTo(custom);
    }
}
