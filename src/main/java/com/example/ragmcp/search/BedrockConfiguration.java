package com.example.ragmcp.search;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.bedrockagentruntime.BedrockAgentRuntimeClient;

@Configuration(proxyBeanMethods = false)
class BedrockConfiguration {

    @Bean
    BedrockAgentRuntimeClient bedrockAgentRuntimeClient(@Value("${ragmcp.bedrock.region}") String region) {
        return BedrockAgentRuntimeClient.builder()
                .region(Region.of(region))
                .build();
    }
}
