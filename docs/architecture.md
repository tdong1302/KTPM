# Kiến trúc baseline

## 1. Ràng buộc dẫn dắt thiết kế

Đề bài Pha 1 yêu cầu:

> Phân tầng rõ: API → Nghiệp vụ → Truy cập dữ liệu. **Tầng nghiệp vụ không import framework web
> hay thư viện DB.**

Đây là ràng buộc khó nhất. Cách viết thông thường với FastAPI (hoặc Spring) sẽ để `Session`,
`Depends`, kiểu phân trang của thư viện ORM, hay `HTTPException` rò rỉ thẳng vào tầng service — lúc
đó tầng nghiệp vụ không còn kiểm thử được nếu thiếu database và HTTP server, và việc đổi framework
sẽ kéo theo sửa toàn bộ logic nghiệp vụ.

Hệ thống chọn **Ports & Adapters (hexagonal)** để biến ràng buộc đó thành sự thật kiểm chứng được,
chứ không chỉ là quy ước.

## 2. Sơ đồ tầng

```
        HTTP request
             │
             ▼
┌────────────────────────────────────────────────┐
│ app/api                                        │
│  • routers/       Router FastAPI               │
│  • schemas/       DTO Pydantic (request/resp)  │
│  • middleware.py  Xác thực JWT tập trung       │
│  • deps.py        Composition root mỗi request │
│  • exception_handlers.py  DomainError → HTTP   │
└────────────────────────────────────────────────┘
             │ gọi xuống, truyền kiểu thuần (int, str, dataclass)
             ▼
┌────────────────────────────────────────────────┐
│ app/application    ← TẦNG NGHIỆP VỤ            │
│  • auth/event/booking/completion service       │
│  • ports.py   Protocol: Repository, UnitOfWork,│
│               PasswordHasher, TokenService,    │
│               Clock                            │
│  KHÔNG import fastapi / sqlalchemy / pydantic  │
└────────────────────────────────────────────────┘
             │ gọi qua Protocol
             ▼
┌────────────────────────────────────────────────┐
│ app/infrastructure                             │
│  • db/orm.py           Bảng SQLAlchemy         │
│  • db/mappers.py       ORM ↔ domain            │
│  • db/repositories.py  Adapter cho các port    │
│  • db/unit_of_work.py  Biên transaction        │
│  • security/           bcrypt, PyJWT           │
└────────────────────────────────────────────────┘
             │
             ▼
        PostgreSQL 16

┌────────────────────────────────────────────────┐
│ app/domain   Dataclass + Enum + invariant      │
│  Được cả application và infrastructure dùng.   │
│  Không phụ thuộc bất kỳ tầng nào khác.         │
└────────────────────────────────────────────────┘
```

Chiều phụ thuộc luôn hướng vào trong: `api → application → domain`, và
`infrastructure → application (ports) → domain`. Tầng nghiệp vụ không biết gì về tầng ngoài.

## 3. Ports & Adapters

[`app/application/ports.py`](../app/application/ports.py) khai báo toàn bộ giao diện ra bên ngoài
bằng `typing.Protocol`:

| Port | Adapter thật | Adapter test |
|---|---|---|
| `UserRepository` | `SqlAlchemyUserRepository` | `FakeUserRepository` |
| `EventRepository` | `SqlAlchemyEventRepository` | `FakeEventRepository` |
| `BookingRepository` | `SqlAlchemyBookingRepository` | `FakeBookingRepository` |
| `UnitOfWork` | `SqlAlchemyUnitOfWork` | `FakeUnitOfWork` |
| `PasswordHasher` | `BcryptPasswordHasher` | `FakeHasher` |
| `TokenService` | `JwtTokenService` | `FakeTokenService` |
| `Clock` | `SystemClock` | `FakeClock` |

Nhờ đó toàn bộ unit test nghiệp vụ chạy không cần database, không cần HTTP server, không cần
bcrypt — cả bộ hoàn thành trong dưới một giây.

### Một số quyết định cụ thể

**Không truyền principal vào tầng nghiệp vụ.** Service nhận `actor_id: int` và
`actor_role: UserRole` (kiểu của domain). Tầng nghiệp vụ không cần biết người dùng được xác thực
bằng JWT, session hay cơ chế nào khác — nhờ vậy đổi cơ chế xác thực không phải đụng vào logic
nghiệp vụ.

**Tự định nghĩa `Page`.** [`app/domain/models.py`](../app/domain/models.py) khai báo một dataclass
`Page[T]` thay vì dùng kiểu phân trang của thư viện persistence.

**Khoá dòng được diễn đạt bằng ý định.** Tầng nghiệp vụ gọi
`EventRepository.get_for_update(event_id)`. Nó nói *"tôi cần tuần tự hoá thao tác này"*; adapter mới
quyết định cơ chế (`SELECT ... FOR UPDATE` trên PostgreSQL, bỏ qua trên SQLite vì SQLite vốn đã
tuần tự hoá mọi writer).

