# Đặc tả API

Base URL mặc định: `http://localhost:8000`
Swagger UI: `/docs` · ReDoc: `/redoc` · OpenAPI JSON: `/openapi.json`

Mọi request/response đều dùng JSON.

Mọi response trả header `X-Request-ID`. Client có thể gửi một ID dài tối đa 64 ký tự thuộc tập
`A-Z a-z 0-9 . _ : -`; server giữ ID hợp lệ và thay ID thiếu, quá dài hoặc chứa ký tự điều khiển.
Giữ giá trị này khi báo lỗi để đối chiếu với trường `correlation_id` trong log.

## Rate limiting

Các policy fixed-window dưới đây là lớp chống lạm dụng tại API; PostgreSQL, Unit of Work, row lock
và constraint vẫn là nguồn quyết định cuối cùng cho tồn kho.

| Route | Policy mặc định | Key trong một API process |
|---|---:|---|
| `POST /api/auth/register` | 3 request / 300 giây | peer IP đã validate |
| `POST /api/auth/login` | 5 request / 60 giây | peer IP + SHA-256 của email đã trim/casefold |
| `POST /api/auth/login` | 20 request / 60 giây | peer IP, độc lập với email |
| `GET /api/events` | 60 request / 60 giây | peer IP đã validate |
| `POST /api/bookings` | 6 request / 60 giây | user ID từ JWT đã verify + event ID |
| `POST /api/reservations` | 6 request / 60 giây | user ID từ JWT đã verify + event ID |

Vượt giới hạn trả `429`, body `{"code":"HTTP_429","message":"rate limit exceeded"}` và header
`Retry-After` là số giây nguyên dương. `/health`, `/ready`, `/metrics`, `/app/`, các action khác của
booking/reservation và worker không bị giới hạn bởi các policy này.

Ứng dụng chỉ dùng địa chỉ peer trong ASGI scope. Các entrypoint Uvicorn của repository tắt proxy
header; `X-Forwarded-For`, `Forwarded` và header tương tự do client gửi không thay đổi key. Khi triển
khai sau reverse proxy tin cậy, phải cấu hình trust boundary tại server/proxy một cách rõ ràng trước
khi bật xử lý forwarded header.

State có expiry và hard bound `RATE_LIMIT_MAX_ENTRIES`, nhưng nằm riêng trong từng process. Cấu hình
hiện tại chỉ chạy một API worker; nhiều worker sẽ có quota độc lập và cần adapter phân tán trong một
task khác nếu muốn bảo đảm toàn deployment. Email, IP, user ID, event ID và rate-limit key không đi
vào log hoặc metric label; metric chỉ dùng `policy` và `outcome` hữu hạn.

Hai policy login được kiểm tra theo thứ tự IP trước, rồi IP+email. Vì vậy đổi email không vượt được
ngưỡng tổng theo IP; đồng thời một tài khoản cụ thể vẫn có ngưỡng chặt hơn. Đánh đổi là tối đa 20
lần thử đăng nhập/phút được chia sẻ bởi mọi người dùng sau cùng một NAT/proxy, nên một mạng dùng
chung có thể tạm thời nhận `429` dù từng tài khoản chưa vượt 5 lần.

## Xác thực

Gọi `POST /api/auth/login` để lấy `access_token`, rồi gửi kèm mọi request được bảo vệ:

```
Authorization: Bearer <access_token>
```

Trong Swagger UI, bấm **Authorize** rồi dán token.

## Hình dạng lỗi

Mọi lỗi đều trả về cùng cấu trúc:

```json
{ "code": "CONFLICT", "message": "not enough tickets available" }
```

| HTTP | `code` | Khi nào |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Vi phạm quy tắc nghiệp vụ (ví dụ thời gian bắt đầu ở quá khứ) |
| 401 | `UNAUTHENTICATED` | Route được bảo vệ nhưng không có token |
| 401 | `TOKEN_INVALID` / `TOKEN_EXPIRED` | Token sai chữ ký hoặc hết hạn |
| 401 | `INVALID_CREDENTIALS` | Sai email hoặc mật khẩu |
| 403 | `FORBIDDEN` | Đã đăng nhập nhưng không đủ quyền |
| 404 | `NOT_FOUND` | Không tồn tại, hoặc bị ẩn với người gọi |
| 409 | `CONFLICT` | Xung đột trạng thái (hết vé, đã huỷ, chuyển trạng thái không hợp lệ) |
| 422 | `REQUEST_VALIDATION_ERROR` | Payload sai kiểu/thiếu trường |

