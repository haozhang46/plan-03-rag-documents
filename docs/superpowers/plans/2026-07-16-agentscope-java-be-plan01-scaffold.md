# AgentScope Java BE Plan 01 — Scaffold + Minimal Dial

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a new `backend-java/` Spring Boot WebFlux service that streams AgentScope Java 2.0 `HarnessAgent.streamEvents()` as framework-native SSE JSON for one built-in `AgentProfile` (`general-react`), with health check and ELK-ready JSON logging — without touching the Python BE or `fe/` yet.

**Architecture:** `agent-api` (controllers, DTO, logging MDC) wraps `agent-runtime` (AgentProfile registry + `AgentFactory` that builds a singleton `HarnessAgent`). Chat uses `RuntimeContext(userId, sessionId)` and maps typed `AgentEvent`s to SSE `data:` JSON. Unit tests mock the factory; no live LLM required in CI.

**Tech Stack:** JDK 17+, Maven 3.9+, Spring Boot 3.3.x WebFlux, AgentScope Java `2.0.0` (`agentscope-harness` + `agentscope-extensions-model-openai` for OpenAI-compatible / DeepSeek), JUnit 5, Reactor Test, Logback + `logstash-logback-encoder` JSON.

**Spec:** `docs/superpowers/specs/2026-07-16-agentscope-java-be-replacement-design.md`

**Out of this plan (later plans):** JWT auth, sessions CRUD, RAGFlow tool, Skills zip/tenant, HITL clarify, Langfuse Middleware, Redis StateStore, cutting over Python BE, `fe/` event client.

## Global Constraints

- New code lives under `backend-java/` only; do not modify `backend/` Python or `fe/` in this plan.
- AgentScope version pin: `2.0.0` (GA).
- JDK 17+; Spring Boot WebFlux (not MVC) because `streamEvents()` returns `Flux`.
- API is **framework-native**: SSE payloads use AgentScope event `type` names, not legacy Python SSE (`message`/`thinking`/`node_start`).
- Path: `POST /v1/agents/{agentId}/chat` with JSON body `{ "userId", "sessionId", "message" }` → `text/event-stream`.
- Built-in profile id: exactly `general-react`.
- Default model string: `openai:gpt-4o-mini` (reads `OPENAI_API_KEY`; swap via env `AGENTSCOPE_MODEL`).
- Workspace root: `backend-java/.agentscope/workspace` (gitignored under `backend-java/.agentscope/`).
- JSON logs must include MDC keys when present: `traceId`, `userId`, `sessionId`, `agent_id`.
- Filebeat: add input path for Java log file under host-logs pattern already used; service field `api-java`.
- Langflow: do not add any Langflow import/compat code.
- Commits: frequent, focused; never commit `.env` or API keys.
- Do not start implementation on `main` — use feature branch / worktree `feat/agentscope-java-plan01`.

## File map