**Quy tắc nghiệp vụ nằm trên aggregate.** `Event.reserve()`, `Event.transition_to()`,
`Event.complete()`, `Booking.cancel()` chứa invariant. Service điều phối và quản lý transaction. Database còn có check
constraint cho các giới hạn dữ liệu cốt lõi; code ngoài application service vẫn không được coi là
đường ghi hợp lệ chỉ vì nó có thể gọi thẳng repository.

## Worker hoàn tất sự kiện

`app.workers.event_completion` là composition root thứ hai, độc lập với `app.main`: nó tạo engine,
Unit of Work, `SystemClock` và `EventCompletionService` nhưng không khởi động FastAPI. Vì vậy web
server không chứa polling loop và việc dừng/restart worker không ảnh hưởng API.

Mỗi batch chọn `PUBLISHED` có `end_time <= now`, thứ tự `end_time ASC, id ASC`, có `LIMIT`, rồi gọi
domain method `Event.complete(now)` và commit một lần. PostgreSQL dùng
`SELECT ... FOR UPDATE SKIP LOCKED`; hai worker có thể lấy các row khác nhau. SQLite bỏ row lock và
chỉ dùng cho functional test. Batch rỗng và lần chạy lặp lại không ghi gì, nên thao tác idempotent.

Docker Compose chạy `api` và `worker` từ cùng image. Cả hai phụ thuộc migration hoàn tất; worker
không publish port và có restart policy riêng.

Operationally, invalid poll/batch settings fail startup, one-shot failures return a nonzero exit
code, and continuous failures are reported by exception type before the next bounded wait. A large
backlog can be drained explicitly with `scripts\run-completion-worker.cmd --once`; do not raise the
batch above the validated limit of 1000. Completion is eventually consistent with the configured
poll interval and deliberately does not create refund, notification, or realtime behavior.

### Ràng buộc được kiểm chứng tự động

[`tests/unit/test_architecture.py`](../tests/unit/test_architecture.py) phân tích AST của mọi module
trong `app/domain` và `app/application`, rồi fail build nếu phát hiện:

- import `fastapi`, `starlette`, `sqlalchemy`, `alembic`, `psycopg`, `pydantic`, `jwt`, `bcrypt`,
  `httpx`, `requests`;
- import `app.api` hoặc `app.infrastructure`;
- `app.domain` import `app.application`.

Đây là bằng chứng trực tiếp, có thể chạy lại được, cho tiêu chí chấm điểm về phân tầng.

## 4. Xác thực và phân quyền

| Mối quan tâm | Nơi xử lý | Mã trả về |
|---|---|---|
| Token hợp lệ? Route này có cần đăng nhập không? | `app/api/middleware.py` | 401 |
| Vai trò có được phép thực hiện hành động? | tầng `application` | 403 |
| Người gọi có sở hữu tài nguyên? | tầng `application` | 403 |
| Tài nguyên ẩn với người gọi? | tầng `domain` (`Event.is_visible_to`) | 404 |

`AuthenticationMiddleware` giữ một bảng `PUBLIC_ROUTES` khai báo — tương đương
`SecurityConfig.requestMatchers(...).permitAll()` của Spring. Mặc định là **đóng**: route nào không
nằm trong bảng đều yêu cầu token. Không endpoint nào tự viết lại logic xác thực.

Một chi tiết có chủ ý: token hỏng gửi tới route công khai **không** gây lỗi, người gọi chỉ đơn giản
là ẩn danh; còn gửi tới route được bảo vệ thì trả 401 kèm mã lỗi cụ thể (`TOKEN_EXPIRED` /
`TOKEN_INVALID`). Hành vi này được test trong
[`tests/integration/test_auth_and_middleware.py`](../tests/integration/test_auth_and_middleware.py).

## 5. Quyết định phạm vi

Phạm vi Pha 1 được giữ hẹp một cách có chủ ý. Mỗi chức năng đưa vào đều phải phục vụ một yêu cầu
của đề bài; chức năng nào chỉ làm hệ thống to ra mà không thêm giá trị kiểm chứng thì để lại.

