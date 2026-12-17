package com.example.ragmcp.search;

import java.util.List;
import org.springframework.ai.mcp.annotation.McpTool;
import org.springframework.ai.mcp.annotation.McpToolParam;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;
import software.amazon.awssdk.core.exception.SdkException;

@Component
public class CodeSearchTool {

    private final CodeSearchService codeSearch;

    public CodeSearchTool(CodeSearchService codeSearch) {
        this.codeSearch = codeSearch;
    }

    @McpTool(name = "search_code",
            description = "Search the project's indexed source code. Results include code, file path, line range, and source URI.",
            generateOutputSchema = true,
            annotations = @McpTool.McpAnnotations(readOnlyHint = true))
    public SearchResults searchCode(
            @McpToolParam(description = "Question or keywords about the source code (1 to 2000 characters).") String query,
            @McpToolParam(description = "Optional simple class name, such as CartService.", required = false) String className) {
        if (!StringUtils.hasText(query) || query.length() > 2000) {
            throw new IllegalArgumentException("query must contain between 1 and 2000 characters, including non-whitespace text.");
        }

        try {
            return new SearchResults(codeSearch.search(query, className));
        } catch (SdkException exception) {
            throw new IllegalStateException("Bedrock code search failed.", exception);
        }
    }

    public record SearchResults(List<CodeSearchService.CodeSearchResult> results) {
    }
}