## Phân trang

Endpoint danh sách trả về:

```json
{ "items": [ ... ], "total": 42, "page": 1, "size": 20, "total_pages": 3 }
```

---

## Health

### `GET /health` — công khai

```json
{ "status": "UP", "service": "eventhub-ktpm" }
```

Endpoint này chỉ là liveness, không truy cập database.

### `GET /ready` — công khai về mặt ứng dụng, operational

Chạy `SELECT 1` bằng PostgreSQL engine hiện hữu. Trả `200` khi sẵn sàng:

```json
{ "status": "READY", "service": "eventhub-ktpm" }
```

Nếu không kết nối được database, trả `503` với `status = "NOT_READY"`; response không chứa host,
URL, credentials, schema hay exception text. Timeout kết nối được chặn bởi `DB_POOL_TIMEOUT` hiện
hữu. `/health` vẫn có thể trả `200` khi `/ready` trả `503`.

### `GET /metrics` — công khai về mặt ứng dụng, operational

Trả Prometheus text format. Endpoint không xuất secret hoặc business identifier. Production cần
giới hạn bằng network/reverse proxy và chỉ cho hệ thống monitoring truy cập; frontend không liên
kết tới endpoint này.

Việc thêm `/ready` và `/metrics` làm OpenAPI tăng từ 16 operation nghiệp vụ lên 18 operation tổng.

---

## Auth

### `POST /api/auth/register` — công khai → `201`

```json
{
  "email": "alice@example.com",
  "password": "password123",
  "full_name": "Alice Nguyen",
  "role": "USER"
}
```

`role` nhận `USER` hoặc `ORGANIZER`. `ADMIN` không được phép tự đăng ký (trả `422`).
`password` tối thiểu 8 ký tự. Email được chuẩn hoá về chữ thường.

Trả về `UserResponse` (không bao giờ chứa mật khẩu hay hash).

**Lỗi:** `409` email đã tồn tại · `422` payload không hợp lệ

### `POST /api/auth/login` — công khai → `200`

```json
{ "email": "alice@example.com", "password": "password123" }
```

```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "expires_in": 86400,
  "user": { "id": 1, "email": "alice@example.com", "full_name": "Alice Nguyen",
            "role": "USER", "created_at": "2026-09-20T10:00:00Z" }
}
```

**Lỗi:** `401 INVALID_CREDENTIALS` — cố ý trả cùng một lỗi cho email không tồn tại và mật khẩu sai,
để không lộ danh sách email đã đăng ký.

### `GET /api/auth/me` — 🔒 **cần xác thực** → `200`

Trả về `UserResponse` của tài khoản đang đăng nhập.

---

## Events

### `GET /api/events` — công khai → `200`

Chỉ trả về sự kiện **đã phát hành và chưa kết thúc**.

| Query param | Mặc định | Ghi chú |
|---|---|---|
| `q` | – | Tìm trong tiêu đề và mô tả |
| `city` | – | Khớp chính xác, không phân biệt hoa thường |
| `category` | – | Khớp chính xác, không phân biệt hoa thường |
| `page` | `1` | ≥ 1 |
| `size` | `20` | 1–100 |
| `sort_by` | `start_time` | `start_time` \| `price` \| `created_at` |
| `sort_dir` | `asc` | `asc` \| `desc` |

`sort_by` ngoài danh sách cho phép sẽ bị từ chối ở `422` — tên cột không bao giờ đi thẳng xuống
tầng dữ liệu.

### `GET /api/events/mine` — 🔒 **ORGANIZER** → `200`

Trả về toàn bộ sự kiện thuộc tài khoản organizer trong token, gồm `DRAFT`, `PUBLISHED`,
`CANCELLED` và `COMPLETED`. Organizer ID luôn được lấy từ JWT đã xác thực; endpoint không nhận owner
ID từ client.

| Query param | Mặc định | Ghi chú |
|---|---|---|
| `page` | `1` | ≥ 1 |
| `size` | `20` | 1–100 |
| `status` | – | Tuỳ chọn: `DRAFT` \| `PUBLISHED` \| `CANCELLED` \| `COMPLETED` |