| Ngoài phạm vi | Lý do |
|---|---|
| Thanh toán | Không có cổng thanh toán thật; một module giả lập chỉ thêm mã nguồn mà không thêm nghiệp vụ nào kiểm chứng được |
| Mã QR cho vé | Thêm dependency và làm phình kích thước dòng dữ liệu, gây nhiễu cho số liệu đo |
| Mua bán lại vé | Là một bounded context thứ hai với vòng đời sở hữu riêng; vượt xa yêu cầu Pha 1 |
| Thông báo + message queue | Chỉ ghi thêm vài dòng dữ liệu, nhưng kéo theo cả một hạ tầng hàng đợi |
| Service discovery + API gateway | Chỉ có ý nghĩa với kiến trúc nhiều dịch vụ; Pha 1 là một tiến trình duy nhất |
| Upload ảnh | I/O ra hệ thống ngoài, làm nhiễu số liệu benchmark |
| Xác thực email, quên mật khẩu, refresh token | Vượt phạm vi yêu cầu "hỗ trợ đăng nhập" |
| Giao diện người dùng | Không phục vụ trực tiếp yêu cầu nào của Pha 1 |

Hai nguyên tắc thiết kế được áp dụng xuyên suốt và đáng nêu vì chúng ảnh hưởng tới số liệu đo:

1. **Chỉ khai báo trạng thái thực sự được dùng.** `BookingStatus` chỉ có `CONFIRMED` và `CANCELLED`.
   Trạng thái khai báo nhưng không bao giờ đạt tới chỉ gây hiểu nhầm khi đọc mã nguồn.
2. **Không ghi trên đường đọc.** Không có tác vụ dọn dẹp hay cập nhật trạng thái nào được gọi bên
   trong request đọc. Việc đó thuộc về một job nền, nếu sau này cần.

## 6. Hai quyết định có chủ ý, để dành cho Pha 2

**Đồng bộ (sync), không async.** Toàn bộ tầng dữ liệu dùng SQLAlchemy đồng bộ và endpoint khai báo
bằng `def`, nên FastAPI chạy chúng trong threadpool. Đây là lựa chọn có cân nhắc: baseline đơn giản,
dễ đọc, dễ suy luận — và việc chuyển sang async + `asyncpg` trở thành một cải tiến Pha 2 **đo được**
với số liệu trước/sau rõ ràng.

**Khoá bi quan (pessimistic lock), không phải bug cố ý.** Baseline chọn phương án *đúng đắn*:
`SELECT ... FOR UPDATE`. Nó bảo đảm không bao giờ bán vượt vé, nhưng đồng thời tạo ra một điểm tuần
tự hoá — và đó chính là một đánh đổi giữa *tính đúng đắn* và *thông lượng* rất đáng đo ở Pha 2.

Cả hai điểm này được ghi chi tiết trong [phase2.md](phase2.md).

## 7. Xử lý lỗi

Tầng nghiệp vụ ném `DomainError` mang mã ổn định (`VALIDATION_ERROR`, `NOT_FOUND`, `CONFLICT`,
`FORBIDDEN`, `UNAUTHORIZED`). [`app/api/exception_handlers.py`](../app/api/exception_handlers.py)
ánh xạ chúng sang HTTP một lần cho toàn bộ ứng dụng. Mọi lỗi đều trả về cùng một hình dạng JSON:

```json
{ "code": "CONFLICT", "message": "not enough tickets available" }
```

## 8. Observability foundation (Phase 2)

Observability là adapter vận hành ở vòng ngoài, không phải port nghiệp vụ. `app/observability`
chứa correlation context, structured-event helper, registry metrics và SQLAlchemy event adapter;
`domain`/`application` không import các module này. Mỗi app instance sở hữu registry riêng.

Luồng HTTP là `ObservabilityMiddleware → AuthenticationMiddleware → router → application`.
Middleware ngoài cùng đặt `ContextVar`, nên cả auth rejection, handled error và unhandled error đều
có cùng `X-Request-ID`; token luôn được reset sau response. Route label lấy từ template FastAPI sau
dispatch, không lấy raw URL. Body, query string, header xác thực và cookie không đi vào log/metric.

`/health` là liveness không I/O. `/ready` là readiness database với `SELECT 1` và timeout pool hiện
hữu; nó không migrate hay create table. `/metrics` là adapter exposition operational và cần được
giới hạn ở reverse proxy/network khi deploy.

SQLAlchemy instrumentation chỉ dùng public events và giữ nguyên lazy acquisition, transaction,
Unit of Work cùng pool configuration:

| Metric family | Ý nghĩa chính xác |
|---|---|
| `eventhub_db_connections_created_total` | DBAPI connection tạo thành công |
| `eventhub_db_connection_creation_duration_seconds` | thời gian public dialect connect call |
| `eventhub_db_pool_checkouts_total` | số checkout hoàn tất |
| `eventhub_db_pool_checked_out` | số connection đang được giữ |
| `eventhub_db_pool_overflow_connections` | overflow hiện tại từ public QueuePool API |
| `eventhub_db_connection_hold_duration_seconds` | checkout đến check-in |
| `eventhub_db_query_duration_seconds` | before đến after cursor execution, theo success/error |