| File | Responsibility |
|------|----------------|
| `backend-java/pom.xml` | Maven coords, Spring Boot, AgentScope, test deps |
| `backend-java/src/main/java/com/agentflow/java/AgentFlowJavaApplication.java` | Spring Boot entry |
| `backend-java/src/main/java/com/agentflow/java/api/HealthController.java` | `GET /health` |
| `backend-java/src/main/java/com/agentflow/java/api/ChatController.java` | SSE chat endpoint |
| `backend-java/src/main/java/com/agentflow/java/api/dto/ChatRequest.java` | Request body |
| `backend-java/src/main/java/com/agentflow/java/api/dto/AgentEventPayload.java` | SSE JSON shape |
| `backend-java/src/main/java/com/agentflow/java/api/AgentEventMapper.java` | `AgentEvent` → payload |
| `backend-java/src/main/java/com/agentflow/java/runtime/AgentProfile.java` | Profile record |
| `backend-java/src/main/java/com/agentflow/java/runtime/AgentProfileRegistry.java` | In-memory registry |
| `backend-java/src/main/java/com/agentflow/java/runtime/AgentFactory.java` | Builds/holds `HarnessAgent` |
| `backend-java/src/main/java/com/agentflow/java/runtime/AgentRuntimeService.java` | `streamChat(...)` |
| `backend-java/src/main/java/com/agentflow/java/config/AgentScopeConfig.java` | Beans + model/workspace props |
| `backend-java/src/main/resources/application.yml` | Ports, logging file path |
| `backend-java/src/main/resources/logback-spring.xml` | JSON console + file |
| `backend-java/.agentscope/workspace/AGENTS.md` | Default persona |
| `backend-java/.gitignore` | `.agentscope/state`, logs, target |
| `backend-java/src/test/java/.../HealthControllerTest.java` | Health |
| `backend-java/src/test/java/.../AgentProfileRegistryTest.java` | Registry |
| `backend-java/src/test/java/.../AgentEventMapperTest.java` | Mapper contract |
| `backend-java/src/test/java/.../ChatControllerTest.java` | SSE with mocked runtime |
| `config/filebeat/filebeat.yml` | Optional input for Java logs (only if path already mounted) |

---

### Task 1: Maven scaffold + health endpoint

**Files:**
- Create: `backend-java/pom.xml`
- Create: `backend-java/src/main/java/com/agentflow/java/AgentFlowJavaApplication.java`
- Create: `backend-java/src/main/java/com/agentflow/java/api/HealthController.java`
- Create: `backend-java/src/main/resources/application.yml`
- Create: `backend-java/.gitignore`
- Create: `backend-java/src/test/java/com/agentflow/java/api/HealthControllerTest.java`

**Interfaces:**
- Produces: `GET /health` → JSON `{"status":"ok"}`
- Produces: Spring Boot app on port `8081` (avoid clash with Python `:8000`)

- [ ] **Step 1: Write the failing test**

Create `backend-java/src/test/java/com/agentflow/java/api/HealthControllerTest.java`:

```java
package com.agentflow.java.api;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.test.web.reactive.server.WebTestClient;

@WebFluxTest(controllers = HealthController.class)
class HealthControllerTest {

    @Autowired
    WebTestClient client;

    @Test
    void healthReturnsOk() {
        client.get()
                .uri("/health")
                .exchange()
                .expectStatus().isOk()
                .expectBody()
                .jsonPath("$.status").isEqualTo("ok");
    }
}
```

- [ ] **Step 2: Create pom + application + controller so the test can compile and pass**

`backend-java/pom.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>

  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.3.5</version>
    <relativePath/>
  </parent>

  <groupId>com.agentflow</groupId>
  <artifactId>backend-java</artifactId>
  <version>0.1.0-SNAPSHOT</version>
  <name>agentflow-backend-java</name>

  <properties>
    <java.version>17</java.version>
    <agentscope.version>2.0.0</agentscope.version>
  </properties>

  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-webflux</artifactId>
    </dependency>
    <dependency>
      <groupId>io.agentscope</groupId>
      <artifactId>agentscope-harness</artifactId>
      <version>${agentscope.version}</version>
    </dependency>
    <dependency>
      <groupId>io.agentscope</groupId>
      <artifactId>agentscope-extensions-model-openai</artifactId>
      <version>${agentscope.version}</version>
    </dependency>
    <dependency>
      <groupId>net.logstash.logback</groupId>
      <artifactId>logstash-logback-encoder</artifactId>
      <version>8.0</version>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
    <dependency>
      <groupId>io.projectreactor</groupId>
      <artifactId>reactor-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>

  <build>
    <plugins>
      <plugin>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-maven-plugin</artifactId>
      </plugin>
    </plugins>
  </build>
</project>
```

`AgentFlowJavaApplication.java`:

```java
package com.agentflow.java;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class AgentFlowJavaApplication {
    public static void main(String[] args) {
        SpringApplication.run(AgentFlowJavaApplication.class, args);
    }
}
```

`HealthController.java`:

```java
package com.agentflow.java.api;

import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Mono;

@RestController
public class HealthController {
    @GetMapping("/health")
    public Mono<Map<String, String>> health() {
        return Mono.just(Map.of("status", "ok"));
    }
}
```

`application.yml`:

```yaml
server:
  port: 8081

logging:
  file:
    name: logs/backend-java.log

agentscope:
  model: ${AGENTSCOPE_MODEL:openai:gpt-4o-mini}
  workspace: ${AGENTSCOPE_WORKSPACE:.agentscope/workspace}
```

`backend-java/.gitignore`:

```gitignore
target/
logs/
.agentscope/
*.iml
.idea/
.classpath
.project
.settings/
```

- [ ] **Step 3: Run test**

```bash
cd backend-java && mvn -q test -Dtest=HealthControllerTest
```

Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add backend-java/pom.xml backend-java/src backend-java/.gitignore
git commit -m "feat(backend-java): scaffold Spring WebFlux app with /health"
```

---

### Task 2: AgentProfile registry

**Files:**
- Create: `backend-java/src/main/java/com/agentflow/java/runtime/AgentProfile.java`
- Create: `backend-java/src/main/java/com/agentflow/java/runtime/AgentProfileRegistry.java`
- Create: `backend-java/src/test/java/com/agentflow/java/runtime/AgentProfileRegistryTest.java`

**Interfaces:**
- Produces:
  - `record AgentProfile(String id, String title, String systemPrompt, String model)`
  - `AgentProfileRegistry.get(String id) -> Optional<AgentProfile>`
  - `AgentProfileRegistry.list() -> List<AgentProfile>`
  - Built-in: `id="general-react"`, title `"General ReAct"`, systemPrompt `"You are a helpful assistant."`, model from config default

- [ ] **Step 1: Write failing tests**

```java
package com.agentflow.java.runtime;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class AgentProfileRegistryTest {

    @Test
    void getGeneralReact() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        AgentProfile p = registry.get("general-react").orElseThrow();
        assertEquals("general-react", p.id());
        assertEquals("General ReAct", p.title());
        assertEquals("openai:gpt-4o-mini", p.model());
        assertFalse(p.systemPrompt().isBlank());
    }

    @Test
    void unknownReturnsEmpty() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        assertTrue(registry.get("nope").isEmpty());
    }

    @Test
    void listContainsGeneralReact() {
        AgentProfileRegistry registry = new AgentProfileRegistry("openai:gpt-4o-mini");
        assertTrue(registry.list().stream().anyMatch(p -> p.id().equals("general-react")));
    }
}
```

- [ ] **Step 2: Implement**

`AgentProfile.java`:

```java
package com.agentflow.java.runtime;

public record AgentProfile(String id, String title, String systemPrompt, String model) {}
```

`AgentProfileRegistry.java`:

```java
package com.agentflow.java.runtime;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class AgentProfileRegistry {

    private final Map<String, AgentProfile> profiles;

    public AgentProfileRegistry(@Value("${agentscope.model}") String defaultModel) {
        AgentProfile general = new AgentProfile(
                "general-react",
                "General ReAct",
                "You are a helpful assistant.",
                defaultModel);
        this.profiles = Map.of(general.id(), general);
    }

    /** Test / explicit constructor */
    public AgentProfileRegistry(String defaultModel) {
        this.profiles = Map.of(
                "general-react",
                new AgentProfile(
                        "general-react",
                        "General ReAct",
                        "You are a helpful assistant.",
                        defaultModel));
    }

    public Optional<AgentProfile> get(String id) {
        return Optional.ofNullable(profiles.get(id));
    }

    public List<AgentProfile> list() {
        return List.copyOf(profiles.values());
    }
}
```

**Note:** Having two constructors both taking `String` will conflict with Spring `@Value`. Use a single constructor:

```java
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
```

Tests construct with `new AgentProfileRegistry("openai:gpt-4o-mini")` — same single constructor.

- [ ] **Step 3: Run tests**

```bash
cd backend-java && mvn -q test -Dtest=AgentProfileRegistryTest
```

Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add backend-java/src/main/java/com/agentflow/java/runtime \
  backend-java/src/test/java/com/agentflow/java/runtime
git commit -m "feat(backend-java): add AgentProfile registry with general-react"
```