Kết quả dùng envelope phân trang chuẩn và được sắp xếp theo `created_at` mới nhất trước, với ID làm
điểm phân định ổn định. `ADMIN` giữ chính sách tổ chức hiện có nhưng cũng chỉ nhận sự kiện mang ID
của chính tài khoản admin; `USER` trả `403`, không có token trả `401`.

### `GET /api/events/{id}` — công khai → `200`

Sự kiện `DRAFT` hoặc `CANCELLED` chỉ hiển thị với chủ sở hữu và `ADMIN`; với người khác trả `404`
(chứ không phải `403`) để không tiết lộ sự tồn tại của nó.

### `POST /api/events` — 🔒 **cần xác thực**, ORGANIZER/ADMIN → `201`

```json
{
  "title": "Rock Night",
  "description": "An evening of live rock music",
  "category": "music",
  "city": "Hanoi",
  "location": "Main Hall",
  "start_time": "2026-12-01T19:00:00Z",
  "end_time": "2026-12-01T22:00:00Z",
  "total_tickets": 100,
  "price": "49.99"
}
```

Sự kiện luôn được tạo ở trạng thái `DRAFT` với `available_tickets = total_tickets`.

**Lỗi:** `403` vai trò `USER` · `400` `start_time` trong quá khứ hoặc `start_time >= end_time` ·
`422` `total_tickets <= 0`, giá âm, trường bắt buộc rỗng

### `PATCH /api/events/{id}` — 🔒 chủ sở hữu/ADMIN, chỉ `DRAFT` → `200`

Cập nhật một phần sự kiện. Chỉ gửi những trường cần đổi:

```json
{
  "title": "Rock Night — Main Stage",
  "location": "Grand Hall",
  "total_tickets": 150
}
```

Các trường được phép: `title`, `description`, `category`, `city`, `location`, `start_time`,
`end_time`, `total_tickets`, `price`. Payload rỗng, giá trị `null`, trường lạ và trường do server
quản lý (`id`, `organizer_id`, `status`, `available_tickets`, timestamps) đều bị từ chối ở `422`.
Giá trị bỏ qua được giữ nguyên. Chuỗi được trim và toàn bộ invariant hiện có vẫn được kiểm tra:
tiêu đề/danh mục/thành phố/địa điểm không rỗng, giá không âm, sức chứa dương, thời gian bắt đầu ở
tương lai và trước thời gian kết thúc.

Endpoint lấy actor từ JWT và khoá dòng sự kiện trước khi kiểm tra owner/trạng thái rồi cập nhật trong
cùng transaction. `ADMIN` giữ owner-bypass đã dùng bởi các mutation khác nhưng không thay đổi
`organizer_id`. Vì API không cho đặt vé khi event còn `DRAFT`, đổi `total_tickets` đặt lại
`available_tickets` bằng sức chứa mới; một draft bất thường đã có vé giữ chỗ sẽ bị từ chối.

**Lỗi:** `403` vai trò không được tổ chức hoặc organizer khác · `404` không tồn tại · `409` không
còn là `DRAFT` hoặc draft có reservation bất thường · `400` vi phạm invariant kết hợp · `422`
payload không hợp lệ

### `PATCH /api/events/{id}/publish` — 🔒 chủ sở hữu/ADMIN → `200`

`DRAFT → PUBLISHED`. Kiểm tra bổ sung khi phát hành: mô tả không rỗng, `start_time` ở tương lai.

**Lỗi:** `403` không phải chủ sở hữu · `409` trạng thái hiện tại không cho phép chuyển ·
`400` chưa đủ điều kiện phát hành

### `PATCH /api/events/{id}/cancel` — 🔒 chủ sở hữu/ADMIN → `200`

`DRAFT → CANCELLED` hoặc `PUBLISHED → CANCELLED`. `CANCELLED` và `COMPLETED` là trạng thái kết thúc.
Không có endpoint hoàn tất công khai. Worker độc lập chuyển `PUBLISHED → COMPLETED` khi
`end_time <= now`; chuyển sớm hoặc từ trạng thái khác bị domain từ chối. Event đã hoàn tất vẫn đọc
được qua detail và `/api/events/mine`, nhưng bị loại khỏi catalogue công khai, không thể sửa hay
đặt vé. Worker không thêm endpoint công khai.

### `DELETE /api/events/{id}` — 🔒 chủ sở hữu/ADMIN → `204`

Chỉ xoá được sự kiện `DRAFT` và **chưa có vé nào được giữ**.

**Lỗi:** `409` sự kiện đã phát hành hoặc đã có đặt chỗ · `403` không phải chủ sở hữu

