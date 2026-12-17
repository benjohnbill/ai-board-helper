package com.example.ragmcp.indexing;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParseProblemException;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.Range;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node.TreeTraversal;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.RecordDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.resolution.UnsolvedSymbolException;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import tools.jackson.databind.json.JsonMapper;

public final class CodeChunkExporter {

    private static final String PROJECT_PACKAGE = "com.example.ragmcp";
    private static final Path SOURCE_ROOT = Path.of("src/main/java");
    private static final Path CART_SOURCE = SOURCE_ROOT.resolve("com/example/ragmcp/cart");

    public static void main(String[] args) throws IOException {
        List<CodeChunk> chunks = readCartMethods();
        Path outputRoot = Files.createDirectories(Path.of("target/code-chunks"));
        Path stagingDirectory = Files.createTempDirectory(outputRoot, ".export-");
        var jsonWriter = JsonMapper.builder().build().writerWithDefaultPrettyPrinter();

        for (CodeChunk chunk : chunks) {
            Path document = stagingDirectory.resolve(chunk.relativePath());
            Files.createDirectories(document.getParent());
            Files.writeString(document, chunk.text());
            Files.writeString(document.resolveSibling(document.getFileName() + ".metadata.json"),
                    jsonWriter.writeValueAsString(Map.of("metadataAttributes", chunk.metadata())) + "\n");
        }

        String exportName = stagingDirectory.getFileName().toString().substring(1);
        Path exportDirectory = Files.move(stagingDirectory, outputRoot.resolve(exportName), StandardCopyOption.ATOMIC_MOVE);
        System.out.printf("Exported %d method chunks to %s%n", chunks.size(), exportDirectory);
    }

    private static List<CodeChunk> readCartMethods() throws IOException {
        var typeSolver = new CombinedTypeSolver(new JavaParserTypeSolver(SOURCE_ROOT), new ReflectionTypeSolver(false));
        var parser = new JavaParser(new ParserConfiguration()
                .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
                .setSymbolResolver(new JavaSymbolSolver(typeSolver)));
        List<CodeChunk> chunks = new ArrayList<>();
        try (var paths = Files.walk(CART_SOURCE)) {
            for (Path source : paths.filter(Files::isRegularFile)
                    .filter(path -> path.toString().endsWith(".java")).sorted().toList()) {
                var result = parser.parse(source);
                if (!result.isSuccessful()) {
                    throw new IOException("Could not parse " + source, new ParseProblemException(result.getProblems()));
                }
                CompilationUnit unit = result.getResult().orElseThrow();
                for (MethodDeclaration method : unit.findAll(MethodDeclaration.class)) {
                    chunks.add(toChunk(source, unit, method));
                }
            }
        }
        return chunks;
    }

    private static CodeChunk toChunk(Path source, CompilationUnit unit, MethodDeclaration method) {
        String packageName = unit.getPackageDeclaration().orElseThrow().getNameAsString();
        String className = method.stream(TreeTraversal.PARENTS)
                .filter(TypeDeclaration.class::isInstance).map(TypeDeclaration.class::cast)
                .findFirst().orElseThrow().getNameAsString();
        String methodName = method.getNameAsString();
        Range range = method.getRange().orElseThrow();
        int startLine = method.getJavadocComment().flatMap(comment -> comment.getRange())
                .map(commentRange -> commentRange.begin.line).orElse(range.begin.line);

        Map<String, Object> metadata = new LinkedHashMap<>();
        metadata.put("documentType", "source_code");
        metadata.put("domain", CART_SOURCE.getFileName().toString());
        metadata.put("package", packageName);
        metadata.put("className", className);
        metadata.put("methodName", methodName);
        metadata.put("sourcePath", source.toString());
        metadata.put("startLine", startLine);
        metadata.put("endLine", range.end.line);
        List<String> callsTo = method.findAll(MethodCallExpr.class).stream()
                .map(CodeChunkExporter::resolveCall)
                .flatMap(Optional::stream)
                .filter(call -> call.startsWith(PROJECT_PACKAGE + "."))
                .distinct().sorted().toList();
        if (!callsTo.isEmpty()) {
            metadata.put("callsTo", callsTo);
        }

        String heading = packageName + "." + className + "." + methodName;
        StringBuilder text = new StringBuilder(heading).append("\n\n").append(method).append('\n');
        for (var parameter : method.getParameters()) {
            if (parameter.isAnnotationPresent("Valid") || parameter.isAnnotationPresent("jakarta.validation.Valid")) {
                var type = parameter.getType().resolve();
                if (type.isReferenceType()) {
                    type.asReferenceType().getTypeDeclaration()
                            .flatMap(declaration -> declaration.toAst(RecordDeclaration.class))
                            .ifPresent(record -> text.append("\nRequest validation\n\n").append(record).append('\n'));
                }
            }
        }

        String filename = className + "." + methodName + "-" + range.begin.line + "-" + range.begin.column + ".txt";
        Path relativePath = CART_SOURCE.relativize(source.getParent()).resolve(filename);
        return new CodeChunk(relativePath, text.toString(), metadata);
    }

    private static Optional<String> resolveCall(MethodCallExpr call) {
        try {
            return Optional.of(call.resolve().getQualifiedName());
        } catch (UnsolvedSymbolException exception) {
            return Optional.empty();
        }
    }

    private record CodeChunk(Path relativePath, String text, Map<String, Object> metadata) {
    }
}