---

### Task 3: AgentEventMapper contract

**Files:**
- Create: `backend-java/src/main/java/com/agentflow/java/api/dto/AgentEventPayload.java`
- Create: `backend-java/src/main/java/com/agentflow/java/api/AgentEventMapper.java`
- Create: `backend-java/src/test/java/com/agentflow/java/api/AgentEventMapperTest.java`

**Interfaces:**
- Produces: `AgentEventPayload(String type, String id, String delta, String toolName, String error)`
- Produces: `AgentEventMapper.toPayload(AgentEvent event) -> AgentEventPayload`
- Mapping rules (v1 whitelist):
  - `TEXT_BLOCK_DELTA` → type=`TEXT_BLOCK_DELTA`, `delta` from event
  - `TOOL_CALL_START` → type=`TOOL_CALL_START`, `toolName` from event
  - `AGENT_ERROR` or unknown error-like → type from `event.getType().name()`, `error` message if available
  - All other types → type=`event.getType().name()`, other fields null (still emitted)

Because exact AgentScope event class APIs may differ slightly by patch, implement mapper with `instanceof` checks against:
- `io.agentscope.core.event.TextBlockDeltaEvent`
- `io.agentscope.core.event.ToolCallStartEvent`

If a class/method name differs after dependency resolve, adjust to the actual 2.0.0 API **without changing the payload field names** (`type`, `id`, `delta`, `toolName`, `error`).

- [ ] **Step 1: Write failing tests using minimal stubs if needed**

Prefer real event classes from the dependency. If constructors are package-private, use Mockito mock:

```java
package com.agentflow.java.api;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.agentflow.java.api.dto.AgentEventPayload;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.AgentEventType;
import io.agentscope.core.event.TextBlockDeltaEvent;
import org.junit.jupiter.api.Test;

class AgentEventMapperTest {

    private final AgentEventMapper mapper = new AgentEventMapper();

    @Test
    void mapsTextDelta() {
        TextBlockDeltaEvent event = mock(TextBlockDeltaEvent.class);
        when(event.getType()).thenReturn(AgentEventType.TEXT_BLOCK_DELTA);
        when(event.getId()).thenReturn("e1");
        when(event.getDelta()).thenReturn("Hello");

        AgentEventPayload p = mapper.toPayload(event);
        assertEquals("TEXT_BLOCK_DELTA", p.type());
        assertEquals("e1", p.id());
        assertEquals("Hello", p.delta());
    }

    @Test
    void mapsUnknownTypeWithNameOnly() {
        AgentEvent event = mock(AgentEvent.class);
        when(event.getType()).thenReturn(AgentEventType.AGENT_END);
        when(event.getId()).thenReturn("e2");

        AgentEventPayload p = mapper.toPayload(event);
        assertEquals("AGENT_END", p.type());
        assertEquals("e2", p.id());
        assertNull(p.delta());
    }
}
```

If `AgentEventType.AGENT_END` does not exist, use any non-delta enum constant present in 2.0.0 (e.g. look up via IDE / `javap`). Keep assertion on `p.type()` equaling `event.getType().name()`.

- [ ] **Step 2: Implement DTO + mapper**

```java
package com.agentflow.java.api.dto;

public record AgentEventPayload(
        String type, String id, String delta, String toolName, String error) {}
```

