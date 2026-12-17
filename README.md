# RAGMCP

## 프로젝트 소개

RAGMCP는 기능에 관한 질문에 답하는 코드 검색 도우미입니다. Agent가 MCP로 관련 Java 메서드를 검색하고 코드를 근거로 답합니다.

> 재고가 5권이고 이미 3권을 담았습니다. 같은 책을 3권 더 담으면 어떻게 되나요?
>
> 합계가 6권이라 `409 Conflict`로 거절되고 기존 3권은 그대로 남습니다. [CartService.java 24–31행](src/main/java/com/example/ragmcp/cart/CartService.java#L24-L31)에서 재고를 검사한 뒤에만 수량을 저장합니다.

### 아키텍처

![RAGMCP 아키텍처. 주황색은 코드 등록, 파란색은 검색 요청, 보라색은 OpenSearch에서의 코드 검색, 청록색은 검색 결과와 답변 전달을 나타냅니다.](docs/diagrams/architecture.png)

## RAG 구현 방식

### 1. 코드 등록

1. 동기화가 시작되면 **Bedrock KB**가 S3에서 메서드 단위로 나눈 Java 코드와 메타데이터를 읽습니다.
2. KB가 Amazon Titan에 코드 임베딩을 요청합니다.
3. KB가 Titan에서 받은 벡터와 코드 원문, 메타데이터를 OpenSearch Serverless에 보냅니다.

### 2. 질문 검색 (Retrieve)

1. Spring Boot가 `Retrieve`로 질문을 보내면 **Bedrock KB**가 Titan에 질문 임베딩을 요청합니다.
2. KB가 질문 벡터와 키워드로 OpenSearch에 하이브리드 검색을 요청합니다.
3. KB가 관련 코드와 출처를 최대 5건까지 Spring Boot에 반환합니다. **Agent**는 MCP로 받은 근거를 바탕으로 답하고, 근거가 부족하면 그 점을 알립니다.

### OpenSearch Serverless의 역할

OpenSearch Serverless는 메서드별로 코드 원문, 임베딩 벡터, 클래스명, 파일 경로, 줄 번호를 저장합니다.

“장바구니에 재고보다 많이 담으면 어떻게 되나요?”라고 물으면 **하이브리드 검색**으로 두 가지 단서를 함께 활용합니다.

- **벡터 검색** · 질문과 코드의 임베딩 벡터를 비교해 표현이 달라도 의미가 비슷한 코드를 찾습니다. 예를 들어 [CartService.addBook](src/main/java/com/example/ragmcp/cart/CartService.java#L15-L32)의 주석에는 “합산 수량이 재고를 초과하면”이라고 적혀 있습니다.
- **키워드 검색** · 코드와 주석에서 `재고`, `장바구니`처럼 질문에 나온 단어를 찾습니다.

두 검색 결과를 결합해 관련도가 높은 순으로 최대 5건을 반환합니다. [CodeSearchService](src/main/java/com/example/ragmcp/search/CodeSearchService.java#L28-L42)에 `className`을 전달하면 해당 클래스만 검색합니다.

## Agent 처리 흐름

### AgentService 설계

현재는 외부 Agent가 도구를 선택하고 답변을 생성합니다. 아래는 이 과정을 Spring Boot의 `AgentService`에서 직접 관리하기 위한 설계입니다.

```bash
curl
  ↓ POST /api/agent/ask (예시)
AgentController
  ↓
AgentService ←→ LLM
  ├── 질문 분석
  ├── 도구 선택
  ├── MCP 도구 호출
  ├── 결과 검토 및 재검색 판단
  └── 최종 답변 생성
        ↕
    MCP Client
        ↕
    MCP Server (search_code)
        ↕
    Bedrock KB
```

| 단계 | AgentService의 역할 |
| --- | --- |
| 1. 요청 분석 | 사용자 질문을 LLM에 전달해 요청 유형을 분류합니다. |
| 2. 도구 선택 및 호출 | 요청에 맞는 MCP 도구를 선택하고 필요한 인자를 채워 호출합니다. |
| 3. 결과 확인 | 답변 근거가 충분한지 판단하고, 부족하면 검색 조건을 바꿔 다시 검색합니다. |
| 4. 반복 제한 | 최대 호출 횟수를 정하고 같은 도구를 같은 인자로 반복 호출하지 않도록 합니다. |
| 5. 최종 답변 | 검색 근거와 사용한 도구를 함께 제시합니다. 검색에 실패하면 이유를 설명합니다. |

### 현재 동작

![Agent가 사용자 질문을 받아 MCP 서버의 search_code를 호출하고, Bedrock KB에서 찾은 코드와 출처를 바탕으로 답변하는 흐름](docs/diagrams/agent-flow.png)

1. **도구 선택** · 사용자가 “재고를 초과하면 기존 수량도 바뀌나요?”라고 물으면 Agent는 수량을 저장하는 시점을 확인하기 위해 MCP에 등록된 `search_code`를 선택합니다.
2. **검색 요청** · Agent는 질문을 `query`에 담아 도구를 호출합니다. 특정 클래스만 검색하려면 `className`에 `CartService` 같은 클래스명을 함께 지정합니다.
3. **결과 반환** · Spring Boot의 [CodeSearchTool](src/main/java/com/example/ragmcp/search/CodeSearchTool.java#L19-L37)이 입력을 검증하고 [CodeSearchService](src/main/java/com/example/ragmcp/search/CodeSearchService.java#L28-L60)가 Bedrock KB를 검색합니다. MCP 서버는 검색 결과를 최대 5건까지 파일 경로와 줄 번호를 포함해 Agent에 돌려줍니다.
4. **근거 확인과 답변** · Agent는 [CartService.java 24–31행](src/main/java/com/example/ragmcp/cart/CartService.java#L24-L31)을 근거로 “재고를 초과하면 수량을 저장하는 `put` 호출 전에 예외가 발생해 기존 수량이 유지됩니다”라고 답합니다. 코드로 확인할 수 없는 내용은 근거가 부족하다고 알립니다.


## 사용 기술

- **서버** · Java 21, Spring Boot, Spring AI MCP, Maven
- **코드 분석과 검색** · JavaParser, Amazon S3, Bedrock Knowledge Bases, Titan Text Embeddings V2, OpenSearch Serverless
- **질문과 답변** · 외부 Agent가 MCP 클라이언트로서 도구를 선택하고 답변을 생성합니다.

## 실행 방법과 환경 변수

Java 21, Maven, AWS CLI v2, MCP를 지원하는 Agent가 필요합니다. `AWS_PROFILE`에 색인이 완료된 Bedrock 지식 베이스에 `bedrock:Retrieve` 권한이 있는 AWS 프로필을 지정합니다. 리전과 지식 베이스 ID는 [application.properties](src/main/resources/application.properties)에서 설정합니다.

프로젝트 루트에서 서버를 실행합니다.

```bash
aws login --profile ragmcp --region ap-northeast-2
AWS_PROFILE=ragmcp mvn -Dmaven.repo.local=target/maven-repository spring-boot:run
```

Agent의 MCP 설정에 서버 이름을 `ragmcp`, 연결 방식을 Streamable HTTP, 주소를 `http://127.0.0.1:8080/mcp`로 등록합니다. 연결한 뒤 Agent 대화창에서 아래와 같이 질문합니다.

```text
curl -sS http://127.0.0.1:8081/api/agent/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"재고가 5권인 책을 장바구니에 3권 담아 뒀어요. 같은 책을 3권 더 담으면 몇 권이 남나요? HTTP 상태 코드와 근거도 알려 주세요."}'
```

## 웹 화면 설명

현재 전용 웹 화면은 없습니다. Agent 대화창에서 질문하고, 답변에 표시된 파일 경로와 줄 번호로 원본 코드를 확인합니다.

## API 목록

| 요청 | 입력 | 동작 |
| --- | --- | --- |
| [`POST /api/cart/items`](src/main/java/com/example/ragmcp/cart/CartController.java#L19-L29) | `bookId`, `quantity` | 책을 담고 합산 수량을 반환합니다. |
| [`GET /api/code/search`](src/main/java/com/example/ragmcp/search/CodeSearchController.java#L22-L30) | `query`, 선택값 `className` | 관련 코드와 출처를 검색합니다. |
| `POST /mcp` | MCP 메시지 | Agent가 도구 목록을 조회하거나 `search_code`를 호출합니다. |

## 데이터 구조

- **장바구니** · [CartService](src/main/java/com/example/ragmcp/cart/CartService.java#L12-L13)가 책 ID별 재고와 장바구니 수량을 각각 별도의 `Map`에 저장합니다. 서버를 재시작하면 장바구니가 비워집니다.
- **검색 문서** · 메서드 본문은 `.txt`로, 도메인·클래스명·메서드명·파일 경로·줄 범위는 `.txt.metadata.json`으로 저장합니다.


## MCP Tool 목록

[`search_code`](src/main/java/com/example/ragmcp/search/CodeSearchTool.java#L19-L37)는 색인된 코드를 검색하는 읽기 전용 도구입니다.

- **입력** · `query`는 필수이며 공백만 입력하거나 2,000자를 넘길 수 없습니다. `className`을 지정하면 해당 클래스만 검색합니다.
- **출력** · 각 결과에 코드, 파일 경로, 시작·종료 줄 번호, S3 주소가 포함됩니다.


## 통합 시나리오 실행 결과

**사용자 질문**

> 재고가 5권인 책을 장바구니에 3권 담아 뒀어요. 같은 책을 3권 더 담으면 장바구니에 몇 권이 남나요? 어떤 코드에서 확인할 수 있나요?

**답변 예시**

> **기존 3권이 그대로 남습니다.** 합계가 6권으로 재고 5권을 넘으면 요청이 `409 Conflict`로 거절됩니다. [CartService.java 24–31행](src/main/java/com/example/ragmcp/cart/CartService.java#L24-L31)을 보면 새 수량을 저장하기 전에 예외를 던집니다.

**로컬 API 실행 결과**

새 서버에서 `POST /api/cart/items`로 같은 책(`bookId=1`, 재고 5권)을 순서대로 담아 확인했습니다.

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
| 같은 책을 다시 담으면 수량을 어떻게 계산하나요? | 기존 수량에 요청 수량을 더합니다. | Agent와 MCP |
| 재고와 같은 수량까지 담을 수 있나요? | 기존 3권에 2권을 더하자 `200 OK`와 총 5권을 반환했습니다. | 로컬 API |
| 재고를 초과하면 어떤 메시지가 나오나요? | “재고가 부족합니다. 장바구니에 담을 수량을 줄여 주세요.” | Bedrock 검색과 로컬 API |
| 장바구니 쿠폰은 어떻게 적용하나요? | 검색된 코드에서 쿠폰 적용 근거를 찾을 수 없다고 답했습니다. | Agent와 MCP |

## 한계점과 개선 아이디어

- 메서드 등록 자동화 현재는 코드 변경 시 수동으로 청크를 생성하고 S3와 Bedrock KB를 동기화해야 합니다. 향후 GitHub Actions를 연동하여 코드가 Push되면 추가·수정·삭제된 메서드를 자동으로 감지하고, S3와 Bedrock KB에 반영해 검색 결과의 최신성을 유지할 계획입니다.
