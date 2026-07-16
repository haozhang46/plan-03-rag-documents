package com.agentflow.java.logging;

import ch.qos.logback.classic.LoggerContext;
import ch.qos.logback.classic.joran.JoranConfigurator;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.Appender;
import ch.qos.logback.core.ConsoleAppender;
import net.logstash.logback.encoder.LogstashEncoder;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.core.io.ClassPathResource;

import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class JsonLoggingSmokeTest {

    @Test
    void logbackConfigLoadsJsonConsoleAppender() throws Exception {
        LoggerContext context = (LoggerContext) LoggerFactory.getILoggerFactory();
        context.reset();

        JoranConfigurator configurator = new JoranConfigurator();
        configurator.setContext(context);
        configurator.doConfigure(new ClassPathResource("logback-spring.xml").getInputStream());

        Appender<ILoggingEvent> console = context.getLogger("ROOT").getAppender("JSON_CONSOLE");
        assertNotNull(console, "JSON_CONSOLE appender should be configured");
        assertTrue(console instanceof ConsoleAppender);

        ConsoleAppender<ILoggingEvent> jsonConsole = (ConsoleAppender<ILoggingEvent>) console;
        assertTrue(jsonConsole.getEncoder() instanceof LogstashEncoder);
    }
}
