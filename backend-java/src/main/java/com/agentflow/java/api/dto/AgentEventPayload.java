package com.agentflow.java.api.dto;

public record AgentEventPayload(
        String type, String id, String delta, String toolName, String error) {}
