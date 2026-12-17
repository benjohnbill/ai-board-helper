# RAGMCP

## 프로젝트 소개

RAGMCP는 메서드에 관한 질문에 답하는 코드 검색 도우미입니다. Codex가 MCP로 관련 Java 메서드를 검색하고 **파일 경로와 줄 번호**를 근거로 답합니다.

> 재고가 5권이고 이미 3권을 담았습니다. 같은 책을 3권 더 담으면 어떻게 되나요?
>
> 합계가 6권이라 `409 Conflict`로 거절되고 기존 3권은 그대로 남습니다. [CartService.java 24–31행](src/main/java/com/example/ragmcp/cart/CartService.java#L24-L31)에서 재고를 검사한 뒤에만 수량을 저장합니다.

### 아키텍처

![RAGMCP 아키텍처. 주황색은 코드 등록, 파란색은 검색 요청, 보라색은 OpenSearch에서의 코드 검색, 청록색은 검색 결과와 답변 전달을 나타냅니다.](docs/diagrams/architecture.png)

## 사용 기술

- **서버** · Java 21, Spring Boot, Spring AI MCP, Maven
- **코드 분석과 검색** · JavaParser, Amazon S3, Bedrock Knowledge Bases, Titan Text Embeddings V2, OpenSearch Serverless
- **질문과 답변** · Codex가 MCP 클라이언트와 Agent 역할을 맡습니다.

## 실행 방법과 환경 변수

Java 21, Maven, AWS CLI v2, Codex CLI가 필요합니다. `AWS_PROFILE`에 색인이 완료된 Bedrock 지식 베이스에 `bedrock:Retrieve` 권한이 있는 AWS 프로필을 지정합니다. 리전과 지식 베이스 ID는 [application.properties](src/main/resources/application.properties)에서 설정합니다.

프로젝트 루트에서 서버를 실행합니다.

```bash
aws login --profile ragmcp --region ap-northeast-2
AWS_PROFILE=ragmcp mvn -Dmaven.repo.local=target/maven-repository spring-boot:run
```

다른 터미널에서 Codex를 실행합니다. 서버 등록 명령인 `codex mcp add`는 처음 한 번만 실행합니다.

```bash
codex mcp add ragmcp --url http://127.0.0.1:8080/mcp
codex
```


## 웹 화면 설명

현재 전용 웹 화면은 없습니다. Codex 대화창에서 질문하고, 답변에 표시된 파일 경로와 줄 번호로 원본 코드를 확인합니다.

## API 목록

| 요청 | 입력 | 동작 |
| --- | --- | --- |
| [`POST /api/cart/items`](src/main/java/com/example/ragmcp/cart/CartController.java#L19-L29) | `bookId`, `quantity` | 책을 담고 합산 수량을 반환합니다. |
| [`GET /api/code/search`](src/main/java/com/example/ragmcp/search/CodeSearchController.java#L22-L30) | `query`, 선택값 `className` | 관련 코드와 출처를 검색합니다. |
| `POST /mcp` | MCP 메시지 | Codex가 도구 목록을 조회하거나 `search_code`를 호출합니다. |

## 데이터 구조

- **장바구니** · [CartService](src/main/java/com/example/ragmcp/cart/CartService.java#L12-L13)가 책 ID별 재고와 장바구니 수량을 각각 별도의 `Map`에 저장합니다. 서버를 재시작하면 장바구니가 비워집니다.
- **검색 문서** · 메서드 본문은 `.txt`로, 도메인·클래스명·메서드명·파일 경로·줄 범위는 `.txt.metadata.json`으로 저장합니다.

## RAG 구현 방식

### 1. 코드 등록 (색인)

1. 동기화가 시작되면 **Bedrock KB**가 S3에서 메서드 단위로 나눈 Java 코드와 메타데이터를 읽습니다.
2. KB가 Amazon Titan에 코드 임베딩을 요청합니다.
3. KB가 Titan에서 받은 벡터와 코드 원문, 메타데이터를 OpenSearch Serverless에 보냅니다.

### 2. 질문 검색 (Retrieve)

1. Spring Boot가 `Retrieve`로 질문을 보내면 **Bedrock KB**가 Titan에 질문 임베딩을 요청합니다.
2. KB가 질문 벡터와 키워드로 OpenSearch에 하이브리드 검색을 요청합니다.
3. KB가 관련 코드와 출처를 최대 5건까지 Spring Boot에 반환합니다. **Codex**는 MCP로 받은 근거를 바탕으로 답하고, 근거가 부족하면 그 점을 알립니다.

### OpenSearch Serverless의 역할

- **저장** · `ragmcp-cart-index`에 메서드별로 코드 원문, 임베딩 벡터, 클래스명, 파일 경로, 줄 번호를 저장합니다.
- **검색** · 질문과 코드의 의미가 얼마나 비슷한지, 어떤 키워드가 일치하는지 함께 비교해 관련 코드를 찾습니다. `className=CartService`를 지정하면 해당 클래스 안에서만 검색합니다.

<details>
<summary>AWS 구성과 코드 색인 과정</summary>

1. [`CodeChunkExporter`](src/main/java/com/example/ragmcp/indexing/CodeChunkExporter.java)가 JavaParser로 메서드를 분리하고 각 메서드에 클래스명, 파일 경로, 줄 번호를 붙입니다. Bedrock의 추가 청킹은 `NONE`으로 설정했습니다.
2. [갱신 스크립트](scripts/refresh_code_index.py#L149-L166)가 변경된 코드와 메타데이터를 S3에 올리고 [Bedrock 동기화](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-data-source-sync-ingest.html)를 시작합니다.
3. Bedrock KB가 Titan에 코드 청크를 보내고, 돌려받은 벡터를 OpenSearch의 `ragmcp-cart-index`에 저장합니다.
4. 동기화가 끝나면 [`search_code` 검증](scripts/refresh_code_index.py#L190-L212)으로 검색된 코드와 출처가 로컬 파일과 일치하는지 확인합니다.

| 현재 청크 | 함께 저장하는 코드 | 답할 수 있는 질문 |
| --- | --- | --- |
| [`CartController.addBook`](src/main/java/com/example/ragmcp/cart/CartController.java#L19-L26) | `@PostMapping`, 서비스 호출, `AddBookRequest` 검증 규칙 | 어떤 API가 요청을 받고 수량을 어떻게 검증하나요? |
| [`CartService.addBook`](src/main/java/com/example/ragmcp/cart/CartService.java#L15-L32) | Javadoc, 수량 합산, 재고 검사, 저장 순서 | 재고 초과 시 어떤 예외가 발생하고 기존 수량은 어떻게 되나요? |

</details>

<details>
<summary>AWS 리소스와 접근 권한</summary>

[서버 설정](src/main/resources/application.properties)과 [갱신 스크립트](scripts/refresh_code_index.py)에서 리전과 대상 리소스를 지정합니다. 아래 표는 구축 당시의 AWS 설정을 기준으로 합니다.

| 항목 | 값 |
| --- | --- |
| 리전 | 서울 (`ap-northeast-2`) |
| 지식 베이스 | `ragmcp-cart-kb` |
| S3 데이터 소스 | `ragmcp-cart-s3` |
| S3 경로 | `s3://ragmcp/cart/export-16421587014926740593/` |
| [임베딩 모델](https://docs.aws.amazon.com/bedrock/latest/userguide/titan-embedding-models.html) | `amazon.titan-embed-text-v2:0` · 1,024차원 |
| OpenSearch Serverless | 컬렉션 `ragmcp-cart` · 인덱스 `ragmcp-cart-index` |

- **Spring Boot**는 [AWS SDK 클라이언트](src/main/java/com/example/ragmcp/search/BedrockConfiguration.java)를 통해 지식 베이스에 `bedrock:Retrieve`를 요청합니다. 로컬 실행 예시에서는 `AWS_PROFILE=ragmcp`를 사용합니다.
- **갱신 스크립트**는 `--profile`로 지정한 자격 증명으로 S3 객체를 조회·업로드·삭제하고, Bedrock 데이터 소스를 조회한 뒤 동기화 작업을 시작하고 상태를 확인합니다.
- **Bedrock 지식 베이스**는 [IAM 서비스 역할](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-permissions.html)을 사용해 S3 문서를 읽고 임베딩 모델과 OpenSearch 컬렉션에 접근합니다.

</details>

<details>
<summary>코드 변경 후 색인 갱신하기</summary>

`search_code`는 **마지막으로 동기화한 코드**를 검색합니다. 로컬에서 수정한 코드를 검색하려면 S3와 Bedrock에 반영해야 합니다.

[`refresh_code_index.py`](scripts/refresh_code_index.py)를 Python 3로 실행합니다. `--dry-run`은 AWS와 MCP에 접속하지 않고 `target/code-chunks/export-…` 아래에 파일을 생성해 업로드할 경로를 보여 줍니다. 현재 기준으로 코드 2개와 메타데이터 2개가 생성됩니다.

```bash
python3 scripts/refresh_code_index.py --dry-run --maven-repo-local target/maven-repository
```

**주의** · `--apply`는 전용 S3 경로에 변경 파일을 업로드합니다. 내보내기 파일명 규칙에 맞으면서 이번 출력에 없는 청크와 메타데이터는 삭제합니다. 먼저 dry-run에 표시된 대상 경로와 스크립트의 데이터 소스 설정을 확인하세요.

S3 조회·쓰기·삭제 및 Bedrock 동기화 권한과 실행 중인 MCP 서버가 필요합니다.

```bash
python3 scripts/refresh_code_index.py --apply --profile ragmcp --maven-repo-local target/maven-repository
```

스크립트는 데이터 소스와 S3 경로가 일치하는지 확인합니다. 동기화가 끝나면 `search_code`로 각 청크를 검색해 코드 본문, 원본 경로, 줄 범위, S3 URI를 로컬 결과와 대조합니다.

실제 AWS에서는 수동으로 파일을 교체하고 동기화한 뒤 MCP 검색까지 확인했습니다. 갱신 스크립트는 로컬 `--dry-run`과 모의 환경의 `--apply`로 검증했습니다.

</details>

## MCP Tool 목록

[`search_code`](src/main/java/com/example/ragmcp/search/CodeSearchTool.java#L19-L37)는 색인된 코드를 검색하는 읽기 전용 도구입니다.

- **입력** · `query`는 필수이며 공백만 입력하거나 2,000자를 넘길 수 없습니다. `className`을 지정하면 해당 클래스만 검색합니다.
- **출력** · 각 결과에 코드, 파일 경로, 시작·종료 줄 번호, S3 주소가 포함됩니다.

<details>
<summary>검색 요청과 응답을 코드로 따라가기</summary>

[`CodeSearchTool`](src/main/java/com/example/ragmcp/search/CodeSearchTool.java)이 `search_code` 요청을 받으면 [`CodeSearchService`](src/main/java/com/example/ragmcp/search/CodeSearchService.java#L28-L47)가 Bedrock [`Retrieve` API](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_agent-runtime_Retrieve.html)를 호출합니다. 다음은 MCP `tools/call`의 `params` 예시입니다.

```json
{
  "name": "search_code",
  "arguments": {
    "query": "같은 책을 다시 담아 합산 수량이 재고를 초과하면 어떻게 되나요?",
    "className": "CartService"
  }
}
```

`query`는 필수입니다. `className`을 지정하면 해당 클래스만, 생략하면 전체 지식 베이스를 검색합니다. 서버는 클래스명을 자동으로 추론하지 않습니다.

[하이브리드 검색](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-test-config.html)은 질문 벡터와 저장된 코드 벡터의 유사도에 키워드 검색 결과를 결합합니다. 예를 들어 “재고를 넘으면”이라는 표현의 의미와 `addBook` 같은 메서드 이름을 함께 활용할 수 있습니다. [검색 서비스](src/main/java/com/example/ragmcp/search/CodeSearchService.java#L28-L60)는 최대 5개 메서드의 코드와 출처를 Codex에 전달합니다.

| Bedrock 응답 | `search_code` 필드 | `CartService.addBook` 예시 |
| --- | --- | --- |
| `content.text` | `code` | 메서드 이름, Javadoc, 구현 코드 |
| `metadata.sourcePath` | `file` | `src/main/java/com/example/ragmcp/cart/CartService.java` |
| `metadata.startLine`, `metadata.endLine` | `startLine`, `endLine` | 15–32행 |
| `location.s3Location.uri` | `source` | S3에 저장한 `CartService.addBook-18-5.txt`의 전체 URI |

위 질문에서 Codex가 확인하는 [`CartService.addBook`](src/main/java/com/example/ragmcp/cart/CartService.java#L15-L32)의 핵심 부분입니다.

```java
int currentQuantity = cartQuantityByBookId.getOrDefault(bookId, 0);
long newQuantity = (long) currentQuantity + requestedQuantity;
if (newQuantity > stock) {
    throw new ResponseStatusException(HttpStatus.CONFLICT, "재고가 부족합니다. 장바구니에 담을 수량을 줄여 주세요.");
}

cartQuantityByBookId.put(bookId, (int) newQuantity);
return (int) newQuantity;
```

</details>

## Agent 처리 흐름

1. Codex가 질문을 읽고 코드 검색이 필요하면 `search_code`를 호출합니다.
2. Spring Boot의 [CodeSearchService](src/main/java/com/example/ragmcp/search/CodeSearchService.java#L28-L47)가 Bedrock KB에서 코드와 출처를 가져옵니다.
3. Codex가 반환된 코드를 확인하고 근거와 함께 답변합니다.

## 통합 시나리오 실행 결과

> ragmcp의 search_code를 호출해 주세요. 재고가 5권이고 장바구니에 3권이 있을 때 같은 책을 3권 더 담으면 어떻게 되나요? 파일 경로와 줄 번호도 알려 주세요.

Codex는 [CartService.addBook](src/main/java/com/example/ragmcp/cart/CartService.java#L15-L32)을 근거로 `409 Conflict`가 발생하고 기존 3권이 유지된다고 답했습니다.

새 로컬 서버에서 `POST /api/cart/items`로 같은 책(`bookId=1`, 재고 5권)을 순서대로 담아 검증했습니다.

| 요청 | HTTP 응답 | 요청 후 수량 |
| --- | --- | --- |
| 3권 담기 | `200 OK` | 3권 |
| 3권 더 담기 | `409 Conflict` | 3권 유지 |
| 2권 더 담기 | `200 OK` | 5권 |

마지막 요청이 성공해 앞선 실패가 수량을 바꾸지 않았음을 확인했습니다.

## 테스트 질문 5개와 결과

Bedrock과 MCP 항목은 이전 검색 기록을, 로컬 API 항목은 직접 실행한 응답을 기준으로 정리했습니다.

| 질문 | 확인한 결과 | 확인 방법 |
| --- | --- | --- |
| 장바구니 추가 요청은 어디서 받나요? | [CartController.addBook](src/main/java/com/example/ragmcp/cart/CartController.java#L19-L23)이 `POST /api/cart/items`를 받습니다. | Bedrock Retrieve |
| 같은 책을 다시 담으면 수량을 어떻게 계산하나요? | 기존 수량에 요청 수량을 더합니다. | Codex와 MCP |
| 재고와 같은 수량까지 담을 수 있나요? | 기존 3권에 2권을 더하자 `200 OK`와 총 5권을 반환했습니다. | 로컬 API |
| 재고를 초과하면 어떤 메시지가 나오나요? | “재고가 부족합니다. 장바구니에 담을 수량을 줄여 주세요.” | Bedrock 검색과 로컬 API |
| 장바구니 쿠폰은 어떻게 적용하나요? | 검색된 코드에서 쿠폰 적용 근거를 찾을 수 없다고 답했습니다. | Codex와 MCP |

## 구현하며 배운 점

- **검색 결과와 답변 근거를 구분해야 합니다.** 쿠폰 질문에도 장바구니 코드가 검색될 수 있어, 해당 로직이 실제로 있는지 확인해야 합니다.
- **코드 수정과 색인 갱신은 별개입니다.** 예외 문구를 바꾼 뒤 S3와 Bedrock을 동기화하자 이전 문구로 검색해도 새 문구가 담긴 코드가 반환됐습니다.

## 한계점과 개선 아이디어

- 현재 검색 대상은 `cart` 패키지의 두 메서드입니다. 다른 도메인으로 넓히고 클래스명 자동 필터가 검색 정확도를 높이는지 비교할 수 있습니다.
- 서버는 검색 도구 하나를 제공하고 도구 선택은 Codex가 담당합니다. 독립적인 웹 도우미로 확장하려면 화면, 추가 도구, 요청 분류와 반복 제한, 실행 로그가 필요합니다.
