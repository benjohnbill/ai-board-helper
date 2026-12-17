package com.example.ragmcp.search;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;
import software.amazon.awssdk.core.exception.SdkException;

@RestController
public class CodeSearchController {

    private final CodeSearchService codeSearch;

    public CodeSearchController(CodeSearchService codeSearch) {
        this.codeSearch = codeSearch;
    }

    @GetMapping("/api/code/search")
    public List<CodeSearchService.CodeSearchResult> search(
            @RequestParam @NotBlank @Size(max = 2000) String query,
            @RequestParam(required = false) String className) {
        try {
            return codeSearch.search(query, className);
        } catch (SdkException exception) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Bedrock code search failed.", exception);
        }
    }
}