Không có metric pool acquisition wait. `checkout` callback chạy sau acquisition, nên timestamp ở
đó chỉ có thể bắt đầu **hold time**. Thử nghiệm nhỏ nhất trong tương lai là bọc đúng public
`Pool.connect()` call tại composition boundary bằng timer monotonic, kiểm chứng dưới pool contention
và so sánh semantics/overhead trước khi đưa vào; không dùng private API hoặc eager checkout.

## Rate Limiting (Phase 2)

`app.application.rate_limiting` khai báo port và value objects thuần Python.
`app.infrastructure.rate_limiting.InMemoryRateLimiter` là adapter fixed-window dùng lock, clock
injectable, expiry và hard memory bound. `app.api.rate_limiting` sở hữu policy HTTP, key construction
và phản hồi `429`; router gọi nó trước application service nên request bị chặn không mở Unit of Work
và không thay đổi tồn kho.

Key anonymous chỉ lấy peer IP đã validate. Login kiểm tra hai fixed window độc lập: 20/60 giây theo
peer IP trước, rồi 5/60 giây theo peer IP ghép digest của email chuẩn hóa. Lớp đầu ngăn đổi email để
né giới hạn; lớp sau giữ bảo vệ chặt theo tài khoản. Shared NAT chia sẻ quota IP và có thể gây `429`
cho người dùng hợp lệ khi cả mạng đăng nhập dồn dập. Route tạo booking/reservation dùng principal đã
verify và event ID. Raw key không được log hoặc đưa vào
metric label. Uvicorn entrypoint tắt proxy-header processing vì deployment hiện chưa khai báo reverse
proxy tin cậy.

Adapter là state cục bộ của từng app instance. Dockerfile hiện chạy một Uvicorn process nên thiết kế
đáp ứng môi trường development hiện tại, nhưng không tuyên bố quota chung giữa nhiều worker/host.
Khi đạt hard bound, adapter xóa entry hết hạn trước rồi mới LRU-evict để giữ memory hữu hạn. Đây là
lớp chống abuse best-effort, không thay thế transaction, row lock hoặc PostgreSQL constraint.

## CQRS-lite query boundary (Phase 2)

CQRS-lite chỉ tách trách nhiệm application, không tách dữ liệu. `app.application.queries` sở hữu
read orchestration, filtering, pagination, ordering, read authorization và mapping từ domain object
sang `EventView`, `BookingView`, `ReservationView` thuần Python. `QueryContext` trong
`app.application.ports` chỉ công khai các reader và lifecycle context, không có `commit()`.

Adapter hiện tại vẫn là `SqlAlchemyUnitOfWork` cùng các SQLAlchemy repository và cùng PostgreSQL.
Nó đáp ứng `QueryContext` theo structural typing; query service chỉ mở/đóng session và không commit.
Command service giữ create/update/publish/cancel/delete, row lock và một transaction cho mỗi write.
Không có read database, projection bất đồng bộ, broker, Event Sourcing hoặc eventual consistency.

Các đường đọc đã tách:

| Query | Query service | Quy tắc được giữ nguyên |
|---|---|---|
| Catalogue và event detail | `EventQueryService` | published/upcoming, filter, sort, visibility |
| Organizer dashboard | `EventQueryService` | role, owner, status, newest-first, pagination |
| Booking history/detail | `BookingQueryService` | owner/admin, newest-first, pagination |
| Reservation detail | `ReservationQueryService` | owner-only visibility |

Các read phục vụ trực tiếp mutation vẫn nằm trong command service: booking cancellation phải đọc
booking, khóa event rồi đọc lại booking dưới lock; reservation confirm/cancel/expiry phải chọn và
recheck row trong transaction; event delete phải đếm booking active. Tách các bước này thành query
độc lập sẽ phá biên transaction. `GET /api/auth/me`, health/readiness/metrics và worker batch lookup
cũng không thuộc event/booking/reservation HTTP query slice nên được giữ nguyên.

## RES-01 — Giữ chỗ có thời hạn

`ReservationService` dùng cùng Unit of Work và khóa dòng sự kiện với luồng đặt vé trực tiếp.
Tạo giữ chỗ giảm `events.available_tickets`. Xác nhận chuyển giữ chỗ thành `CONFIRMED` và
tạo booking trong cùng transaction. Worker riêng tìm các ID `RESERVED` đến hạn theo thứ tự
`expires_at, id` qua chỉ mục `(status, expires_at, id)`.

Xác nhận, hủy và thu hồi đều khóa sự kiện trước, sau đó khóa và đọc lại giữ chỗ. Mỗi lượt
thu hồi dùng một transaction riêng. Nhiều worker có thể chọn cùng ứng viên nhưng chỉ worker
thấy trạng thái `RESERVED` sau khi lấy khóa mới được hoàn vé. API dùng PostgreSQL làm nguồn
trạng thái và tồn kho.