```java
package com.agentflow.java.api;

import com.agentflow.java.api.dto.AgentEventPayload;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.TextBlockDeltaEvent;
import io.agentscope.core.event.ToolCallStartEvent;
import org.springframework.stereotype.Component;

@Component
public class AgentEventMapper {

    public AgentEventPayload toPayload(AgentEvent event) {
        String type = event.getType() != null ? event.getType().name() : "UNKNOWN";
        String id = event.getId();
        if (event instanceof TextBlockDeltaEvent delta) {
            return new AgentEventPayload(type, id, delta.getDelta(), null, null);
        }
        if (event instanceof ToolCallStartEvent tool) {
            return new AgentEventPayload(type, id, null, tool.getToolCallName(), null);
        }
        return new AgentEventPayload(type, id, null, null, null);
    }
}
```

- [ ] **Step 3: Run tests**

```bash
cd backend-java && mvn -q test -Dtest=AgentEventMapperTest
```

Expected: PASS (fix compile errors against real AgentScope APIs if names differ)

- [ ] **Step 4: Commit**

```bash
git add backend-java/src/main/java/com/agentflow/java/api \
  backend-java/src/test/java/com/agentflow/java/api/AgentEventMapperTest.java
git commit -m "feat(backend-java): map AgentScope events to SSE JSON payload"
```

---

### Task 4: AgentFactory + AgentRuntimeService + ChatController

**Files:**
- Create: `backend-java/src/main/java/com/agentflow/java/config/AgentScopeConfig.java`
- Create: `backend-java/src/main/java/com/agentflow/java/runtime/AgentFactory.java`
- Create: `backend-java/src/main/java/com/agentflow/java/runtime/AgentRuntimeService.java`
- Create: `backend-java/src/main/java/com/agentflow/java/api/dto/ChatRequest.java`
- Create: `backend-java/src/main/java/com/agentflow/java/api/ChatController.java`
- Create: `backend-java/.agentscope/workspace/AGENTS.md` (tracked template — put under `src/main/resources/workspace-template/AGENTS.md` and copy on startup **or** commit a small template at `backend-java/src/main/resources/agentscope/AGENTS.md` and point workspace there)
- Create: `backend-java/src/test/java/com/agentflow/java/api/ChatControllerTest.java`

**Interfaces:**
- Produces:
  - `AgentFactory.agentFor(AgentProfile profile) -> HarnessAgent` (cache by profile id; singleton agent per profile)
  - `AgentRuntimeService.streamChat(agentId, userId, sessionId, message) -> Flux<AgentEventPayload>`
    - 404-equivalent: empty profile → `IllegalArgumentException` with message `unknown agent: {id}`
  - `POST /v1/agents/{agentId}/chat` body `ChatRequest(userId, sessionId, message)` → SSE of JSON payloads
  - Sets Reactor/MDC context: `userId`, `sessionId`, `agent_id` for the stream duration

**Workspace:** Use `src/main/resources/agentscope/workspace` as default workspace path via config so tests do not depend on gitignored dirs:

```
backend-java/src/main/resources/agentscope/workspace/AGENTS.md
```

Content:

```markdown
# Agent

You are AgentFlow's general-react assistant.
```

Update `application.yml`:

```yaml
agentscope:
  model: ${AGENTSCOPE_MODEL:openai:gpt-4o-mini}
  workspace: ${AGENTSCOPE_WORKSPACE:classpath:agentscope/workspace}
```

If AgentScope requires a real filesystem `Path` (not classpath), resolve to a temp or `target/agentscope-workspace` copied from resources in `AgentScopeConfig` `@PostConstruct`. Prefer:

```java
Path workspace = Path.of(System.getProperty("java.io.tmpdir"), "agentflow-as-workspace");
Files.createDirectories(workspace);
// copy AGENTS.md from classpath if missing
```

Document the chosen approach in a one-line comment in `AgentScopeConfig`.

- [ ] **Step 1: Write failing ChatControllerTest with mocked AgentRuntimeService**

```java
package com.agentflow.java.api;

import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.when;

import com.agentflow.java.api.dto.AgentEventPayload;
import com.agentflow.java.runtime.AgentRuntimeService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;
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
        when(runtime.streamChat(eq("missing"), any(), any(), any()))
                .thenReturn(Flux.error(new IllegalArgumentException("unknown agent: missing")));

        client.post()
                .uri("/v1/agents/missing/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue("""
                    {"userId":"u1","sessionId":"s1","message":"hi"}
                    """)
                .exchange()
                .expectStatus().isNotFound();
    }
}
```