---

## Bookings

Mọi endpoint dưới đây đều 🔒 **cần xác thực**.

### `POST /api/bookings` → `201`

```json
{ "event_id": 1, "quantity": 2 }
```

```json
{
  "id": 7, "user_id": 3, "event_id": 1,
  "event_title": "Rock Night", "event_start_time": "2026-12-01T19:00:00Z",
  "quantity": 2, "unit_price": "49.99", "total_price": "99.98",
  "status": "CONFIRMED", "created_at": "2026-09-20T10:05:00Z", "cancelled_at": null
}
```

Tối đa 10 vé mỗi lần đặt. Thao tác này đọc dòng sự kiện dưới khoá ghi rồi trừ tồn kho trong cùng
một transaction, nên không thể bán vượt số vé.

**Lỗi:** `404` sự kiện không tồn tại hoặc còn là `DRAFT` · `409` hết vé, sự kiện đã huỷ, hoặc đã
bắt đầu · `422` số lượng ≤ 0 hoặc > 10

### `GET /api/bookings/me` → `200`

Danh sách vé của chính người gọi, mới nhất trước. Nhận `page`, `size`.

### `GET /api/bookings/{id}` → `200`

Chủ booking hoặc `ADMIN` có thể đọc. Không có endpoint để `ADMIN` liệt kê toàn bộ booking.

**Lỗi:** `403` vé của người khác đối với caller không phải `ADMIN` · `404` không tồn tại

### `DELETE /api/bookings/{id}` → `200`

Huỷ vé và **hoàn lại tồn kho** cho sự kiện. Trả về booking đã cập nhật với
`status = "CANCELLED"`.

Đây là huỷ theo nghiệp vụ, không xoá dòng dữ liệu — lịch sử đặt vé được giữ lại.

Chủ booking hoặc `ADMIN` có thể huỷ. Booking được khoá lại trong cùng transaction trước khi hoàn vé
để hai request đồng thời không thể hoàn tồn kho hai lần.

**Lỗi:** `403` vé của người khác đối với caller không phải `ADMIN` · `409` đã huỷ rồi, hoặc sự kiện
đã bắt đầu · `404` không tồn tại

## Reservations — Giữ chỗ có thời hạn

| Method | Path | Kết quả thành công |
|---|---|---|
| POST | `/api/reservations` | `201`, tạo lượt giữ chỗ |
| GET | `/api/reservations/{reservation_id}` | `200`, xem trạng thái |
| POST | `/api/reservations/{reservation_id}/confirm` | `200`, xác nhận và tạo booking |
| DELETE | `/api/reservations/{reservation_id}` | `200`, hủy giữ chỗ và hoàn vé |

Tạo giữ chỗ với body `{"event_id": 1, "quantity": 2}`. Số lượng từ 1 đến 10.
Tất cả thao tác cần bearer token. Chỉ chủ lượt giữ chỗ được xem, xác nhận và hủy.

```json
{
  "id": 42,
  "event_id": 1,
  "quantity": 2,
  "status": "RESERVED",
  "expires_at": "2026-11-11T08:10:00Z",
  "booking_id": null
}
```

- Thời hạn là 10 phút tính từ khi lấy được khóa tồn kho, tối đa đến giờ bắt đầu sự kiện.
  Tại `expires_at`, lượt giữ chỗ đã hết hạn. GET trả trạng thái đã lưu, có thể còn
  `RESERVED` trong lúc chờ worker cập nhật. Giao diện dùng `expires_at` để khóa xác nhận.
- `CONFIRMED` có `booking_id` dùng được với API Bookings. Gửi lại yêu cầu xác nhận trả cùng
  booking. Vé đã xác nhận được hủy qua `DELETE /api/bookings/{booking_id}`.
- Hủy giữ chỗ còn hạn chuyển sang `CANCELLED`. Worker chuyển giữ chỗ đến hạn sang
  `EXPIRED`. Cả hai hoàn tồn kho trong cùng transaction với việc đổi trạng thái.
- `401` khi thiếu token hợp lệ, `403` khi giữ chỗ thuộc người khác, `404` khi không tìm
  thấy và `422` khi body sai. `409` khi hết vé, sự kiện đóng bán hoặc trạng thái không
  cho phép thao tác. Xác nhận hoặc hủy giữ chỗ hết hạn trả mã `RESERVATION_EXPIRED`.
