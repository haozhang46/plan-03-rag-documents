# backend-java

Spring Boot + AgentScope Java 2.0 (Plan 01).

## Run

```bash
export OPENAI_API_KEY=...
mvn spring-boot:run
```

Health: `GET http://localhost:8081/health`

Chat SSE: `POST http://localhost:8081/v1/agents/general-react/chat`

## Logs / ELK

JSON lines in `logs/backend-java.log`. Ship via existing Filebeat host-logs input (`service` may show as `api` unless a dedicated input is added).