Wire `@ControllerAdvice` or handle in controller: `IllegalArgumentException` starting with `unknown agent:` → 404.

- [ ] **Step 2: Implement factory, service, controller**

`ChatRequest.java`:

```java
package com.agentflow.java.api.dto;

public record ChatRequest(String userId, String sessionId, String message) {}
```

`AgentFactory.java` (adjust builder imports to real 2.0.0 API):

```java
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
```

`AgentRuntimeService.java`:

```java
package com.agentflow.java.runtime;

import com.agentflow.java.api.AgentEventMapper;
import com.agentflow.java.api.dto.AgentEventPayload;
import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.UserMessage;
import org.slf4j.MDC;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Flux;

@Service
public class AgentRuntimeService {

    private final AgentProfileRegistry registry;
    private final AgentFactory factory;
    private final AgentEventMapper mapper;

    public AgentRuntimeService(
            AgentProfileRegistry registry, AgentFactory factory, AgentEventMapper mapper) {
        this.registry = registry;
        this.factory = factory;
        this.mapper = mapper;
    }

    public Flux<AgentEventPayload> streamChat(
            String agentId, String userId, String sessionId, String message) {
        AgentProfile profile = registry
                .get(agentId)
                .orElseThrow(() -> new IllegalArgumentException("unknown agent: " + agentId));

        RuntimeContext ctx = RuntimeContext.builder()
                .userId(userId)
                .sessionId(sessionId)
                .build();

        return factory.agentFor(profile)
                .streamEvents(new UserMessage(message), ctx)
                .map(mapper::toPayload)
                .doOnSubscribe(s -> {
                    MDC.put("userId", userId);
                    MDC.put("sessionId", sessionId);
                    MDC.put("agent_id", agentId);
                })
                .doFinally(signal -> MDC.clear());
    }
}
```

`ChatController.java`:

```java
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
                .map(payload -> ServerSentEvent.builder(payload).build());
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
```

`AgentScopeConfig.java` — provide `Path agentscopeWorkspace` bean (tmpdir + AGENTS.md copy).

- [ ] **Step 3: Run tests**

```bash
cd backend-java && mvn -q test -Dtest=ChatControllerTest,AgentProfileRegistryTest,HealthControllerTest,AgentEventMapperTest
```

Expected: all PASS

- [ ] **Step 4: Commit**

```bash
git add backend-java
git commit -m "feat(backend-java): stream HarnessAgent events via POST /v1/agents/{id}/chat"
```

---

### Task 5: JSON logging for ELK

**Files:**
- Create: `backend-java/src/main/resources/logback-spring.xml`
- Modify: `config/filebeat/filebeat.yml` (add Java filestream input if `logs/backend-java.log` is visible to Filebeat host-logs mount — otherwise document in plan note and only ensure app writes JSON to `logs/backend-java.log`)
- Create: `backend-java/src/test/java/com/agentflow/java/logging/JsonLoggingSmokeTest.java` (optional light assert that logback config loads)

**Interfaces:**
- Console + file appenders emit JSON with fields: `@timestamp`, `level`, `logger_name`, `message`, and MDC keys `traceId`, `userId`, `sessionId`, `agent_id` when set.

