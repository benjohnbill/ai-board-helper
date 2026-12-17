package com.example.ragmcp.search;

import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import software.amazon.awssdk.core.document.Document;
import software.amazon.awssdk.services.bedrockagentruntime.BedrockAgentRuntimeClient;
import software.amazon.awssdk.services.bedrockagentruntime.model.KnowledgeBaseRetrievalResult;
import software.amazon.awssdk.services.bedrockagentruntime.model.KnowledgeBaseVectorSearchConfiguration;
import software.amazon.awssdk.services.bedrockagentruntime.model.RetrievalFilter;
import software.amazon.awssdk.services.bedrockagentruntime.model.RetrievalResultS3Location;
import software.amazon.awssdk.services.bedrockagentruntime.model.SearchType;

@Service
public class CodeSearchService {

    private final BedrockAgentRuntimeClient bedrock;
    private final String knowledgeBaseId;

    public CodeSearchService(BedrockAgentRuntimeClient bedrock,
                             @Value("${ragmcp.bedrock.knowledge-base-id}") String knowledgeBaseId) {
        this.bedrock = bedrock;
        this.knowledgeBaseId = knowledgeBaseId;
    }

    public List<CodeSearchResult> search(String query, String className) {
        var vectorSearch = KnowledgeBaseVectorSearchConfiguration.builder()
                .overrideSearchType(SearchType.HYBRID)
                .numberOfResults(5);

        if (StringUtils.hasText(className)) {
            vectorSearch.filter(RetrievalFilter.builder()
                    .equalsValue(attribute -> attribute.key("className").value(Document.fromString(className.strip())))
                    .build());
        }

        return bedrock.retrieve(request -> request
                        .knowledgeBaseId(knowledgeBaseId)
                        .retrievalQuery(retrievalQuery -> retrievalQuery.text(query))
                        .retrievalConfiguration(configuration -> configuration.vectorSearchConfiguration(vectorSearch.build())))
                .retrievalResults()
                .stream()
                .map(CodeSearchService::toSearchResult)
                .toList();
    }

    private static CodeSearchResult toSearchResult(KnowledgeBaseRetrievalResult result) {
        Map<String, Document> metadata = result.metadata();
        Document file = metadata.get("sourcePath");
        RetrievalResultS3Location source = result.location() == null ? null : result.location().s3Location();

        return new CodeSearchResult(
                result.content() == null ? null : result.content().text(),
                file != null && file.isString() ? file.asString() : null,
                lineNumber(metadata.get("startLine")),
                lineNumber(metadata.get("endLine")),
                source == null ? null : source.uri());
    }

    private static Integer lineNumber(Document value) {
        return value != null && value.isNumber() ? value.asNumber().bigDecimalValue().intValue() : null;
    }

    public record CodeSearchResult(String code, String file, Integer startLine, Integer endLine, String source) {
    }
}