- [ ] **Step 1: Add logback-spring.xml**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <include resource="org/springframework/boot/logging/logback/defaults.xml"/>

  <appender name="JSON_CONSOLE" class="ch.qos.logback.core.ConsoleAppender">
    <encoder class="net.logstash.logback.encoder.LogstashEncoder">
      <includeMdcKeyName>traceId</includeMdcKeyName>
      <includeMdcKeyName>userId</includeMdcKeyName>
      <includeMdcKeyName>sessionId</includeMdcKeyName>
      <includeMdcKeyName>agent_id</includeMdcKeyName>
    </encoder>
  </appender>

  <appender name="JSON_FILE" class="ch.qos.logback.core.rolling.RollingFileAppender">
    <file>${LOG_FILE:-logs/backend-java.log}</file>
    <rollingPolicy class="ch.qos.logback.core.rolling.SizeAndTimeBasedRollingPolicy">
      <fileNamePattern>logs/backend-java.%d{yyyy-MM-dd}.%i.log</fileNamePattern>
      <maxFileSize>50MB</maxFileSize>
      <maxHistory>7</maxHistory>
    </rollingPolicy>
    <encoder class="net.logstash.logback.encoder.LogstashEncoder">
      <includeMdcKeyName>traceId</includeMdcKeyName>
      <includeMdcKeyName>userId</includeMdcKeyName>
      <includeMdcKeyName>sessionId</includeMdcKeyName>
      <includeMdcKeyName>agent_id</includeMdcKeyName>
    </encoder>
  </appender>

  <root level="INFO">
    <appender-ref ref="JSON_CONSOLE"/>
    <appender-ref ref="JSON_FILE"/>
  </root>
</configuration>
```

- [ ] **Step 2: Filebeat (only if host-logs already collects `*.log`)**

If `config/filebeat/filebeat.yml` already has `paths: [/host-logs/*.log]`, ensure Java log is copied/mounted into that directory in compose docs — **do not** broaden Docker log scraping. Optionally set `fields.service: api-java` via a dedicated filestream when a distinct path exists.

Prefer minimal change: add a short comment in `backend-java/README.md` (create brief README):

```markdown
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
```

- [ ] **Step 3: Run full module tests**

```bash
cd backend-java && mvn -q test
```

Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add backend-java/src/main/resources/logback-spring.xml backend-java/README.md config/filebeat/filebeat.yml
git commit -m "feat(backend-java): JSON logging for ELK and module README"
```

---

### Task 6: Plan 01 verification checklist

**Files:** none new (verification only)

- [ ] **Step 1: Run full test suite**

```bash
cd backend-java && mvn test
```

Expected: BUILD SUCCESS, all tests green.

- [ ] **Step 2: Manual smoke (optional if API key present)**

```bash
curl -s http://localhost:8081/health
curl -N -X POST http://localhost:8081/v1/agents/general-react/chat \
  -H 'Content-Type: application/json' \
  -d '{"userId":"u1","sessionId":"s1","message":"Say hi in one word"}'
```

Expected: health ok; SSE lines with `TEXT_BLOCK_DELTA` (requires `OPENAI_API_KEY`).

- [ ] **Step 3: Update spec status line** (optional one-liner)

In `docs/superpowers/specs/2026-07-16-agentscope-java-be-replacement-design.md`, change Status to mention Plan 01 in progress/done only if user asked — **skip unless explicitly needed**. Prefer leave spec unchanged.

- [ ] **Step 4: Final commit if any leftover**

Only if uncommitted Plan 01 files remain.

---

## Self-review (plan author)

1. **Spec coverage (Plan 01 slice):** Scaffold, AgentProfile, streamEvents SSE, JSON/ELK logging — covered. Auth, RAGFlow, Skills, HITL, Langfuse — explicitly deferred to later plans.
2. **Placeholders:** None intentional; AgentScope class/method names may need adjust-to-compile against 2.0.0 jars — payload field names are fixed.
3. **Type consistency:** `AgentProfile`, `ChatRequest`, `AgentEventPayload`, `AgentRuntimeService.streamChat` signatures consistent across tasks.

## Later plans (not this file)

- **Plan 02:** JWT auth + sessions API parity  
- **Plan 03:** RAGFlow tool + dataset auth + `knowledge-rag` profile  
- **Plan 04:** Skills load + HITL approve/clarify  
- **Plan 05:** Langfuse Middleware + Redis StateStore  
- **Plan 06:** `fe/` native event client cutover  
